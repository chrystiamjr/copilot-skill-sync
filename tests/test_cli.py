from __future__ import annotations

import tomllib
from pathlib import Path

import pytest
from conftest import make_claude_skill, make_codex_skill  # noqa: F401 (re-exported for tests)
from typer.testing import CliRunner

from copilot_skill_sync.cli import app

runner = CliRunner()


def _write_config(config_path: Path, content: str) -> None:
    config_path.parent.mkdir(parents=True, exist_ok=True)
    config_path.write_text(content, encoding="utf-8")


# ---------------------------------------------------------------------------
# init
# ---------------------------------------------------------------------------


def test_init_detects_codex(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    from copilot_skill_sync import config as cfg_mod
    from copilot_skill_sync.models import Profile

    cfg_path = tmp_path / "config.toml"
    monkeypatch.setattr(cfg_mod, "CONFIG_PATH", cfg_path)
    monkeypatch.setattr(
        cfg_mod, "detect_runtimes",
        lambda **_: [Profile(name="codex-default", runtime="codex", enabled=True)],
    )

    result = runner.invoke(app, ["init"])

    assert result.exit_code == 0, result.output
    assert "codex-default" in result.output
    assert cfg_path.exists()


def test_init_invalid_runtime(tmp_path: Path) -> None:
    result = runner.invoke(app, ["init", "--runtime", "invalid"])
    assert result.exit_code == 1
    assert "invalid runtime" in result.output


def test_init_no_detection_warns_not_errors(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from copilot_skill_sync import config as cfg_mod
    cfg_path = tmp_path / "config.toml"
    monkeypatch.setattr(cfg_mod, "CONFIG_PATH", cfg_path)
    monkeypatch.setattr(cfg_mod, "detect_runtimes", lambda **_: [])

    result = runner.invoke(app, ["init"])

    assert result.exit_code == 0
    assert "no runtimes detected" in result.output
    assert cfg_path.exists()


def test_init_merges_existing_config(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    from copilot_skill_sync import config as cfg_mod
    from copilot_skill_sync.models import Profile
    cfg_path = tmp_path / "config.toml"

    _write_config(
        cfg_path,
        'output_dir = "~/.copilot/skills"\ncontext_mode = "lazy"\n\n'
        '[[profiles]]\nname = "existing"\nruntime = "claude"\nenabled = true\n',
    )

    monkeypatch.setattr(cfg_mod, "CONFIG_PATH", cfg_path)
    monkeypatch.setattr(
        cfg_mod, "detect_runtimes",
        lambda **_: [Profile(name="codex-new", runtime="codex", enabled=True)],
    )

    result = runner.invoke(app, ["init"])

    assert result.exit_code == 0
    raw = tomllib.loads(cfg_path.read_text())
    names = [p["name"] for p in raw["profiles"]]
    assert "existing" in names
    assert "codex-new" in names


# ---------------------------------------------------------------------------
# sync
# ---------------------------------------------------------------------------


def _config_toml(src: Path, out: Path, runtime: str = "codex") -> str:
    return (
        f'output_dir = "{out}"\n'
        f'context_mode = "lazy"\n\n'
        f'[[profiles]]\n'
        f'name = "test"\n'
        f'runtime = "{runtime}"\n'
        f'enabled = true\n'
        f'source_dir = "{src}"\n'
    )


def test_sync_runs_and_prints_results(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    src = tmp_path / "src"
    out = tmp_path / "out"
    make_codex_skill(src, "skill-a")
    cfg_path = tmp_path / "config.toml"
    _write_config(cfg_path, _config_toml(src, out))

    from copilot_skill_sync import config as cfg_mod
    monkeypatch.setattr(cfg_mod, "CONFIG_PATH", cfg_path)

    result = runner.invoke(app, ["sync"])

    assert result.exit_code == 0
    assert "skill-a" in result.output
    assert "done" in result.output


def test_sync_dry_run_writes_nothing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    src = tmp_path / "src"
    out = tmp_path / "out"
    make_codex_skill(src, "skill-a")
    cfg_path = tmp_path / "config.toml"
    _write_config(cfg_path, _config_toml(src, out))

    from copilot_skill_sync import config as cfg_mod
    monkeypatch.setattr(cfg_mod, "CONFIG_PATH", cfg_path)

    result = runner.invoke(app, ["sync", "--dry-run"])

    assert result.exit_code == 0
    assert not out.exists()
    assert "[dry-run]" in result.output


def test_sync_invalid_runtime_flag(tmp_path: Path) -> None:
    result = runner.invoke(app, ["sync", "--runtime", "invalid"])
    assert result.exit_code == 1
    assert "invalid --runtime" in result.output


def test_sync_invalid_context_mode_flag(tmp_path: Path) -> None:
    result = runner.invoke(app, ["sync", "--context-mode", "bad"])
    assert result.exit_code == 1
    assert "invalid --context-mode" in result.output


def test_sync_unknown_profile_flag(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    src = tmp_path / "src"
    out = tmp_path / "out"
    make_codex_skill(src, "skill-a")
    cfg_path = tmp_path / "config.toml"
    _write_config(cfg_path, _config_toml(src, out))

    from copilot_skill_sync import config as cfg_mod
    monkeypatch.setattr(cfg_mod, "CONFIG_PATH", cfg_path)

    result = runner.invoke(app, ["sync", "--profile", "nonexistent"])
    assert result.exit_code == 1
    assert "not found" in result.output


def test_sync_no_profiles_errors(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    cfg_path = tmp_path / "config.toml"
    _write_config(cfg_path, 'output_dir = "~/.copilot/skills"\ncontext_mode = "lazy"\n')

    from copilot_skill_sync import config as cfg_mod
    monkeypatch.setattr(cfg_mod, "CONFIG_PATH", cfg_path)

    result = runner.invoke(app, ["sync"])
    assert result.exit_code == 1
    assert "no enabled profiles" in result.output


def test_sync_skip_on_second_run(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    src = tmp_path / "src"
    out = tmp_path / "out"
    make_codex_skill(src, "skill-a")
    cfg_path = tmp_path / "config.toml"
    _write_config(cfg_path, _config_toml(src, out))

    from copilot_skill_sync import config as cfg_mod
    monkeypatch.setattr(cfg_mod, "CONFIG_PATH", cfg_path)

    runner.invoke(app, ["sync"])
    result = runner.invoke(app, ["sync"])

    assert result.exit_code == 0
    assert "[skip]" in result.output


def test_sync_force_rebuilds(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    src = tmp_path / "src"
    out = tmp_path / "out"
    make_codex_skill(src, "skill-a")
    cfg_path = tmp_path / "config.toml"
    _write_config(cfg_path, _config_toml(src, out))

    from copilot_skill_sync import config as cfg_mod
    monkeypatch.setattr(cfg_mod, "CONFIG_PATH", cfg_path)

    runner.invoke(app, ["sync"])
    result = runner.invoke(app, ["sync", "--force"])

    assert result.exit_code == 0
    assert "[sync]" in result.output


# ---------------------------------------------------------------------------
# config show
# ---------------------------------------------------------------------------


def test_config_show_outputs_toml(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    src = tmp_path / "src"
    out = tmp_path / "out"
    cfg_path = tmp_path / "config.toml"
    _write_config(cfg_path, _config_toml(src, out))

    from copilot_skill_sync import config as cfg_mod
    monkeypatch.setattr(cfg_mod, "CONFIG_PATH", cfg_path)

    result = runner.invoke(app, ["config", "show"])

    assert result.exit_code == 0
    parsed = tomllib.loads(result.output)
    assert "output_dir" in parsed
    assert "profiles" in parsed


def test_config_show_expands_tilde(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    cfg_path = tmp_path / "config.toml"
    _write_config(
        cfg_path,
        'output_dir = "~/.copilot/skills"\ncontext_mode = "lazy"\n\n'
        '[[profiles]]\nname = "p"\nruntime = "codex"\nenabled = true\n',
    )

    from copilot_skill_sync import config as cfg_mod
    monkeypatch.setattr(cfg_mod, "CONFIG_PATH", cfg_path)

    result = runner.invoke(app, ["config", "show"])

    assert result.exit_code == 0
    assert "~" not in result.output  # all paths expanded


def test_config_show_no_config_uses_defaults(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    cfg_path = tmp_path / "nonexistent.toml"

    from copilot_skill_sync import config as cfg_mod
    monkeypatch.setattr(cfg_mod, "CONFIG_PATH", cfg_path)

    result = runner.invoke(app, ["config", "show"])

    assert result.exit_code == 0
    parsed = tomllib.loads(result.output)
    assert parsed["context_mode"] == "lazy"


# ---------------------------------------------------------------------------
# Exit codes
# ---------------------------------------------------------------------------


def test_exit_code_1_on_user_error(tmp_path: Path) -> None:
    result = runner.invoke(app, ["sync", "--runtime", "bad"])
    assert result.exit_code == 1


def test_exit_code_0_on_success(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    src = tmp_path / "src"
    out = tmp_path / "out"
    make_codex_skill(src, "skill-a")
    cfg_path = tmp_path / "config.toml"
    _write_config(cfg_path, _config_toml(src, out))

    from copilot_skill_sync import config as cfg_mod
    monkeypatch.setattr(cfg_mod, "CONFIG_PATH", cfg_path)

    result = runner.invoke(app, ["sync"])
    assert result.exit_code == 0


# ---------------------------------------------------------------------------
# Additional coverage (self-review section 7)
# ---------------------------------------------------------------------------


def test_config_show_includes_disabled_profiles(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """config show must render ALL profiles regardless of enabled flag."""
    cfg_path = tmp_path / "config.toml"
    _write_config(
        cfg_path,
        'output_dir = "~/.copilot/skills"\ncontext_mode = "lazy"\n\n'
        '[[profiles]]\nname = "enabled-p"\nruntime = "codex"\nenabled = true\n\n'
        '[[profiles]]\nname = "disabled-p"\nruntime = "claude"\nenabled = false\n',
    )

    from copilot_skill_sync import config as cfg_mod
    monkeypatch.setattr(cfg_mod, "CONFIG_PATH", cfg_path)

    result = runner.invoke(app, ["config", "show"])

    assert result.exit_code == 0
    parsed = tomllib.loads(result.output)
    names = [p["name"] for p in parsed["profiles"]]
    assert "enabled-p" in names
    assert "disabled-p" in names


def test_init_output_dir_flag_preserves_context_mode(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """init --output-dir must keep existing context_mode, not reset to default."""
    from copilot_skill_sync import config as cfg_mod
    from copilot_skill_sync.models import Profile

    cfg_path = tmp_path / "config.toml"
    _write_config(
        cfg_path,
        'output_dir = "~/.copilot/skills"\ncontext_mode = "eager"\n',
    )
    monkeypatch.setattr(cfg_mod, "CONFIG_PATH", cfg_path)
    monkeypatch.setattr(cfg_mod, "detect_runtimes", lambda **_: [
        Profile(name="codex-default", runtime="codex", enabled=True)
    ])

    new_out = tmp_path / "new-out"
    runner.invoke(app, ["init", "--output-dir", str(new_out)])

    raw = tomllib.loads(cfg_path.read_text())
    assert raw["context_mode"] == "eager"
    assert raw["output_dir"] == str(new_out)


def test_sync_missing_skill_md_exits_user_error(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Codex skill dir without SKILL.md raises ConsolidationError → exit code 1."""
    src = tmp_path / "src"
    out = tmp_path / "out"
    (src / "my-skill").mkdir(parents=True)  # dir exists but no SKILL.md
    cfg_path = tmp_path / "config.toml"
    _write_config(cfg_path, _config_toml(src, out))

    from copilot_skill_sync import config as cfg_mod
    monkeypatch.setattr(cfg_mod, "CONFIG_PATH", cfg_path)

    result = runner.invoke(app, ["sync"])

    assert result.exit_code == 1
    assert "SKILL.md" in result.output
