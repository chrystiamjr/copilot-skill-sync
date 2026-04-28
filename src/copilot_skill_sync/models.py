from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path


@dataclass
class Profile:
    name: str
    runtime: str
    enabled: bool = True
    source_dir: str | None = None    # raw string from TOML, expanded at resolution time
    context_file: str | None = None
    context_mode: str | None = None  # None = inherit global default


@dataclass
class AppConfig:
    output_dir: str = "~/.copilot/skills"
    context_mode: str = "lazy"
    profiles: list[Profile] = field(default_factory=list)


@dataclass(frozen=True)
class RuntimeDefaults:
    source_dir: Path
    context_file: Path


@dataclass
class ResolvedProfile:
    """All fields fully resolved after precedence merge — no Nones."""
    name: str
    runtime: str
    enabled: bool
    source_dir: Path
    context_file: Path
    context_mode: str
    output_dir: Path


@dataclass
class CLIOverrides:
    runtime: str | None = None       # filter: only run profiles of this runtime type
    profile: str | None = None       # filter: select profile by name
    source_dir: str | None = None    # field override
    context_file: str | None = None
    output_dir: str | None = None
    context_mode: str | None = None
    force: bool = False
    dry_run: bool = False


@dataclass
class SyncResult:
    name: str
    profile_name: str
    skipped: bool
    dry_run: bool
    lines: int = 0
    size_bytes: int = 0
    sha256: str = ""
    synced_at: str = ""
