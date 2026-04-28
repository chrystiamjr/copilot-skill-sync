from __future__ import annotations

from pathlib import Path

import pytest

from copilot_skill_sync.runtimes import get_adapter
from copilot_skill_sync.runtimes.base import ConsolidationError
from copilot_skill_sync.runtimes.claude import ClaudeAdapter

# ---------------------------------------------------------------------------
# Helper
# ---------------------------------------------------------------------------


def make_claude_source(
    root: Path,
    commands: dict[str, str],
    context: str | None = None,
) -> tuple[Path, Path]:
    """Returns (source_dir, out_dir)."""
    src = root / "commands"
    src.mkdir(parents=True)
    for name, content in commands.items():
        (src / f"{name}.md").write_text(content)

    if context is not None:
        ctx = root / "CLAUDE.md"
        ctx.write_text(context)

    out = root / "out"
    out.mkdir()
    return src, out


COMMAND_MD = "---\ndescription: A command\n---\nCommand body.\n"


# ---------------------------------------------------------------------------
# discover_skills
# ---------------------------------------------------------------------------


def test_discover_skills_basic(tmp_path: Path) -> None:
    src, _ = make_claude_source(tmp_path, {"fix-pr": COMMAND_MD, "review": COMMAND_MD})
    assert ClaudeAdapter().discover_skills(src) == ["fix-pr", "review"]


def test_discover_skills_sorted(tmp_path: Path) -> None:
    src, _ = make_claude_source(tmp_path, {"zzz": COMMAND_MD, "aaa": COMMAND_MD})
    assert ClaudeAdapter().discover_skills(src) == ["aaa", "zzz"]


def test_discover_skills_excludes_bak(tmp_path: Path) -> None:
    src, _ = make_claude_source(tmp_path, {"cmd": COMMAND_MD})
    (src / "cmd.md.bak").write_text("")
    skills = ClaudeAdapter().discover_skills(src)
    assert "cmd.md" not in skills
    assert "cmd" in skills


def test_discover_skills_excludes_hidden(tmp_path: Path) -> None:
    src, _ = make_claude_source(tmp_path, {"visible": COMMAND_MD})
    (src / ".hidden.md").write_text(COMMAND_MD)
    skills = ClaudeAdapter().discover_skills(src)
    assert skills == ["visible"]


def test_discover_skills_empty(tmp_path: Path) -> None:
    src = tmp_path / "empty"
    src.mkdir()
    assert ClaudeAdapter().discover_skills(src) == []


# ---------------------------------------------------------------------------
# consolidate
# ---------------------------------------------------------------------------


def test_consolidate_basic(tmp_path: Path) -> None:
    src, out = make_claude_source(tmp_path, {"my-cmd": COMMAND_MD})
    ClaudeAdapter().consolidate("my-cmd", src, out, Path("/no/ctx"), "lazy")
    result = (out / "my-cmd" / "SKILL.md").read_text()
    assert "Command body." in result


def test_consolidate_creates_output_dir(tmp_path: Path) -> None:
    src, out = make_claude_source(tmp_path, {"cmd": COMMAND_MD})
    ClaudeAdapter().consolidate("cmd", src, out, Path("/no/ctx"), "lazy")
    assert (out / "cmd" / "SKILL.md").exists()


def test_consolidate_eager_injects_context(tmp_path: Path) -> None:
    src, out = make_claude_source(tmp_path, {"cmd": COMMAND_MD}, context="Claude context.")
    ctx = tmp_path / "CLAUDE.md"
    ClaudeAdapter().consolidate("cmd", src, out, ctx, "eager")
    result = (out / "cmd" / "SKILL.md").read_text()
    assert "Claude context." in result
    assert "Command body." in result


def test_consolidate_lazy_does_not_inject_context(tmp_path: Path) -> None:
    src, out = make_claude_source(tmp_path, {"cmd": COMMAND_MD}, context="Claude context.")
    ctx = tmp_path / "CLAUDE.md"
    ClaudeAdapter().consolidate("cmd", src, out, ctx, "lazy")
    result = (out / "cmd" / "SKILL.md").read_text()
    assert "Claude context." not in result


def test_consolidate_none_context_mode_no_injection(tmp_path: Path) -> None:
    src, out = make_claude_source(tmp_path, {"cmd": COMMAND_MD}, context="Claude context.")
    ctx = tmp_path / "CLAUDE.md"
    ClaudeAdapter().consolidate("cmd", src, out, ctx, "none")
    result = (out / "cmd" / "SKILL.md").read_text()
    assert "Claude context." not in result


def test_consolidate_missing_source_raises(tmp_path: Path) -> None:
    src = tmp_path / "commands"
    src.mkdir()
    out = tmp_path / "out"
    out.mkdir()
    with pytest.raises(ConsolidationError, match="not found"):
        ClaudeAdapter().consolidate("missing", src, out, Path("/no/ctx"), "lazy")


def test_consolidate_eager_context_file_missing_skips(tmp_path: Path) -> None:
    src, out = make_claude_source(tmp_path, {"cmd": COMMAND_MD})
    ClaudeAdapter().consolidate("cmd", src, out, tmp_path / "NOPE.md", "eager")
    result = (out / "cmd" / "SKILL.md").read_text()
    assert result == COMMAND_MD  # unchanged


# ---------------------------------------------------------------------------
# compute_checksum
# ---------------------------------------------------------------------------


def test_checksum_basic(tmp_path: Path) -> None:
    src, _ = make_claude_source(tmp_path, {"cmd": COMMAND_MD})
    c = ClaudeAdapter().compute_checksum("cmd", src, Path("/no/ctx"), "lazy")
    assert len(c) == 64  # SHA256 hex


def test_checksum_changes_with_content(tmp_path: Path) -> None:
    src, _ = make_claude_source(tmp_path, {"cmd": COMMAND_MD})
    c1 = ClaudeAdapter().compute_checksum("cmd", src, Path("/no/ctx"), "lazy")
    (src / "cmd.md").write_text("Different content.")
    c2 = ClaudeAdapter().compute_checksum("cmd", src, Path("/no/ctx"), "lazy")
    assert c1 != c2


def test_checksum_eager_includes_context(tmp_path: Path) -> None:
    src, _ = make_claude_source(tmp_path, {"cmd": COMMAND_MD}, context="ctx")
    ctx = tmp_path / "CLAUDE.md"
    c_lazy = ClaudeAdapter().compute_checksum("cmd", src, ctx, "lazy")
    c_eager = ClaudeAdapter().compute_checksum("cmd", src, ctx, "eager")
    assert c_lazy != c_eager


def test_checksum_stable(tmp_path: Path) -> None:
    src, _ = make_claude_source(tmp_path, {"cmd": COMMAND_MD})
    c1 = ClaudeAdapter().compute_checksum("cmd", src, Path("/no/ctx"), "lazy")
    c2 = ClaudeAdapter().compute_checksum("cmd", src, Path("/no/ctx"), "lazy")
    assert c1 == c2


# ---------------------------------------------------------------------------
# get_adapter factory
# ---------------------------------------------------------------------------


def test_get_adapter_claude() -> None:
    assert isinstance(get_adapter("claude"), ClaudeAdapter)
