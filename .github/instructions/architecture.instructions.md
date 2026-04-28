---
description: 'Architecture and module boundary rules for copilot-skill-sync'
applyTo: 'src/**/*.py'
---

# Architecture boundaries

Read `AGENTS.md` first — it documents every module's responsibility and key invariants.

## Module map

| Module | Owns | Must NOT |
|--------|------|----------|
| `__init__.py` | `__version__` string only | Business logic |
| `cli.py` | Typer app, flag parsing, user-facing output | Business logic, filesystem I/O |
| `config.py` | TOML load/write, precedence merge, path expansion | Runtime orchestration |
| `models.py` | Frozen dataclasses: `Profile`, `AppConfig`, `SyncResult`, `CLIOverrides` | I/O, logic, imports from sync/config |
| `sync.py` | Orchestration: `run_sync`, `ChecksumStore`, `_sync_group` | Adapter-specific consolidation logic |
| `runtimes/base.py` | `RuntimeAdapter` ABC | Concrete implementation |
| `runtimes/codex.py` | Codex consolidation, checksum inputs, skill discovery | Config loading, output decisions |
| `runtimes/claude.py` | Claude consolidation, checksum inputs, skill discovery | Config loading, output decisions |

## Key invariants (never break these)

- `ChecksumStore` lives in `sync.py` — not in `models.py`
- `models.py` is pure dataclasses — no imports from `sync`, `config`, or `runtimes`
- `_utc_now()` is captured **once per `_sync_group` call** — all skills in a group share the same `synced_at`
- `dataclasses.replace()` is used for `AppConfig` mutations — never reconstruct manually
- `ResolvedProfile` fields are never `None` after config resolution — defaults are applied upstream
- `cli.py` calls `run_sync()` and handles `SyncError` — it does not implement sync logic itself

## Precedence chain (do not reorder)

```
CLI flag > profile.context_mode > config.context_mode (global) > hardcoded default ("lazy")
```

## Adding a new runtime

1. Create `runtimes/<name>.py` implementing `RuntimeAdapter` ABC
2. Register in `sync.py` runtime dispatch map
3. Add `runtime = "<name>"` as a valid value in `config.py` validation
4. Add adapter unit tests in `tests/runtimes/test_<name>.py`

## What to avoid

- Adding I/O to `models.py`
- Putting orchestration logic in `cli.py`
- Importing `sync.py` from `models.py` (creates a cycle)
- Creating new abstractions for single-use cases
- Adding new layers without a clear multi-use justification
