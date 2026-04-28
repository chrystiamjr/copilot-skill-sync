# AGENTS.md — copilot-skill-sync

Source of truth for AI agents (GitHub Copilot Coding Agent, Codex, Claude Code) working on this repository.

---

## What this project does

`copilot-skill-sync` is a Python 3.13 CLI that consolidates AI runtime skills and commands from Codex (`~/.codex/skills/`) and Claude (`~/.claude/commands/`) into a unified output directory (`~/.copilot/skills/`).

Each skill is transformed into a `SKILL.md` output file, optionally with context (AGENTS.md, CLAUDE.md) injected inline (eager) or copied flat (lazy).

---

## Architecture

```
src/copilot_skill_sync/
  __init__.py          version string only (__version__)
  __main__.py          PyInstaller + `python -m` entrypoint — calls app()
  cli.py               Typer app: init, sync, config show commands
  config.py            TOML load/write, runtime detection, precedence merge, profile resolution
  models.py            Pure domain dataclasses: Profile, AppConfig, ResolvedProfile, CLIOverrides, SyncResult
  sync.py              Orchestration: SyncError, ChecksumStore, run_sync and helpers
  runtimes/
    __init__.py        get_adapter(runtime) factory
    base.py            RuntimeAdapter ABC + insert_after_frontmatter + perform_consolidation
    codex.py           CodexAdapter: SKILL.md + @eager + _shared + references consolidation
    claude.py          ClaudeAdapter: flat .md → SKILL.md copy

tests/
  conftest.py          Shared helpers: make_codex_skill, make_claude_skill, make_config_toml
  test_cli.py          CLI integration tests via typer.testing.CliRunner
  test_config.py       Config loading, precedence, merge, validation
  test_sync.py         Sync orchestration, checksum, skip, force, dry-run, orphan, registry
  test_integration.py  End-to-end: init → sync flows
  runtimes/
    test_codex.py      CodexAdapter unit tests
    test_claude.py     ClaudeAdapter unit tests
```

---

## Key invariants

- `ChecksumStore` lives in `sync.py`, not `models.py`. Models are pure domain dataclasses with no I/O.
- `models.py` contains no I/O, no validation logic, no imports from other project modules.
- `ResolvedProfile` has no `None` fields — all defaults are resolved before it is constructed.
- `_build_skill_map` runs `discover_skills` exactly once per profile (no double I/O).
- `_utc_now()` is called once per `_sync_group` invocation and passed through — all skills in a group share the same `synced_at` timestamp.
- `_write_registry` accepts `synced_at: str` as a parameter instead of calling `_utc_now()` internally — ensures `SyncResult.synced_at` and `skills.json` match exactly.
- `out_skill_dir.mkdir(parents=True, exist_ok=True)` is called explicitly in `codex.py` before the loose-file copy loop, independent of `perform_consolidation`.
- `perform_consolidation` and `insert_after_frontmatter` are module-level functions in `base.py`, not methods.
- Config validation happens in `config.py` at load time; `sync.py` trusts resolved profiles.

---

## Precedence chain

```
CLI flag > profile.context_mode > config.context_mode (global) > hardcoded default (lazy)
```

For all other fields:
```
CLI flag > profile config > runtime defaults (RUNTIME_DEFAULTS in config.py)
```

---

## context_mode values

| Value | Behavior |
|---|---|
| `eager` | Context file content injected into each `SKILL.md` after frontmatter |
| `lazy` | Context file copied flat into the output dir (not inside each skill dir) |
| `none` | Context file ignored entirely |

---

## Output contract

```
~/.copilot/skills/
  <skill-name>/
    SKILL.md            consolidated skill file
    *.md                loose files (Codex only, non-eager .md files)
  AGENTS.md             (lazy mode, Codex) or CLAUDE.md (lazy mode, Claude)
  skills.json           registry: version, synced_at, skill entries
  .checksums            one `name:sha256` per line, atomic rewrite via tmp file
```

---

## Development commands

```bash
# Install for development
pip install -e ".[dev]"

# Set up git hooks (run once after cloning)
pre-commit install --hook-type pre-commit --hook-type commit-msg --hook-type pre-push

# Lint
ruff check src tests

# Tests
pytest tests/ -q

# Run CLI locally
copilot-skill-sync --help
python -m copilot_skill_sync --help
```

**Do not run tests or lint without the `.venv` prefix when the venv is active.** Use the venv-local binaries when available:
```bash
.venv/bin/ruff check src tests
.venv/bin/pytest tests/ -q
```

## Release workflow

Releases are automated via `python-semantic-release` on push to `master`.

**Repository secret required:** Create a PAT with `contents: write` + `workflows: write` scopes and store it as `GH_TOKEN` in the repository settings. `GITHUB_TOKEN` cannot be used — pushes made by it do not trigger other workflows.

```bash
# Commit using conventional format (enforced by pre-commit hook)
git commit -m "feat(cli): add new flag"
git commit -m "fix(sync): handle empty skills dir"
git commit -m "chore: update deps"

# Push to master → version.yml detects releasable commits → creates v* tag → release.yml builds binaries
git push origin master
```

Commit format: `type(scope): description`
- `feat` → minor bump
- `fix`, `perf`, `refactor`, `chore`, `build`, `test`, `style` → patch bump
- `ci`, `docs` → no release

The PSR version bump commit includes `[skip ci]` — GitHub Actions skips redundant workflows on that push automatically.

---

## Coding conventions

- `from __future__ import annotations` at the top of every source file
- Type hints everywhere; use `X | Y` union syntax (not `Optional[X]`)
- `dataclasses.replace()` for mutating dataclass instances (never reconstruct manually)
- Keep module imports at the top; no inline imports except for stdlib modules in `__main__.py`
- Error messages: one line, lowercase, actionable, no stack traces (unless `COPILOT_SKILL_SYNC_DEBUG=1`)
- Exit codes: 0 = success, 1 = user error, 2 = internal error

## What to avoid

- Do not add I/O to `models.py`
- Do not call `_utc_now()` per-skill inside loops — capture once per group
- Do not reconstruct `AppConfig` manually — use `dataclasses.replace()`
- Do not introduce new dependencies without discussion — the dep list is intentionally minimal
- Do not add new abstractions for single-use cases
- Do not clean up unrelated code while implementing a scoped change

---

## Test conventions

- Shared fixture helpers are plain functions (not pytest fixtures) in `tests/conftest.py`: `make_codex_skill`, `make_claude_skill`, `make_config_toml`
- These are importable because `pythonpath = ["tests"]` is set in `pyproject.toml`
- Use `tmp_path` (pytest built-in fixture) for all file system tests
- Test names must start with `test_` (regressions have been caught by missing this)

---

## CI / Build

- **CI** (`.github/workflows/ci.yml`): triggers on PR to `master` — lint + test + PyInstaller smoke build
- **Build** (`.github/workflows/build.yml`): triggers on push to `master` — full 4-platform matrix, artifacts uploaded
- **Release** (`.github/workflows/release.yml`): triggers on `v*` tags — full matrix + GitHub Release with binary assets
- Platforms: `macos-14` (arm64), `macos-13` (x86_64), `ubuntu-22.04` (linux), `windows-latest` (win64)
- PyInstaller entrypoint: `src/copilot_skill_sync/__main__.py`
