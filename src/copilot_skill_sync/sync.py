from __future__ import annotations

import json
import sys
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path

from .models import ResolvedProfile, SyncResult
from .runtimes import get_adapter


class SyncError(Exception):
    pass


class ChecksumStore:
    """Loads and saves `.checksums` (format: one `name:sha256` per line)."""

    def __init__(self, checksums: dict[str, str], path: Path) -> None:
        self._data = checksums
        self._path = path

    @classmethod
    def load(cls, path: Path) -> ChecksumStore:
        data: dict[str, str] = {}
        if path.exists():
            for line in path.read_text(encoding="utf-8").splitlines():
                if ":" in line:
                    name, _, checksum = line.partition(":")
                    data[name.strip()] = checksum.strip()
        return cls(data, path)

    def get(self, name: str) -> str | None:
        return self._data.get(name)

    def set(self, name: str, checksum: str) -> None:
        self._data[name] = checksum

    def clear(self) -> None:
        self._data.clear()

    def save(self) -> None:
        """Atomic full rewrite — uses a temp file then replaces."""
        self._path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self._path.with_suffix(".tmp")
        tmp.write_text(
            "\n".join(f"{name}:{cs}" for name, cs in sorted(self._data.items())),
            encoding="utf-8",
        )
        tmp.replace(self._path)


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _count_lines(path: Path) -> int:
    try:
        return len(path.read_text(encoding="utf-8").splitlines())
    except OSError:
        return 0


def _copy_lazy_context(context_file: Path, out_dir: Path) -> None:
    """Copy context file flat into out_dir for lazy mode (e.g. AGENTS.md, CLAUDE.md)."""
    if context_file.exists():
        out_dir.mkdir(parents=True, exist_ok=True)
        dest = out_dir / context_file.name
        dest.write_bytes(context_file.read_bytes())


def _read_existing_registry(registry_path: Path) -> dict[str, dict]:
    """Load existing skills.json into a name-keyed dict for merging."""
    if not registry_path.exists():
        return {}
    try:
        data = json.loads(registry_path.read_text(encoding="utf-8"))
        if not isinstance(data, dict):
            return {}
        return {entry["name"]: entry for entry in data.get("skills", [])}
    except (json.JSONDecodeError, KeyError, TypeError):
        return {}


def _write_registry(out_dir: Path, entries: dict[str, dict], synced_at: str) -> None:
    out_dir.mkdir(parents=True, exist_ok=True)
    data = {
        "version": "1",
        "synced_at": synced_at,
        "skills": sorted(entries.values(), key=lambda e: e["name"]),
    }
    (out_dir / "skills.json").write_text(
        json.dumps(data, indent=2), encoding="utf-8"
    )


def _detect_orphans(out_dir: Path, synced_names: set[str]) -> list[str]:
    if not out_dir.exists():
        return []
    return [
        child.name
        for child in out_dir.iterdir()
        if child.is_dir()
        and not child.name.startswith(".")
        and child.name not in synced_names
    ]


def _build_skill_map(profiles: list[ResolvedProfile]) -> dict[str, list[str]]:
    """Validate source dirs exist and discover skills for each profile.

    Returns a mapping of profile name → list of skill names, so discovery
    runs exactly once per profile (avoids double I/O with collision check).
    """
    skill_map: dict[str, list[str]] = {}
    for p in profiles:
        if not p.source_dir.is_dir():
            raise SyncError(
                f"source_dir does not exist for profile '{p.name}': {p.source_dir}"
            )
        skill_map[p.name] = get_adapter(p.runtime).discover_skills(p.source_dir)
    return skill_map


def _validate_no_skill_collisions(
    profiles: list[ResolvedProfile],
    skill_map: dict[str, list[str]],
) -> None:
    """Reject runs where two profiles share an output_dir and produce the same skill name."""
    seen: dict[tuple[Path, str], str] = {}
    for profile in profiles:
        for skill_name in skill_map[profile.name]:
            key = (profile.output_dir, skill_name)
            if key in seen:
                raise SyncError(
                    f"skill name collision: '{skill_name}' produced by both "
                    f"'{seen[key]}' and '{profile.name}' into '{profile.output_dir}'"
                )
            seen[key] = profile.name


def _sync_group(
    out_dir: Path,
    profiles: list[ResolvedProfile],
    skill_map: dict[str, list[str]],
    force: bool,
    dry_run: bool,
    is_full_sync: bool,
) -> list[SyncResult]:
    """Sync all profiles that share a single output directory."""
    now = _utc_now()
    store = ChecksumStore.load(out_dir / ".checksums")
    if force:
        store.clear()

    synced_names: set[str] = set()
    results: list[SyncResult] = []

    for profile in profiles:
        adapter = get_adapter(profile.runtime)
        for skill_name in skill_map[profile.name]:
            checksum = adapter.compute_checksum(
                skill_name,
                profile.source_dir,
                profile.context_file,
                profile.context_mode,
            )
            skill_out = out_dir / skill_name / "SKILL.md"
            skip = (not force) and store.get(skill_name) == checksum and skill_out.exists()

            if not skip and not dry_run:
                adapter.consolidate(
                    skill_name,
                    profile.source_dir,
                    out_dir,
                    profile.context_file,
                    profile.context_mode,
                )
                store.set(skill_name, checksum)

            stat = skill_out.stat() if skill_out.exists() else None
            results.append(
                SyncResult(
                    name=skill_name,
                    profile_name=profile.name,
                    skipped=skip,
                    dry_run=dry_run,
                    sha256=checksum,
                    lines=_count_lines(skill_out) if stat else 0,
                    size_bytes=stat.st_size if stat else 0,
                    synced_at=now,
                )
            )
            synced_names.add(skill_name)

        # Lazy context: copy context file flat into out_dir (after skills so out_dir exists)
        if profile.context_mode == "lazy" and not dry_run:
            _copy_lazy_context(profile.context_file, out_dir)

    # Orphan warning — only on full sync to avoid false positives from filtered runs.
    if is_full_sync:
        for name in _detect_orphans(out_dir, synced_names):
            print(
                f"warn: orphan skill '{name}' in '{out_dir}'"
                " — remove manually if no longer needed",
                file=sys.stderr,
            )

    # Registry: full sync → fresh rewrite; partial sync → merge with existing.
    # Full rewrite removes stale entries (e.g. deleted skills).
    # Merge preserves entries from profiles not in scope (--profile / --runtime filter).
    if not dry_run:
        registry = {} if is_full_sync else _read_existing_registry(out_dir / "skills.json")
        for r in results:
            registry[r.name] = {
                "name": r.name,
                "profile": r.profile_name,
                "sha256": r.sha256,
                "lines": r.lines,
                "size_bytes": r.size_bytes,
                "synced_at": r.synced_at,
            }
        _write_registry(out_dir, registry, now)
        store.save()

    return results


def run_sync(
    resolved_profiles: list[ResolvedProfile],
    force: bool = False,
    dry_run: bool = False,
    is_full_sync: bool = True,
) -> list[SyncResult]:
    """
    Orchestrate sync across all resolved profiles.

    Args:
        resolved_profiles: Already filtered/enabled profiles to process.
        force: Ignore checksums and rebuild all skills.
        dry_run: Preview without writing any files.
        is_full_sync: True when no --profile/--runtime filter was applied.
                      Controls orphan detection and registry rewrite scope.

    Returns:
        SyncResult for every skill processed (including skipped).
    """
    skill_map = _build_skill_map(resolved_profiles)
    _validate_no_skill_collisions(resolved_profiles, skill_map)

    groups: dict[Path, list[ResolvedProfile]] = defaultdict(list)
    for p in resolved_profiles:
        groups[p.output_dir].append(p)

    results: list[SyncResult] = []
    for out_dir, profiles in groups.items():
        results.extend(_sync_group(out_dir, profiles, skill_map, force, dry_run, is_full_sync))
    return results

