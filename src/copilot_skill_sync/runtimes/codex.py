from __future__ import annotations

import hashlib
import re
import shutil
import sys
from pathlib import Path

from .base import (
    ConsolidationError,
    RuntimeAdapter,
    insert_after_frontmatter,
    perform_consolidation,
)

_EAGER_RE = re.compile(r"<!--\s*@eager:\s*([a-zA-Z0-9_.-]+)\s*-->")


def _parse_eager_markers(content: str) -> list[str]:
    return _EAGER_RE.findall(content)


def _matching_shared_files(content: str, shared_dir: Path) -> list[Path]:
    """Return sorted shared files whose stem appears in content (case-insensitive).

    Matches shell: `grep -iq "$fname_noext" "$SKILL_MD"` — intentional substring match.
    False positives are possible for common words; this is preserved shell behavior.
    """
    if not shared_dir.is_dir():
        return []
    content_lower = content.lower()
    return [
        sf
        for sf in sorted(shared_dir.glob("*.md"))
        if not sf.name.endswith(".bak") and sf.stem.lower() in content_lower
    ]


class CodexAdapter(RuntimeAdapter):
    def discover_skills(self, source_dir: Path) -> list[str]:
        return sorted(
            d.name
            for d in source_dir.iterdir()
            if d.is_dir() and not d.name.startswith("_") and not d.name.startswith(".")
        )

    def compute_checksum(
        self,
        skill_name: str,
        source_dir: Path,
        context_file: Path,
        context_mode: str,
    ) -> str:
        h = hashlib.sha256()
        skill_src = source_dir / skill_name
        skill_md = skill_src / "SKILL.md"

        skill_raw = skill_md.read_bytes() if skill_md.exists() else b""
        h.update(skill_raw)

        refs_dir = skill_src / "references"
        if refs_dir.is_dir():
            for rf in sorted(refs_dir.glob("*.md")):
                if not rf.name.endswith(".bak"):
                    h.update(rf.read_bytes())

        for lf in sorted(skill_src.glob("*.md")):
            if lf.name != "SKILL.md" and not lf.name.endswith(".bak"):
                h.update(lf.read_bytes())

        skill_content = skill_raw.decode("utf-8")
        for sf in _matching_shared_files(skill_content, source_dir / "_shared"):
            h.update(sf.read_bytes())

        base_md = source_dir / "_base.md"
        if base_md.exists():
            h.update(base_md.read_bytes())

        return self._finalize_checksum(h, context_file, context_mode)

    def consolidate(
        self,
        skill_name: str,
        source_dir: Path,
        out_dir: Path,
        context_file: Path,
        context_mode: str,
    ) -> None:
        skill_src = source_dir / skill_name
        skill_md = skill_src / "SKILL.md"
        if not skill_md.exists():
            raise ConsolidationError(
                f"skill '{skill_name}': SKILL.md not found in {skill_src}"
            )

        skill_content = skill_md.read_text(encoding="utf-8")
        parts: list[str] = [skill_content]

        # @eager files — consolidated inline
        eager_files = _parse_eager_markers(skill_content)
        eager_set = set(eager_files)
        for fname in eager_files:
            ef = skill_src / fname
            if ef.exists():
                parts.append("\n---\n\n" + ef.read_text(encoding="utf-8"))
            else:
                print(f"warn: @eager file '{fname}' not found in {skill_src}", file=sys.stderr)

        # _shared/ files referenced by name in SKILL.md
        for sf in _matching_shared_files(skill_content, source_dir / "_shared"):
            parts.append("\n---\n\n" + sf.read_text(encoding="utf-8"))

        # references/*.md sorted, no .bak
        refs_dir = skill_src / "references"
        if refs_dir.is_dir():
            for rf in sorted(refs_dir.glob("*.md")):
                if not rf.name.endswith(".bak"):
                    parts.append("\n---\n\n" + rf.read_text(encoding="utf-8"))

        content = "".join(parts)

        # _base.md injection after frontmatter (call first so context ends up before base)
        base_md = source_dir / "_base.md"
        if base_md.exists():
            content = insert_after_frontmatter(content, base_md.read_text(encoding="utf-8"))

        # Context injection after frontmatter (ends up before _base.md — matches shell)
        perform_consolidation(content, context_file, context_mode, out_dir, skill_name)

        # Copy loose .md files (not SKILL.md, not @eager, not .bak) flat to output dir
        out_skill_dir = out_dir / skill_name
        out_skill_dir.mkdir(parents=True, exist_ok=True)
        for loose in sorted(skill_src.glob("*.md")):
            if loose.name == "SKILL.md" or loose.name.endswith(".bak"):
                continue
            if loose.name in eager_set:
                continue
            shutil.copy2(loose, out_skill_dir / loose.name)
