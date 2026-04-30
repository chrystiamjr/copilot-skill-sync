# AGENTS.md - copilot-skill-sync

Central source of truth for AI agents working on this repository. Read this first.

## Project

`copilot-skill-sync` is a Python 3.13 CLI that consolidates AI runtime skills and commands from Codex (`~/.codex/skills/`) and Claude (`~/.claude/commands/`) into one GitHub Copilot-ready output directory (`~/.copilot/skills/`).

Each input skill becomes a `SKILL.md` output file. Context files (`AGENTS.md`, `CLAUDE.md`) are either injected inline (`eager`), copied flat (`lazy`), or ignored (`none`).

## Architecture

```text
src/copilot_skill_sync/
  __init__.py          version string only (__version__)
  __main__.py          PyInstaller + python -m entrypoint; calls app()
  cli.py               Typer app: init, sync, config show
  config.py            TOML load/write, runtime detection, precedence merge, validation
  models.py            Pure frozen dataclasses: Profile, AppConfig, ResolvedProfile, CLIOverrides, SyncResult
  sync.py              Orchestration: SyncError, ChecksumStore, run_sync and helpers
  runtimes/
    __init__.py        get_adapter(runtime) factory
    base.py            RuntimeAdapter ABC + insert_after_frontmatter + perform_consolidation
    codex.py           Codex consolidation, checksum inputs, skill discovery
    claude.py          Claude flat .md -> SKILL.md copy
```

Module boundaries:

| Module | Owns | Must not |
| --- | --- | --- |
| `__init__.py` | `__version__` string only | Business logic |
| `cli.py` | Typer app, flags, user-facing output | Sync business logic, filesystem orchestration |
| `config.py` | TOML load/write, precedence merge, path expansion, validation | Runtime orchestration |
| `models.py` | Frozen dataclasses only | I/O, validation logic, imports from project modules |
| `sync.py` | `run_sync`, `ChecksumStore`, `_sync_group`, registry/checksum orchestration | Adapter-specific consolidation |
| `runtimes/base.py` | RuntimeAdapter ABC and shared consolidation helpers | Concrete runtime behavior |
| `runtimes/codex.py` | Codex skill discovery/consolidation/checksum inputs | Config loading, output policy decisions |
| `runtimes/claude.py` | Claude command discovery/consolidation/checksum inputs | Config loading, output policy decisions |

## Invariants

- `ChecksumStore` lives in `sync.py`, not `models.py`.
- `models.py` is pure domain dataclasses: no I/O, validation logic, or imports from `sync`, `config`, or `runtimes`.
- `ResolvedProfile` has no `None` fields; defaults are resolved before construction.
- `_build_skill_map` runs `discover_skills` exactly once per profile.
- `_utc_now()` is captured once per `_sync_group` invocation and passed through; all skills in a group share one `synced_at`.
- `_write_registry` receives `synced_at: str`; it must not call `_utc_now()` internally.
- `out_skill_dir.mkdir(parents=True, exist_ok=True)` is explicit in `codex.py` before loose-file copy.
- `perform_consolidation` and `insert_after_frontmatter` are module-level functions in `base.py`, not methods.
- Config validation happens in `config.py` at load time; `sync.py` trusts resolved profiles.
- `cli.py` delegates to `run_sync()` and handles `SyncError`; it must not implement sync logic.
- Runtime adapters own consolidation details; `sync.py` owns orchestration.

## Config And Output Contracts

Precedence:

```text
CLI flag > profile.context_mode > config.context_mode (global) > hardcoded default (lazy)
```

For other fields:

```text
CLI flag > profile config > runtime defaults (RUNTIME_DEFAULTS in config.py)
```

`context_mode` values:

| Value | Behavior |
| --- | --- |
| `eager` | Inject context file content into each `SKILL.md` after frontmatter |
| `lazy` | Copy context file flat into output dir |
| `none` | Ignore context file |

Output contract:

```text
~/.copilot/skills/
  <skill-name>/
    SKILL.md
    *.md                loose files (Codex only, non-eager .md files)
  AGENTS.md             lazy mode, Codex
  CLAUDE.md             lazy mode, Claude
  skills.json           registry: version, synced_at, skill entries
  .checksums            one name:sha256 per line, atomic rewrite via tmp file
```

Public CLI contract:

- Binary: `copilot-skill-sync`
- Commands: `init`, `sync`, `sync --profile <name>`, `config show`
- Exit codes: `0` success, `1` user error, `2` internal error
- Error messages: one line, lowercase, actionable; no stack trace unless `COPILOT_SKILL_SYNC_DEBUG=1`

## Development

Use venv-local binaries when `.venv` exists.

```bash
pip install -e ".[dev]"
pre-commit install --hook-type pre-commit --hook-type commit-msg --hook-type pre-push
.venv/bin/ruff check src tests
.venv/bin/pytest tests/ -q
copilot-skill-sync --help
python -m copilot_skill_sync --help
```

Do not run tests or lint without `.venv` prefix when the venv is active.

RTK is required for shell commands in agent sessions:

```bash
rtk git status
rtk .venv/bin/ruff check src tests
rtk .venv/bin/pytest tests/ -q
rtk proxy <cmd>   # raw output when needed
```

## Python Conventions

- `from __future__ import annotations` at the top of every source file.
- Type hints on all public functions and methods.
- Use `X | Y` and `X | None`; never `Optional[X]` or `Union[X, Y]`.
- Domain types in `models.py` are `@dataclass(frozen=True)`.
- Use `dataclasses.replace(obj, field=value)` for dataclass mutations; never reconstruct manually.
- Imports: standard library, third-party, local, separated by blank lines.
- Relative imports within package are preferred.
- No wildcard imports.
- No mutable default arguments.
- No new dependencies without explicit discussion.
- No new abstraction for a single-use case.
- No inline imports except stdlib-only cases in `__main__.py`.

## Test Conventions

- Shared helpers are plain functions in `tests/conftest.py`: `make_codex_skill`, `make_claude_skill`, `make_config_toml`.
- Import helpers from `conftest`; do not redefine them inline.
- `conftest` is importable because `pythonpath = ["tests"]` is set in `pyproject.toml`.
- Use `tmp_path` for filesystem tests; never hardcode paths or use `tmpdir`.
- Test names and files start with `test_`.
- Test names describe behavior, not numbers.
- Use `typer.testing.CliRunner()` default behavior; stderr is mixed into stdout.
- Parse `result.output` as TOML only when output is guaranteed clean.
- Do not mock the filesystem when `tmp_path` can cover it.
- Do not import from `src/` by path; use the installed package.
- Do not use `time.sleep`; structure tests deterministically.
- Every filesystem path needs a `tmp_path` test.
- Every CLI command needs success and user-error coverage.
- Every skip/force/dry-run flag needs its own scenario.

## Workflows And Release

Workflows:

| Workflow | Trigger | Purpose |
| --- | --- | --- |
| `ci.yml` | push and PR to `master` | lint, tests, PyInstaller smoke build |
| `build.yml` | push to `master` | 4-platform binary matrix, artifact upload |
| `version.yml` | push to `master` | `python-semantic-release version --push` |
| `release.yml` | `v*` tags | matrix build + GitHub Release assets |

Platform matrix uses explicit runner labels:

| Platform | Runner |
| --- | --- |
| macOS arm64 | `macos-14` |
| macOS x86_64 | `macos-15-intel` |
| Linux x86_64 | `ubuntu-22.04` |
| Windows x64 | `windows-latest` |

Workflow rules:

- Always use `actions/setup-python@v5` with `python-version: "3.13"` and `cache: "pip"`.
- PyInstaller entrypoint is `src/copilot_skill_sync/__main__.py`, not `cli.py`.
- Run a smoke test after every PyInstaller build.
- Artifact names use platform suffixes: `copilot-skill-sync-macos-arm64`, `copilot-skill-sync-macos-x86_64`, `copilot-skill-sync-linux-x86_64`, `copilot-skill-sync-windows-x64.exe`.
- Release notes come from `CHANGELOG.md`; do not use `--generate-notes`.
- Workflows that push commits or create releases need `contents: write`.
- `version.yml` uses environment `Envolvo Systems` so `secrets.GH_TOKEN` can come from the environment secret.
- `GH_TOKEN` must be a PAT with `contents: write` and `workflows: write`; `GITHUB_TOKEN` cannot be used for version push because its pushes do not trigger follow-up workflows.

Commit/release conventions:

```bash
git commit -m "feat(cli): add new flag"
git commit -m "fix(sync): handle empty skills dir"
git commit -m "chore: update deps"
```

- `feat` -> minor bump.
- `fix`, `perf`, `refactor`, `chore`, `build`, `test`, `style` -> patch bump.
- `ci`, `docs` -> no release.
- PSR version bump commit includes `[skip ci]`.

## Review Stance

Review as a senior engineer for a Python CLI. Correctness, safety, contract stability, tests, and invariant preservation outrank style.

Comment only on concrete bugs, regressions, unsafe behavior, missing tests for risky code, or architecture boundary violations from this file.

Severity prefixes:

- `[critical]` security issue, data loss, broken invariant, or user-visible regression. Blocks merge.
- `[important]` correctness bug, missing coverage for risky code, contract drift, or architecture boundary violation. Blocks merge.
- `[suggestion]` non-blocking maintainability, simplification, performance, or readability improvement.
- `[question]` intent is ambiguous and must be clarified before judging.

Comment format:

```text
[severity] Concrete problem.

Why: risk or regression.

Suggestion: specific fix.
```

PR checklist:

- CLI/sync changes: verify exit codes, output contract, checksum behavior, dry-run, force flags.
- Config changes: verify precedence chain.
- Runtime adapter changes: verify `checksum_inputs` matches consolidation inputs exactly.
- Workflow changes: verify fail-closed behavior, matrix runner labels, PyInstaller entrypoint.
- Docs changes: verify this file stays consistent with implementation.

Avoid review noise about generated files, harmless formatting, import order, lock files, or changelog bumps.

## Avoid

- I/O or validation logic in `models.py`.
- Orchestration logic in `cli.py`.
- Adapter-specific consolidation in `sync.py`.
- Runtime config loading in adapters.
- `_utc_now()` per skill.
- Manual `AppConfig` reconstruction instead of `dataclasses.replace()`.
- New dependencies without discussion.
- New layers or abstractions without clear multi-use justification.
- Cleanup or reformat unrelated to the scoped task.
