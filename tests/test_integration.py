"""
Integration tests: full init → sync flows exercising CLI + config + adapters + sync layers.
Uses real filesystem via tmp_path. Patches only CONFIG_PATH and detect_runtimes.
"""
from __future__ import annotations

import json
import textwrap
import tomllib
from pathlib import Path

import pytest
from conftest import make_config_toml
from typer.testing import CliRunner

from copilot_skill_sync import config as _config
from copilot_skill_sync.cli import app
from copilot_skill_sync.models import Profile

runner = CliRunner()


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _codex_skill(src: Path, name: str, body: str = "Skill body.") -> Path:
    d = src / name
    d.mkdir(parents=True, exist_ok=True)
    (d / "SKILL.md").write_text(
        textwrap.dedent(f"""\
        ---
        description: {name}
        ---
        {body}
        """),
        encoding="utf-8",
    )
    return d


def _claude_cmd(src: Path, name: str, body: str = "Command body.") -> Path:
    src.mkdir(parents=True, exist_ok=True)
    f = src / f"{name}.md"
    f.write_text(
        textwrap.dedent(f"""\
        ---
        description: {name}
        ---
        {body}
        """),
        encoding="utf-8",
    )
    return f


def _invoke(args: list[str], cfg_path: Path, monkeypatch: pytest.MonkeyPatch,
            detect: list[Profile] | None = None) -> object:
    monkeypatch.setattr(_config, "CONFIG_PATH", cfg_path)
    if detect is not None:
        monkeypatch.setattr(_config, "detect_runtimes", lambda **_: detect)
    return runner.invoke(app, args)


# ---------------------------------------------------------------------------
# init → sync: codex
# ---------------------------------------------------------------------------


def test_full_codex_flow(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """init → sync produces SKILL.md in output dir."""
    src = tmp_path / "codex_src"
    out = tmp_path / "out"
    cfg_path = tmp_path / "config.toml"
    _codex_skill(src, "skill-a")

    r_init = _invoke(
        ["init"],
        cfg_path,
        monkeypatch,
        detect=[Profile(name="codex", runtime="codex", enabled=True)],
    )
    assert r_init.exit_code == 0

    # Manually set paths in config since init uses runtime defaults
    cfg_path.write_text(
        make_config_toml([{"name": "codex", "runtime": "codex", "enabled": True,
               "source_dir": str(src)}], output_dir=str(out)),
        encoding="utf-8",
    )

    r_sync = _invoke(["sync"], cfg_path, monkeypatch)
    assert r_sync.exit_code == 0
    assert "[sync]" in r_sync.output
    assert (out / "skill-a" / "SKILL.md").exists()


def test_full_claude_flow(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """init → sync produces SKILL.md for Claude commands."""
    src = tmp_path / "claude_src"
    out = tmp_path / "out"
    cfg_path = tmp_path / "config.toml"
    _claude_cmd(src, "my-command")

    cfg_path.write_text(
        make_config_toml([{"name": "claude", "runtime": "claude", "enabled": True,
               "source_dir": str(src)}], output_dir=str(out)),
        encoding="utf-8",
    )

    result = _invoke(["sync"], cfg_path, monkeypatch)

    assert result.exit_code == 0
    assert (out / "my-command" / "SKILL.md").exists()
    content = (out / "my-command" / "SKILL.md").read_text()
    assert "Command body." in content


# ---------------------------------------------------------------------------
# incremental sync (checksum)
# ---------------------------------------------------------------------------


def test_second_sync_skips_unchanged(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    src = tmp_path / "src"
    out = tmp_path / "out"
    cfg_path = tmp_path / "config.toml"
    _codex_skill(src, "skill-a")
    cfg_path.write_text(
        make_config_toml(
            [{"name": "p", "runtime": "codex", "enabled": True, "source_dir": str(src)}],
            output_dir=str(out)
        ),
    )

    _invoke(["sync"], cfg_path, monkeypatch)
    result = _invoke(["sync"], cfg_path, monkeypatch)

    assert result.exit_code == 0
    assert "[skip]" in result.output
    assert "1 skipped" in result.output


def test_sync_rebuilds_after_source_change(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    src = tmp_path / "src"
    out = tmp_path / "out"
    cfg_path = tmp_path / "config.toml"
    _codex_skill(src, "skill-a", body="v1")
    cfg_path.write_text(
        make_config_toml(
            [{"name": "p", "runtime": "codex", "enabled": True, "source_dir": str(src)}],
            output_dir=str(out)
        ),
    )

    _invoke(["sync"], cfg_path, monkeypatch)
    (src / "skill-a" / "SKILL.md").write_text("# updated v2", encoding="utf-8")
    result = _invoke(["sync"], cfg_path, monkeypatch)

    assert result.exit_code == 0
    assert "[sync]" in result.output
    assert "v2" in (out / "skill-a" / "SKILL.md").read_text()


def test_force_rebuilds_unchanged(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    src = tmp_path / "src"
    out = tmp_path / "out"
    cfg_path = tmp_path / "config.toml"
    _codex_skill(src, "skill-a")
    cfg_path.write_text(
        make_config_toml(
            [{"name": "p", "runtime": "codex", "enabled": True, "source_dir": str(src)}],
            output_dir=str(out)
        ),
    )

    _invoke(["sync"], cfg_path, monkeypatch)
    result = _invoke(["sync", "--force"], cfg_path, monkeypatch)

    assert result.exit_code == 0
    assert "[sync]" in result.output
    assert "0 skipped" in result.output


# ---------------------------------------------------------------------------
# dry-run
# ---------------------------------------------------------------------------


def test_dry_run_no_output_written(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    src = tmp_path / "src"
    out = tmp_path / "out"
    cfg_path = tmp_path / "config.toml"
    _codex_skill(src, "skill-a")
    cfg_path.write_text(
        make_config_toml(
            [{"name": "p", "runtime": "codex", "enabled": True, "source_dir": str(src)}],
            output_dir=str(out)
        ),
    )

    result = _invoke(["sync", "--dry-run"], cfg_path, monkeypatch)

    assert result.exit_code == 0
    assert "[dry-run]" in result.output
    assert not out.exists()


def test_dry_run_no_checksums_written(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    src = tmp_path / "src"
    out = tmp_path / "out"
    cfg_path = tmp_path / "config.toml"
    _codex_skill(src, "skill-a")
    cfg_path.write_text(
        make_config_toml(
            [{"name": "p", "runtime": "codex", "enabled": True, "source_dir": str(src)}],
            output_dir=str(out)
        ),
    )

    _invoke(["sync", "--dry-run"], cfg_path, monkeypatch)

    assert not (out / ".checksums").exists()


# ---------------------------------------------------------------------------
# --profile filter
# ---------------------------------------------------------------------------


def test_profile_filter_limits_sync(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    src_a = tmp_path / "src_a"
    src_b = tmp_path / "src_b"
    out = tmp_path / "out"
    cfg_path = tmp_path / "config.toml"
    _codex_skill(src_a, "skill-from-a")
    _codex_skill(src_b, "skill-from-b")
    cfg_path.write_text(
        make_config_toml([
            {"name": "profile-a", "runtime": "codex", "enabled": True, "source_dir": str(src_a)},
            {"name": "profile-b", "runtime": "codex", "enabled": True, "source_dir": str(src_b)},
        ], output_dir=str(out)),
    )

    result = _invoke(["sync", "--profile", "profile-a"], cfg_path, monkeypatch)

    assert result.exit_code == 0
    assert (out / "skill-from-a" / "SKILL.md").exists()
    assert not (out / "skill-from-b").exists()


def test_profile_filter_unknown_errors(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    src = tmp_path / "src"
    out = tmp_path / "out"
    cfg_path = tmp_path / "config.toml"
    _codex_skill(src, "skill-a")
    cfg_path.write_text(
        make_config_toml(
            [{"name": "p", "runtime": "codex", "enabled": True, "source_dir": str(src)}],
            output_dir=str(out)
        ),
    )

    result = _invoke(["sync", "--profile", "no-such"], cfg_path, monkeypatch)

    assert result.exit_code == 1
    assert "not found" in result.output


# ---------------------------------------------------------------------------
# orphan warning
# ---------------------------------------------------------------------------


def test_orphan_warning_on_full_sync(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    src = tmp_path / "src"
    out = tmp_path / "out"
    cfg_path = tmp_path / "config.toml"
    _codex_skill(src, "skill-a")
    (out / "old-orphan").mkdir(parents=True)
    cfg_path.write_text(
        make_config_toml(
            [{"name": "p", "runtime": "codex", "enabled": True, "source_dir": str(src)}],
            output_dir=str(out)
        ),
    )

    result = _invoke(["sync"], cfg_path, monkeypatch)

    assert result.exit_code == 0
    assert "old-orphan" in result.output
    assert (out / "old-orphan").exists()  # not deleted


def test_no_orphan_warning_on_profile_filter(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    src_a = tmp_path / "src_a"
    src_b = tmp_path / "src_b"
    out = tmp_path / "out"
    cfg_path = tmp_path / "config.toml"
    _codex_skill(src_a, "skill-from-a")
    _codex_skill(src_b, "skill-from-b")
    cfg_path.write_text(
        make_config_toml([
            {"name": "pa", "runtime": "codex", "enabled": True, "source_dir": str(src_a)},
            {"name": "pb", "runtime": "codex", "enabled": True, "source_dir": str(src_b)},
        ], output_dir=str(out)),
    )

    _invoke(["sync"], cfg_path, monkeypatch)  # full sync: both skills in output
    result = _invoke(["sync", "--profile", "pa"], cfg_path, monkeypatch)

    # skill-from-b exists in output but we're doing partial sync — should NOT warn
    assert "skill-from-b" not in result.output


# ---------------------------------------------------------------------------
# skills.json registry
# ---------------------------------------------------------------------------


def test_registry_written_after_sync(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    src = tmp_path / "src"
    out = tmp_path / "out"
    cfg_path = tmp_path / "config.toml"
    _codex_skill(src, "skill-a")
    cfg_path.write_text(
        make_config_toml(
            [{"name": "p", "runtime": "codex", "enabled": True, "source_dir": str(src)}],
            output_dir=str(out)
        ),
    )

    _invoke(["sync"], cfg_path, monkeypatch)

    registry = json.loads((out / "skills.json").read_text())
    assert registry["version"] == "1"
    names = [s["name"] for s in registry["skills"]]
    assert "skill-a" in names


def test_registry_updated_after_source_change(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    src = tmp_path / "src"
    out = tmp_path / "out"
    cfg_path = tmp_path / "config.toml"
    _codex_skill(src, "skill-a", body="v1")
    cfg_path.write_text(
        make_config_toml(
            [{"name": "p", "runtime": "codex", "enabled": True, "source_dir": str(src)}],
            output_dir=str(out)
        ),
    )

    _invoke(["sync"], cfg_path, monkeypatch)
    sha_v1 = json.loads((out / "skills.json").read_text())["skills"][0]["sha256"]

    (src / "skill-a" / "SKILL.md").write_text("# v2", encoding="utf-8")
    _invoke(["sync"], cfg_path, monkeypatch)
    sha_v2 = json.loads((out / "skills.json").read_text())["skills"][0]["sha256"]

    assert sha_v1 != sha_v2


# ---------------------------------------------------------------------------
# config show
# ---------------------------------------------------------------------------


def test_config_show_expands_paths(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    src = tmp_path / "src"
    out = tmp_path / "out"
    cfg_path = tmp_path / "config.toml"
    cfg_path.write_text(
        make_config_toml(
            [{"name": "p", "runtime": "codex", "enabled": True, "source_dir": str(src)}],
            output_dir=str(out)
        ),
    )

    result = _invoke(["config", "show"], cfg_path, monkeypatch)

    assert result.exit_code == 0
    parsed = tomllib.loads(result.output)
    assert "~" not in parsed["output_dir"]
    assert parsed["profiles"][0]["source_dir"] == str(src)


def test_config_show_no_config_file(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    cfg_path = tmp_path / "nonexistent.toml"

    result = _invoke(["config", "show"], cfg_path, monkeypatch)

    assert result.exit_code == 0
    parsed = tomllib.loads(result.output)
    assert parsed["context_mode"] == "lazy"


# ---------------------------------------------------------------------------
# Codex-specific consolidation features (via CLI)
# ---------------------------------------------------------------------------


def test_codex_references_included(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    src = tmp_path / "src"
    out = tmp_path / "out"
    cfg_path = tmp_path / "config.toml"
    skill_dir = _codex_skill(src, "skill-a")
    refs = skill_dir / "references"
    refs.mkdir()
    (refs / "ref.md").write_text("## Reference content", encoding="utf-8")
    cfg_path.write_text(
        make_config_toml(
            [{"name": "p", "runtime": "codex", "enabled": True, "source_dir": str(src)}],
            output_dir=str(out)
        ),
    )

    _invoke(["sync"], cfg_path, monkeypatch)

    content = (out / "skill-a" / "SKILL.md").read_text()
    assert "Reference content" in content


def test_codex_eager_injection(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    src = tmp_path / "src"
    out = tmp_path / "out"
    ctx = tmp_path / "AGENTS.md"
    cfg_path = tmp_path / "config.toml"
    skill_dir = _codex_skill(src, "skill-a")
    ctx.write_text("# Global context", encoding="utf-8")
    # Add @eager marker
    (skill_dir / "SKILL.md").write_text(
        "---\ndescription: test\n---\n<!-- @eager: extra.md -->\nBody.",
        encoding="utf-8",
    )
    (skill_dir / "extra.md").write_text("# Extra content", encoding="utf-8")
    cfg_path.write_text(
        make_config_toml([{"name": "p", "runtime": "codex", "enabled": True,
               "source_dir": str(src), "context_file": str(ctx),
               "context_mode": "eager"}], output_dir=str(out)),
    )

    _invoke(["sync"], cfg_path, monkeypatch)

    content = (out / "skill-a" / "SKILL.md").read_text()
    assert "Extra content" in content
    assert "Global context" in content


def test_codex_lazy_copies_context_flat(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    src = tmp_path / "src"
    out = tmp_path / "out"
    ctx = tmp_path / "AGENTS.md"
    cfg_path = tmp_path / "config.toml"
    _codex_skill(src, "skill-a")
    ctx.write_text("# Lazy context", encoding="utf-8")
    cfg_path.write_text(
        make_config_toml([{"name": "p", "runtime": "codex", "enabled": True,
               "source_dir": str(src), "context_file": str(ctx),
               "context_mode": "lazy"}], output_dir=str(out)),
    )

    _invoke(["sync"], cfg_path, monkeypatch)

    assert (out / "AGENTS.md").read_text() == "# Lazy context"


# ---------------------------------------------------------------------------
# Mixed runtimes
# ---------------------------------------------------------------------------


def test_mixed_runtimes_both_synced(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    codex_src = tmp_path / "codex_src"
    claude_src = tmp_path / "claude_src"
    out = tmp_path / "out"
    cfg_path = tmp_path / "config.toml"
    _codex_skill(codex_src, "codex-skill")
    _claude_cmd(claude_src, "claude-cmd")
    cfg_path.write_text(
        make_config_toml([
            {"name": "codex", "runtime": "codex", "enabled": True,
             "source_dir": str(codex_src)},
            {"name": "claude", "runtime": "claude", "enabled": True,
             "source_dir": str(claude_src)},
        ], output_dir=str(out)),
    )

    result = _invoke(["sync"], cfg_path, monkeypatch)

    assert result.exit_code == 0
    assert (out / "codex-skill" / "SKILL.md").exists()
    assert (out / "claude-cmd" / "SKILL.md").exists()
    assert "2 synced" in result.output


# ---------------------------------------------------------------------------
# Error scenarios
# ---------------------------------------------------------------------------


def test_sync_missing_source_dir_errors(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    out = tmp_path / "out"
    cfg_path = tmp_path / "config.toml"
    cfg_path.write_text(
        make_config_toml([{"name": "p", "runtime": "codex", "enabled": True,
               "source_dir": str(tmp_path / "no_such_dir")}], output_dir=str(out)),
    )

    result = _invoke(["sync"], cfg_path, monkeypatch)

    assert result.exit_code == 1
    assert "source_dir does not exist" in result.output


def test_sync_disabled_profile_skipped(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    src = tmp_path / "src"
    out = tmp_path / "out"
    cfg_path = tmp_path / "config.toml"
    _codex_skill(src, "skill-a")
    cfg_path.write_text(
        make_config_toml([{"name": "p", "runtime": "codex", "enabled": False,
               "source_dir": str(src)}], output_dir=str(out)),
    )

    result = _invoke(["sync"], cfg_path, monkeypatch)

    assert result.exit_code == 1
    assert "no enabled profiles" in result.output


def test_sync_nonexistent_context_file_succeeds(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """--context-file pointing to a nonexistent path must not error; skill syncs normally."""
    src = tmp_path / "src"
    out = tmp_path / "out"
    cfg_path = tmp_path / "config.toml"
    _codex_skill(src, "skill-a")
    cfg_path.write_text(
        make_config_toml(
            [{"name": "p", "runtime": "codex", "enabled": True, "source_dir": str(src)}],
            output_dir=str(out),
        ),
    )

    result = _invoke(
        ["sync", "--context-file", str(tmp_path / "nonexistent.md")],
        cfg_path,
        monkeypatch,
    )

    assert result.exit_code == 0
    assert (out / "skill-a" / "SKILL.md").exists()
