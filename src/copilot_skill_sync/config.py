from __future__ import annotations

import tomllib
from pathlib import Path

import tomli_w

from .models import AppConfig, CLIOverrides, Profile, ResolvedProfile, RuntimeDefaults

RUNTIME_DEFAULTS: dict[str, RuntimeDefaults] = {
    "codex": RuntimeDefaults(
        source_dir=Path("~/.codex/skills").expanduser(),
        context_file=Path("~/.codex/AGENTS.md").expanduser(),
    ),
    "claude": RuntimeDefaults(
        source_dir=Path("~/.claude/commands").expanduser(),
        context_file=Path("~/.claude/CLAUDE.md").expanduser(),
    ),
}

CONFIG_PATH = Path("~/.config/copilot-skill-sync/config.toml").expanduser()
DEFAULT_OUTPUT_DIR = "~/.copilot/skills"
DEFAULT_CONTEXT_MODE = "lazy"
VALID_RUNTIMES = frozenset({"codex", "claude"})
VALID_CONTEXT_MODES = frozenset({"eager", "lazy", "none"})


class ConfigError(Exception):
    pass


def _validate_runtime(runtime: str, context: str) -> None:
    if runtime not in VALID_RUNTIMES:
        raise ConfigError(
            f"{context}: invalid runtime '{runtime}' — must be one of {sorted(VALID_RUNTIMES)}"
        )


def _validate_context_mode(mode: str, context: str) -> None:
    if mode not in VALID_CONTEXT_MODES:
        raise ConfigError(
            f"{context}: invalid context_mode '{mode}'"
            f" — must be one of {sorted(VALID_CONTEXT_MODES)}"
        )


def load_config(path: Path | None = None) -> AppConfig:
    config_path: Path = path if path is not None else CONFIG_PATH

    if not config_path.exists():
        return AppConfig()

    with config_path.open("rb") as f:
        raw = tomllib.load(f)

    output_dir: str = raw.get("output_dir", DEFAULT_OUTPUT_DIR)
    context_mode: str = raw.get("context_mode", DEFAULT_CONTEXT_MODE)
    _validate_context_mode(context_mode, "config.context_mode")

    profiles: list[Profile] = []
    seen_names: set[str] = set()

    for idx, p in enumerate(raw.get("profiles", [])):
        name = p.get("name")
        if not name:
            raise ConfigError(f"profiles[{idx}]: missing required field 'name'")
        if name in seen_names:
            raise ConfigError(f"profiles[{idx}]: duplicate profile name '{name}'")
        seen_names.add(name)

        runtime = p.get("runtime")
        if not runtime:
            raise ConfigError(f"profile '{name}': missing required field 'runtime'")
        _validate_runtime(runtime, f"profile '{name}'")

        pctx = p.get("context_mode")
        if pctx is not None:
            _validate_context_mode(pctx, f"profile '{name}'.context_mode")

        profiles.append(
            Profile(
                name=name,
                runtime=runtime,
                enabled=p.get("enabled", True),
                source_dir=p.get("source_dir"),
                context_file=p.get("context_file"),
                context_mode=pctx,
            )
        )

    return AppConfig(output_dir=output_dir, context_mode=context_mode, profiles=profiles)


def _profile_dict(p: Profile) -> dict:
    d: dict = {"name": p.name, "runtime": p.runtime, "enabled": p.enabled}
    if p.source_dir is not None:
        d["source_dir"] = p.source_dir
    if p.context_file is not None:
        d["context_file"] = p.context_file
    if p.context_mode is not None:
        d["context_mode"] = p.context_mode
    return d


def write_config(config: AppConfig, path: Path | None = None) -> None:
    config_path: Path = path if path is not None else CONFIG_PATH
    data: dict = {
        "output_dir": config.output_dir,
        "context_mode": config.context_mode,
        "profiles": [_profile_dict(p) for p in config.profiles],
    }

    config_path.parent.mkdir(parents=True, exist_ok=True)
    config_path.write_text(tomli_w.dumps(data), encoding="utf-8")


def merge_config(existing: AppConfig, new_profiles: list[Profile]) -> AppConfig:
    existing_names = {p.name for p in existing.profiles}
    merged = existing.profiles + [p for p in new_profiles if p.name not in existing_names]
    return AppConfig(
        output_dir=existing.output_dir,
        context_mode=existing.context_mode,
        profiles=merged,
    )


def detect_runtimes(
    codex_src: Path | None = None,
    claude_src: Path | None = None,
) -> list[Profile]:
    codex_path = codex_src or RUNTIME_DEFAULTS["codex"].source_dir
    claude_path = claude_src or RUNTIME_DEFAULTS["claude"].source_dir
    detected: list[Profile] = []
    if codex_path.is_dir():
        detected.append(Profile(name="codex-default", runtime="codex", enabled=True))
    if claude_path.is_dir():
        detected.append(Profile(name="claude-default", runtime="claude", enabled=True))
    return detected


def resolve_profile(
    profile: Profile,
    app_config: AppConfig,
    cli: CLIOverrides,
) -> ResolvedProfile:
    if profile.runtime not in RUNTIME_DEFAULTS:
        raise ConfigError(f"profile '{profile.name}': unknown runtime '{profile.runtime}'")

    if cli.context_mode:
        _validate_context_mode(cli.context_mode, "--context-mode flag")

    defaults = RUNTIME_DEFAULTS[profile.runtime]
    source_dir = Path(cli.source_dir or profile.source_dir or str(defaults.source_dir)).expanduser()
    context_file = Path(
        cli.context_file or profile.context_file or str(defaults.context_file)
    ).expanduser()
    output_dir = Path(cli.output_dir or app_config.output_dir).expanduser()
    context_mode = cli.context_mode or profile.context_mode or app_config.context_mode

    return ResolvedProfile(
        name=profile.name,
        runtime=profile.runtime,
        enabled=profile.enabled,
        source_dir=source_dir,
        context_file=context_file,
        context_mode=context_mode,
        output_dir=output_dir,
    )
