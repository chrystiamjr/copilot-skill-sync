from __future__ import annotations

import textwrap
from pathlib import Path

import pytest

from copilot_skill_sync.config import (
    DEFAULT_CONTEXT_MODE,
    DEFAULT_OUTPUT_DIR,
    RUNTIME_DEFAULTS,
    ConfigError,
    detect_runtimes,
    load_config,
    merge_config,
    resolve_profile,
    write_config,
)
from copilot_skill_sync.models import AppConfig, CLIOverrides, Profile
from copilot_skill_sync.sync import ChecksumStore

# ---------------------------------------------------------------------------
# load_config
# ---------------------------------------------------------------------------


def test_load_config_missing_file(tmp_path: Path) -> None:
    config = load_config(tmp_path / "missing.toml")
    assert config.output_dir == DEFAULT_OUTPUT_DIR
    assert config.context_mode == DEFAULT_CONTEXT_MODE
    assert config.profiles == []


def test_load_config_minimal(tmp_path: Path) -> None:
    p = tmp_path / "config.toml"
    p.write_text('output_dir = "~/.custom/skills"\n')
    config = load_config(p)
    assert config.output_dir == "~/.custom/skills"
    assert config.context_mode == DEFAULT_CONTEXT_MODE
    assert config.profiles == []


def test_load_config_full(tmp_path: Path) -> None:
    p = tmp_path / "config.toml"
    p.write_text(
        textwrap.dedent("""\
        output_dir = "~/.copilot/skills"
        context_mode = "eager"

        [[profiles]]
        name = "codex-default"
        runtime = "codex"
        enabled = true
        source_dir = "~/.codex/skills"
        context_file = "~/.codex/AGENTS.md"
        context_mode = "lazy"

        [[profiles]]
        name = "claude-default"
        runtime = "claude"
        enabled = false
        """)
    )
    config = load_config(p)
    assert config.context_mode == "eager"
    assert len(config.profiles) == 2
    assert config.profiles[0].name == "codex-default"
    assert config.profiles[0].context_mode == "lazy"
    assert config.profiles[1].enabled is False
    assert config.profiles[1].context_mode is None


def test_load_config_invalid_runtime(tmp_path: Path) -> None:
    p = tmp_path / "config.toml"
    p.write_text('[[profiles]]\nname = "x"\nruntime = "gpt"\n')
    with pytest.raises(ConfigError, match="invalid runtime"):
        load_config(p)


def test_load_config_invalid_context_mode(tmp_path: Path) -> None:
    p = tmp_path / "config.toml"
    p.write_text('context_mode = "auto"\n')
    with pytest.raises(ConfigError, match="invalid context_mode"):
        load_config(p)


def test_load_config_invalid_profile_context_mode(tmp_path: Path) -> None:
    p = tmp_path / "config.toml"
    p.write_text('[[profiles]]\nname = "x"\nruntime = "codex"\ncontext_mode = "bad"\n')
    with pytest.raises(ConfigError, match="invalid context_mode"):
        load_config(p)


def test_load_config_duplicate_profile_names(tmp_path: Path) -> None:
    p = tmp_path / "config.toml"
    p.write_text(
        textwrap.dedent("""\
        [[profiles]]
        name = "foo"
        runtime = "codex"

        [[profiles]]
        name = "foo"
        runtime = "claude"
        """)
    )
    with pytest.raises(ConfigError, match="duplicate profile name"):
        load_config(p)


def test_load_config_missing_profile_name(tmp_path: Path) -> None:
    p = tmp_path / "config.toml"
    p.write_text('[[profiles]]\nruntime = "codex"\n')
    with pytest.raises(ConfigError, match="missing required field 'name'"):
        load_config(p)


def test_load_config_missing_profile_runtime(tmp_path: Path) -> None:
    p = tmp_path / "config.toml"
    p.write_text('[[profiles]]\nname = "foo"\n')
    with pytest.raises(ConfigError, match="missing required field 'runtime'"):
        load_config(p)


# ---------------------------------------------------------------------------
# write_config / round-trip
# ---------------------------------------------------------------------------


def test_write_and_load_roundtrip(tmp_path: Path) -> None:
    p = tmp_path / "config.toml"
    config = AppConfig(
        output_dir="~/.copilot/skills",
        context_mode="lazy",
        profiles=[
            Profile(
                name="codex-default", runtime="codex", enabled=True, source_dir="~/.codex/skills"
            ),
            Profile(name="claude-default", runtime="claude", enabled=False),
        ],
    )
    write_config(config, p)
    loaded = load_config(p)
    assert loaded.output_dir == "~/.copilot/skills"
    assert loaded.context_mode == "lazy"
    assert len(loaded.profiles) == 2
    assert loaded.profiles[0].source_dir == "~/.codex/skills"
    assert loaded.profiles[1].enabled is False


def test_write_config_creates_parent_dirs(tmp_path: Path) -> None:
    p = tmp_path / "nested" / "dir" / "config.toml"
    write_config(AppConfig(), p)
    assert p.exists()


# ---------------------------------------------------------------------------
# resolve_profile — precedence chain
# ---------------------------------------------------------------------------


def test_resolve_profile_uses_runtime_defaults() -> None:
    profile = Profile(name="p", runtime="codex")
    config = AppConfig()
    resolved = resolve_profile(profile, config, CLIOverrides())
    assert resolved.source_dir == RUNTIME_DEFAULTS["codex"].source_dir
    assert resolved.context_file == RUNTIME_DEFAULTS["codex"].context_file
    assert resolved.context_mode == DEFAULT_CONTEXT_MODE
    assert resolved.output_dir == Path(DEFAULT_OUTPUT_DIR).expanduser()


def test_resolve_profile_overrides_runtime_defaults() -> None:
    profile = Profile(name="p", runtime="codex", source_dir="/custom/skills")
    resolved = resolve_profile(profile, AppConfig(), CLIOverrides())
    assert resolved.source_dir == Path("/custom/skills")


def test_resolve_profile_context_mode_profile_overrides_global() -> None:
    profile = Profile(name="p", runtime="codex", context_mode="eager")
    config = AppConfig(context_mode="none")
    resolved = resolve_profile(profile, config, CLIOverrides())
    assert resolved.context_mode == "eager"


def test_resolve_profile_global_context_mode_overrides_default() -> None:
    profile = Profile(name="p", runtime="codex")
    config = AppConfig(context_mode="none")
    resolved = resolve_profile(profile, config, CLIOverrides())
    assert resolved.context_mode == "none"


def test_resolve_profile_cli_context_mode_overrides_all() -> None:
    profile = Profile(name="p", runtime="codex", context_mode="eager")
    config = AppConfig(context_mode="none")
    resolved = resolve_profile(profile, config, CLIOverrides(context_mode="lazy"))
    assert resolved.context_mode == "lazy"


def test_resolve_profile_cli_source_dir_override() -> None:
    profile = Profile(name="p", runtime="codex")
    resolved = resolve_profile(profile, AppConfig(), CLIOverrides(source_dir="/override"))
    assert resolved.source_dir == Path("/override")


def test_resolve_profile_cli_output_dir_override() -> None:
    profile = Profile(name="p", runtime="codex")
    config = AppConfig(output_dir="/default/out")
    resolved = resolve_profile(profile, config, CLIOverrides(output_dir="/cli/out"))
    assert resolved.output_dir == Path("/cli/out")


def test_resolve_profile_invalid_cli_context_mode() -> None:
    with pytest.raises(ConfigError, match="invalid context_mode"):
        resolve_profile(
            Profile(name="p", runtime="codex"), AppConfig(), CLIOverrides(context_mode="bad")
        )


def test_resolve_profile_unknown_runtime() -> None:
    with pytest.raises(ConfigError, match="unknown runtime"):
        resolve_profile(Profile(name="p", runtime="gpt"), AppConfig(), CLIOverrides())


# ---------------------------------------------------------------------------
# merge_config
# ---------------------------------------------------------------------------


def test_merge_config_adds_new_profiles() -> None:
    existing = AppConfig(profiles=[Profile(name="a", runtime="codex")])
    new = [Profile(name="b", runtime="claude"), Profile(name="a", runtime="codex")]
    merged = merge_config(existing, new)
    assert len(merged.profiles) == 2
    assert merged.profiles[0].name == "a"
    assert merged.profiles[1].name == "b"


def test_merge_config_preserves_existing_values() -> None:
    existing = AppConfig(
        output_dir="/custom",
        context_mode="eager",
        profiles=[Profile(name="a", runtime="codex", source_dir="/old")],
    )
    merged = merge_config(existing, [Profile(name="b", runtime="claude")])
    assert merged.output_dir == "/custom"
    assert merged.context_mode == "eager"
    assert merged.profiles[0].source_dir == "/old"


def test_merge_config_empty_new() -> None:
    existing = AppConfig(profiles=[Profile(name="a", runtime="codex")])
    merged = merge_config(existing, [])
    assert len(merged.profiles) == 1


# ---------------------------------------------------------------------------
# detect_runtimes
# ---------------------------------------------------------------------------


def test_detect_runtimes_codex(tmp_path: Path) -> None:
    codex = tmp_path / "codex"
    codex.mkdir()
    detected = detect_runtimes(codex_src=codex, claude_src=tmp_path / "nope")
    assert len(detected) == 1
    assert detected[0].runtime == "codex"
    assert detected[0].name == "codex-default"


def test_detect_runtimes_claude(tmp_path: Path) -> None:
    claude = tmp_path / "claude"
    claude.mkdir()
    detected = detect_runtimes(codex_src=tmp_path / "nope", claude_src=claude)
    assert len(detected) == 1
    assert detected[0].runtime == "claude"


def test_detect_runtimes_both(tmp_path: Path) -> None:
    (tmp_path / "codex").mkdir()
    (tmp_path / "claude").mkdir()
    detected = detect_runtimes(codex_src=tmp_path / "codex", claude_src=tmp_path / "claude")
    runtimes = {p.runtime for p in detected}
    assert runtimes == {"codex", "claude"}


def test_detect_runtimes_none(tmp_path: Path) -> None:
    detected = detect_runtimes(codex_src=tmp_path / "x", claude_src=tmp_path / "y")
    assert detected == []


# ---------------------------------------------------------------------------
# ChecksumStore
# ---------------------------------------------------------------------------


def test_checksum_store_load_missing(tmp_path: Path) -> None:
    store = ChecksumStore.load(tmp_path / ".checksums")
    assert store.get("anything") is None


def test_checksum_store_roundtrip(tmp_path: Path) -> None:
    path = tmp_path / ".checksums"
    store = ChecksumStore.load(path)
    store.set("skill-a", "abc123")
    store.set("skill-b", "def456")
    store.save()

    loaded = ChecksumStore.load(path)
    assert loaded.get("skill-a") == "abc123"
    assert loaded.get("skill-b") == "def456"
    assert loaded.get("missing") is None


def test_checksum_store_clear_and_save(tmp_path: Path) -> None:
    path = tmp_path / ".checksums"
    store = ChecksumStore.load(path)
    store.set("skill-a", "abc123")
    store.save()
    store.clear()
    store.save()

    loaded = ChecksumStore.load(path)
    assert loaded.get("skill-a") is None


def test_checksum_store_overwrite_entry(tmp_path: Path) -> None:
    path = tmp_path / ".checksums"
    store = ChecksumStore.load(path)
    store.set("skill-a", "old")
    store.save()
    store.set("skill-a", "new")
    store.save()

    loaded = ChecksumStore.load(path)
    assert loaded.get("skill-a") == "new"
