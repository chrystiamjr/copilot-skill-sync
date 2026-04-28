from __future__ import annotations

import os
import traceback
from dataclasses import replace
from pathlib import Path

import tomli_w
import typer

from . import __version__
from . import config as _config
from .models import CLIOverrides
from .runtimes.base import ConsolidationError
from .sync import SyncError, run_sync


def _version_callback(value: bool) -> None:
    if value:
        typer.echo(f"copilot-skill-sync {__version__}")
        raise typer.Exit()


app = typer.Typer(
    name="copilot-skill-sync",
    help="Sync AI runtime skills/commands into ~/.copilot/skills/.",
    no_args_is_help=True,
)


@app.callback()
def _main(
    version: bool = typer.Option(
        False, "--version", "-V", callback=_version_callback, is_eager=True, help="Show version."
    ),
) -> None:
    pass

config_app = typer.Typer(help="Config management commands.")
app.add_typer(config_app, name="config")


def _exit_user_error(msg: str) -> None:
    typer.echo(f"error: {msg}", err=True)
    raise typer.Exit(code=1)


def _exit_internal_error(exc: Exception) -> None:
    if os.environ.get("COPILOT_SKILL_SYNC_DEBUG") == "1":
        traceback.print_exc()
    else:
        typer.echo(f"internal error: {exc}", err=True)
    raise typer.Exit(code=2)


@app.command()
def init(
    runtime: str | None = typer.Option(None, "--runtime", help="codex|claude"),
    output_dir: str | None = typer.Option(None, "--output-dir"),
) -> None:
    """Detect runtimes and write (or merge) ~/.config/copilot-skill-sync/config.toml."""
    try:
        if runtime and runtime not in _config.VALID_RUNTIMES:
            _exit_user_error(
                f"invalid runtime '{runtime}' — must be one of {sorted(_config.VALID_RUNTIMES)}"
            )

        detected = _config.detect_runtimes()
        if runtime:
            detected = [p for p in detected if p.runtime == runtime]

        existing = _config.load_config()
        merged = _config.merge_config(existing, detected)

        if output_dir:
            merged = replace(merged, output_dir=output_dir)

        _config.write_config(merged)

        if not detected:
            typer.echo(
                "warn: no runtimes detected — config written with no profiles."
                " Edit ~/.config/copilot-skill-sync/config.toml to add profiles manually.",
                err=True,
            )
        else:
            existing_names = {p.name for p in existing.profiles}
            for p in detected:
                status = "skipped (already present)" if p.name in existing_names else "added"
                typer.echo(f"  {p.runtime}: {p.name} — {status}")

        typer.echo(f"config written to {_config.CONFIG_PATH}")

    except typer.Exit:
        raise
    except _config.ConfigError as e:
        _exit_user_error(str(e))
    except Exception as e:
        _exit_internal_error(e)


@app.command()
def sync(
    profile: str | None = typer.Option(
        None, "--profile", help="Limit to one profile by name."
    ),
    runtime: str | None = typer.Option(None, "--runtime", help="codex|claude"),
    source_dir: str | None = typer.Option(None, "--source-dir"),
    context_file: str | None = typer.Option(None, "--context-file"),
    output_dir: str | None = typer.Option(None, "--output-dir"),
    context_mode: str | None = typer.Option(
        None, "--context-mode", help="eager|lazy|none"
    ),
    force: bool = typer.Option(False, "--force", help="Ignore checksums and rebuild all."),
    dry_run: bool = typer.Option(False, "--dry-run", help="Preview without writing."),
) -> None:
    """Consolidate skills/commands from configured runtimes into ~/.copilot/skills/."""
    try:
        if runtime and runtime not in _config.VALID_RUNTIMES:
            _exit_user_error(f"invalid --runtime '{runtime}'")
        if context_mode and context_mode not in _config.VALID_CONTEXT_MODES:
            _exit_user_error(f"invalid --context-mode '{context_mode}'")

        cli = CLIOverrides(
            runtime=runtime,
            profile=profile,
            source_dir=source_dir,
            context_file=context_file,
            output_dir=output_dir,
            context_mode=context_mode,
            force=force,
            dry_run=dry_run,
        )

        config = _config.load_config()
        profiles = [p for p in config.profiles if p.enabled]

        if cli.profile:
            profiles = [p for p in profiles if p.name == cli.profile]
            if not profiles:
                _exit_user_error(f"profile '{cli.profile}' not found or not enabled")

        if cli.runtime:
            profiles = [p for p in profiles if p.runtime == cli.runtime]
            if not profiles:
                _exit_user_error(f"no enabled profiles for runtime '{cli.runtime}'")

        if not profiles:
            _exit_user_error("no enabled profiles — run 'init' first or check config")

        # Partial sync when a filter narrows scope or source/output are overridden
        # (avoids false orphan warnings and stale registry rewrites).
        is_full_sync = not any([
            cli.profile, cli.runtime, cli.source_dir, cli.output_dir,
        ])

        resolved = [_config.resolve_profile(p, config, cli) for p in profiles]
        results = run_sync(resolved, force=force, dry_run=dry_run, is_full_sync=is_full_sync)

        for r in results:
            tag = "[dry-run]" if r.dry_run else ("[skip]" if r.skipped else "[sync]")
            typer.echo(f"  {tag} {r.name} ({r.profile_name})")

        synced = sum(1 for r in results if not r.skipped and not r.dry_run)
        skipped = sum(1 for r in results if r.skipped)
        typer.echo(f"done — {synced} synced, {skipped} skipped")

    except typer.Exit:
        raise
    except (_config.ConfigError, SyncError, ConsolidationError) as e:
        _exit_user_error(str(e))
    except Exception as e:
        _exit_internal_error(e)


@config_app.command("show")
def config_show() -> None:
    """Print resolved effective config as TOML (paths expanded, defaults applied)."""
    try:
        if not _config.CONFIG_PATH.exists():
            typer.echo(
                f"# note: no config file found at {_config.CONFIG_PATH} — showing defaults"
            )
        config = _config.load_config()
        empty_cli = CLIOverrides()

        resolved_profiles = []
        for p in config.profiles:
            rp = _config.resolve_profile(p, config, empty_cli)
            entry: dict = {
                "name": rp.name,
                "runtime": rp.runtime,
                "enabled": rp.enabled,
                "source_dir": str(rp.source_dir),
                "context_file": str(rp.context_file),
                "context_mode": rp.context_mode,
            }
            resolved_profiles.append(entry)

        data: dict = {
            "output_dir": str(Path(config.output_dir).expanduser()),
            "context_mode": config.context_mode,
            "profiles": resolved_profiles,
        }
        typer.echo(tomli_w.dumps(data), nl=False)

    except typer.Exit:
        raise
    except _config.ConfigError as e:
        _exit_user_error(str(e))
    except Exception as e:
        _exit_internal_error(e)

