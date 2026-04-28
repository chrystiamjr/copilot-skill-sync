from __future__ import annotations

import json
import shutil
from pathlib import Path

import pytest
from conftest import make_claude_skill, make_codex_skill

from copilot_skill_sync.models import ResolvedProfile
from copilot_skill_sync.sync import SyncError, _read_existing_registry, run_sync


def _resolved(
    tmp_path: Path,
    name: str = "test-profile",
    runtime: str = "codex",
    src: Path | None = None,
    out: Path | None = None,
    ctx: Path | None = None,
    context_mode: str = "lazy",
) -> ResolvedProfile:
    src = src or tmp_path / "src"
    out = out or tmp_path / "out"
    ctx = ctx or tmp_path / "AGENTS.md"
    return ResolvedProfile(
        name=name,
        runtime=runtime,
        enabled=True,
        source_dir=src,
        context_file=ctx,
        context_mode=context_mode,
        output_dir=out,
    )


# ---------------------------------------------------------------------------
# Basic sync
# ---------------------------------------------------------------------------

def test_sync_single_codex_skill(tmp_path: Path) -> None:
    src = tmp_path / "src"
    out = tmp_path / "out"
    make_codex_skill(src, "my-skill")
    profile = _resolved(tmp_path, src=src, out=out)

    results = run_sync([profile])

    assert len(results) == 1
    assert results[0].name == "my-skill"
    assert results[0].skipped is False
    assert results[0].dry_run is False
    assert (out / "my-skill" / "SKILL.md").exists()


def test_sync_creates_output_dir(tmp_path: Path) -> None:
    src = tmp_path / "src"
    out = tmp_path / "out" / "deep"
    make_codex_skill(src, "skill-a")
    profile = _resolved(tmp_path, src=src, out=out)

    run_sync([profile])

    assert out.is_dir()


def test_sync_returns_result_with_sha256(tmp_path: Path) -> None:
    src = tmp_path / "src"
    make_codex_skill(src, "skill-a")
    profile = _resolved(tmp_path, src=src)

    results = run_sync([profile])

    assert results[0].sha256 != ""


# ---------------------------------------------------------------------------
# Skip / checksum
# ---------------------------------------------------------------------------

def test_sync_skips_unchanged_skill(tmp_path: Path) -> None:
    src = tmp_path / "src"
    out = tmp_path / "out"
    make_codex_skill(src, "skill-a")
    profile = _resolved(tmp_path, src=src, out=out)

    run_sync([profile])                     # first run — consolidates
    results = run_sync([profile])           # second run — should skip

    assert results[0].skipped is True


def test_sync_force_ignores_checksum(tmp_path: Path) -> None:
    src = tmp_path / "src"
    out = tmp_path / "out"
    make_codex_skill(src, "skill-a")
    profile = _resolved(tmp_path, src=src, out=out)

    run_sync([profile])
    results = run_sync([profile], force=True)

    assert results[0].skipped is False


def test_sync_rebuilds_when_content_changes(tmp_path: Path) -> None:
    src = tmp_path / "src"
    out = tmp_path / "out"
    make_codex_skill(src, "skill-a", content="# v1")
    profile = _resolved(tmp_path, src=src, out=out)

    run_sync([profile])
    (src / "skill-a" / "SKILL.md").write_text("# v2", encoding="utf-8")
    results = run_sync([profile])

    assert results[0].skipped is False


# ---------------------------------------------------------------------------
# Dry run
# ---------------------------------------------------------------------------

def test_dry_run_writes_nothing(tmp_path: Path) -> None:
    src = tmp_path / "src"
    out = tmp_path / "out"
    make_codex_skill(src, "skill-a")
    profile = _resolved(tmp_path, src=src, out=out)

    results = run_sync([profile], dry_run=True)

    assert results[0].dry_run is True
    assert not out.exists()


def test_dry_run_does_not_write_checksums(tmp_path: Path) -> None:
    src = tmp_path / "src"
    out = tmp_path / "out"
    make_codex_skill(src, "skill-a")
    profile = _resolved(tmp_path, src=src, out=out)

    run_sync([profile], dry_run=True)

    assert not (out / ".checksums").exists()


def test_dry_run_does_not_write_registry(tmp_path: Path) -> None:
    src = tmp_path / "src"
    out = tmp_path / "out"
    make_codex_skill(src, "skill-a")
    profile = _resolved(tmp_path, src=src, out=out)

    run_sync([profile], dry_run=True)

    assert not (out / "skills.json").exists()


# ---------------------------------------------------------------------------
# skills.json
# ---------------------------------------------------------------------------

def test_registry_written_after_sync(tmp_path: Path) -> None:
    src = tmp_path / "src"
    out = tmp_path / "out"
    make_codex_skill(src, "skill-a")
    profile = _resolved(tmp_path, src=src, out=out)

    run_sync([profile])

    registry = json.loads((out / "skills.json").read_text())
    assert registry["version"] == "1"
    names = [s["name"] for s in registry["skills"]]
    assert "skill-a" in names


def test_registry_merges_existing_on_partial_sync(tmp_path: Path) -> None:
    src = tmp_path / "src"
    out = tmp_path / "out"
    make_codex_skill(src, "skill-a")
    make_codex_skill(src, "skill-b")
    profile = _resolved(tmp_path, src=src, out=out)

    run_sync([profile])  # full sync: both skills

    # Remove skill-b from source, simulate partial profile pointing only at skill-a
    (src / "skill-b" / "SKILL.md").unlink()
    (src / "skill-b").rmdir()

    # Re-sync: skill-b no longer in source, skill-a still there
    run_sync([profile])

    registry = json.loads((out / "skills.json").read_text())
    names = [s["name"] for s in registry["skills"]]
    # skill-b entry gone because it's no longer produced by any profile
    assert "skill-a" in names
    assert "skill-b" not in names


def test_registry_entry_has_required_fields(tmp_path: Path) -> None:
    src = tmp_path / "src"
    out = tmp_path / "out"
    make_codex_skill(src, "skill-a")
    profile = _resolved(tmp_path, src=src, out=out)

    run_sync([profile])

    registry = json.loads((out / "skills.json").read_text())
    entry = registry["skills"][0]
    assert "name" in entry
    assert "profile" in entry
    assert "sha256" in entry
    assert "lines" in entry
    assert "size_bytes" in entry
    assert "synced_at" in entry


# ---------------------------------------------------------------------------
# Orphan detection
# ---------------------------------------------------------------------------

def test_orphan_warned_on_full_sync(tmp_path: Path, capsys: pytest.CaptureFixture) -> None:
    src = tmp_path / "src"
    out = tmp_path / "out"
    make_codex_skill(src, "skill-a")
    # Pre-create an orphan dir
    (out / "old-orphan").mkdir(parents=True)
    profile = _resolved(tmp_path, src=src, out=out)

    run_sync([profile], is_full_sync=True)

    assert "old-orphan" in capsys.readouterr().err


def test_orphan_not_warned_on_partial_sync(tmp_path: Path, capsys: pytest.CaptureFixture) -> None:
    src = tmp_path / "src"
    out = tmp_path / "out"
    make_codex_skill(src, "skill-a")
    (out / "other-skill").mkdir(parents=True)
    profile = _resolved(tmp_path, src=src, out=out)

    run_sync([profile], is_full_sync=False)

    assert "other-skill" not in capsys.readouterr().err


def test_orphan_not_deleted(tmp_path: Path) -> None:
    src = tmp_path / "src"
    out = tmp_path / "out"
    make_codex_skill(src, "skill-a")
    orphan = out / "old-orphan"
    orphan.mkdir(parents=True)
    profile = _resolved(tmp_path, src=src, out=out)

    run_sync([profile], is_full_sync=True)

    assert orphan.exists()


def test_dotfiles_not_flagged_as_orphans(tmp_path: Path, capsys: pytest.CaptureFixture) -> None:
    src = tmp_path / "src"
    out = tmp_path / "out"
    make_codex_skill(src, "skill-a")
    (out / ".checksums").parent.mkdir(parents=True, exist_ok=True)
    profile = _resolved(tmp_path, src=src, out=out)

    run_sync([profile], is_full_sync=True)

    assert ".checksums" not in capsys.readouterr().err


# ---------------------------------------------------------------------------
# Collision detection
# ---------------------------------------------------------------------------

def test_skill_name_collision_raises(tmp_path: Path) -> None:
    src_a = tmp_path / "src_a"
    src_b = tmp_path / "src_b"
    out = tmp_path / "out"
    make_codex_skill(src_a, "shared-skill")
    make_codex_skill(src_b, "shared-skill")

    p1 = _resolved(tmp_path, name="profile-a", src=src_a, out=out)
    p2 = _resolved(tmp_path, name="profile-b", src=src_b, out=out)

    with pytest.raises(SyncError, match="collision"):
        run_sync([p1, p2])


def test_no_collision_different_output_dirs(tmp_path: Path) -> None:
    src_a = tmp_path / "src_a"
    src_b = tmp_path / "src_b"
    out_a = tmp_path / "out_a"
    out_b = tmp_path / "out_b"
    make_codex_skill(src_a, "shared-skill")
    make_codex_skill(src_b, "shared-skill")

    p1 = _resolved(tmp_path, name="profile-a", src=src_a, out=out_a)
    p2 = _resolved(tmp_path, name="profile-b", src=src_b, out=out_b)

    # should not raise
    results = run_sync([p1, p2])
    assert len(results) == 2


# ---------------------------------------------------------------------------
# Lazy context copy
# ---------------------------------------------------------------------------

def test_lazy_mode_copies_context_file(tmp_path: Path) -> None:
    src = tmp_path / "src"
    out = tmp_path / "out"
    ctx = tmp_path / "AGENTS.md"
    make_codex_skill(src, "skill-a")
    ctx.write_text("# Context", encoding="utf-8")
    profile = _resolved(tmp_path, src=src, out=out, ctx=ctx, context_mode="lazy")

    run_sync([profile])

    assert (out / "AGENTS.md").read_text() == "# Context"


def test_eager_mode_does_not_copy_context_flat(tmp_path: Path) -> None:
    src = tmp_path / "src"
    out = tmp_path / "out"
    ctx = tmp_path / "AGENTS.md"
    make_codex_skill(src, "skill-a")
    ctx.write_text("# Context", encoding="utf-8")
    profile = _resolved(tmp_path, src=src, out=out, ctx=ctx, context_mode="eager")

    run_sync([profile])

    assert not (out / "AGENTS.md").exists()


def test_lazy_context_missing_file_no_error(tmp_path: Path) -> None:
    src = tmp_path / "src"
    make_codex_skill(src, "skill-a")
    ctx = tmp_path / "AGENTS.md"  # does not exist
    profile = _resolved(tmp_path, src=src, ctx=ctx, context_mode="lazy")

    # should not raise
    run_sync([profile])


def test_dry_run_does_not_copy_lazy_context(tmp_path: Path) -> None:
    src = tmp_path / "src"
    out = tmp_path / "out"
    ctx = tmp_path / "AGENTS.md"
    make_codex_skill(src, "skill-a")
    ctx.write_text("# Context", encoding="utf-8")
    profile = _resolved(tmp_path, src=src, out=out, ctx=ctx, context_mode="lazy")

    run_sync([profile], dry_run=True)

    assert not (out / "AGENTS.md").exists()


# ---------------------------------------------------------------------------
# Multiple profiles / mixed runtimes
# ---------------------------------------------------------------------------

def test_two_profiles_different_runtimes(tmp_path: Path) -> None:
    codex_src = tmp_path / "codex_src"
    claude_src = tmp_path / "claude_src"
    out = tmp_path / "out"
    make_codex_skill(codex_src, "codex-skill")
    make_claude_skill(claude_src, "claude-skill")

    p_codex = _resolved(tmp_path, name="codex", runtime="codex", src=codex_src, out=out)
    p_claude = _resolved(tmp_path, name="claude", runtime="claude", src=claude_src, out=out)

    results = run_sync([p_codex, p_claude])

    assert len(results) == 2
    names = {r.name for r in results}
    assert "codex-skill" in names
    assert "claude-skill" in names


def test_checksums_persisted_between_runs(tmp_path: Path) -> None:
    src = tmp_path / "src"
    out = tmp_path / "out"
    make_codex_skill(src, "skill-a")
    profile = _resolved(tmp_path, src=src, out=out)

    run_sync([profile])
    assert (out / ".checksums").exists()
    content = (out / ".checksums").read_text()
    assert "skill-a:" in content


# ---------------------------------------------------------------------------
# Missing scenario coverage (identified in self-review)
# ---------------------------------------------------------------------------


def test_dry_run_still_warns_orphans(tmp_path: Path, capsys: pytest.CaptureFixture) -> None:
    """dry_run=True + is_full_sync=True → orphan warning still appears (no writes)."""
    src = tmp_path / "src"
    out = tmp_path / "out"
    make_codex_skill(src, "skill-a")
    orphan = out / "old-orphan"
    orphan.mkdir(parents=True)
    profile = _resolved(tmp_path, src=src, out=out)

    run_sync([profile], dry_run=True, is_full_sync=True)

    assert "old-orphan" in capsys.readouterr().err
    # dry_run: nothing actually written, but orphan still present
    assert orphan.exists()


def test_dry_run_with_force_writes_nothing(tmp_path: Path) -> None:
    """dry_run=True + force=True → no files written despite force flag."""
    src = tmp_path / "src"
    out = tmp_path / "out"
    make_codex_skill(src, "skill-a")
    profile = _resolved(tmp_path, src=src, out=out)

    # First sync to populate checksums
    run_sync([profile])
    checksum_before = (out / ".checksums").read_text()

    # Modify skill so force would normally rebuild
    (src / "skill-a" / "SKILL.md").write_text("# Modified", encoding="utf-8")

    results = run_sync([profile], dry_run=True, force=True)

    # dry_run wins: checksum file unchanged, no rebuild written
    assert (out / ".checksums").read_text() == checksum_before
    assert all(r.dry_run for r in results)


def test_corrupted_registry_returns_empty(tmp_path: Path) -> None:
    """skills.json with invalid JSON → treated as empty (no crash on partial sync)."""
    src = tmp_path / "src"
    out = tmp_path / "out"
    make_codex_skill(src, "skill-a")
    profile = _resolved(tmp_path, src=src, out=out)

    # Write corrupted registry
    out.mkdir(parents=True, exist_ok=True)
    (out / "skills.json").write_text("{not valid json", encoding="utf-8")

    # Should not raise; corrupted registry treated as empty
    results = run_sync([profile], is_full_sync=False)
    assert len(results) == 1


def test_lazy_context_all_skills_skipped(tmp_path: Path) -> None:
    """_copy_lazy_context must not crash when all skills skipped (out_dir may not exist)."""
    src = tmp_path / "src"
    out = tmp_path / "out"
    ctx = tmp_path / "AGENTS.md"
    make_codex_skill(src, "skill-a")
    ctx.write_text("# Context", encoding="utf-8")
    profile = _resolved(tmp_path, src=src, out=out, ctx=ctx, context_mode="lazy")

    # First sync builds checksums
    run_sync([profile])

    # Remove out dir to simulate clean state but keep checksum store
    checksum_text = (out / ".checksums").read_text()
    shutil.rmtree(out)
    out.mkdir(parents=True)
    (out / ".checksums").write_text(checksum_text, encoding="utf-8")

    # Second sync: skill unchanged → all skipped; context copy must still succeed
    run_sync([profile])
    assert (out / "AGENTS.md").exists()


def test_synced_at_consistent_between_result_and_registry(tmp_path: Path) -> None:
    """SyncResult.synced_at and skills.json entry synced_at must be identical."""
    src = tmp_path / "src"
    out = tmp_path / "out"
    make_codex_skill(src, "skill-a")
    profile = _resolved(tmp_path, src=src, out=out)

    results = run_sync([profile])

    registry = json.loads((out / "skills.json").read_text())
    registry_entry = next(e for e in registry["skills"] if e["name"] == "skill-a")
    assert results[0].synced_at == registry_entry["synced_at"]


# ---------------------------------------------------------------------------
# _read_existing_registry
# ---------------------------------------------------------------------------


def test_read_existing_registry_non_dict_entries_returns_empty(tmp_path: Path) -> None:
    """skills list with non-dict items (e.g. integers) must not raise TypeError."""
    registry_path = tmp_path / "skills.json"
    registry_path.write_text('{"version": "1", "skills": [1, 2, 3]}', encoding="utf-8")

    result = _read_existing_registry(registry_path)

    assert result == {}


def test_read_existing_registry_json_array_root_returns_empty(tmp_path: Path) -> None:
    """JSON array at root (not a dict) must not raise AttributeError."""
    registry_path = tmp_path / "skills.json"
    registry_path.write_text("[]", encoding="utf-8")

    assert _read_existing_registry(registry_path) == {}


def test_read_existing_registry_json_null_root_returns_empty(tmp_path: Path) -> None:
    """JSON null at root must not raise AttributeError."""
    registry_path = tmp_path / "skills.json"
    registry_path.write_text("null", encoding="utf-8")

    assert _read_existing_registry(registry_path) == {}


# ---------------------------------------------------------------------------
# Multi-profile same output_dir
# ---------------------------------------------------------------------------


def test_two_profiles_same_outdir_no_collision(tmp_path: Path) -> None:
    """Two profiles sharing the same output_dir with distinct skills must not raise."""
    src_a = tmp_path / "src_a"
    src_b = tmp_path / "src_b"
    out = tmp_path / "out"
    make_codex_skill(src_a, "skill-a")
    make_codex_skill(src_b, "skill-b")

    profile_a = _resolved(tmp_path, name="p-a", src=src_a, out=out)
    profile_b = _resolved(tmp_path, name="p-b", src=src_b, out=out)

    results = run_sync([profile_a, profile_b])

    assert len(results) == 2
    assert {r.name for r in results} == {"skill-a", "skill-b"}
