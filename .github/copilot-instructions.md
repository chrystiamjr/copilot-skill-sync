# GitHub Copilot Instructions

See [AGENTS.md](../AGENTS.md) for the full repository guide — architecture, module map, invariants, test/lint commands, and coding conventions.

## Style preferences

- Python 3.13, type hints everywhere, `X | Y` union syntax
- `from __future__ import annotations` at the top of every file
- Minimal diffs — only change what the task requires
- No new abstractions for single-use cases
- No new dependencies without explicit discussion

## When making changes

1. Read `AGENTS.md` first — it documents key invariants that must be preserved
2. Run `ruff check src tests` and `pytest tests/ -q` before and after changes
3. Match the existing error message style (one line, lowercase, actionable)
4. Update tests when changing behavior — do not leave orphan test coverage gaps

------

## Code Review

Review as a senior engineer for a Python CLI tool. Correctness, safety, contract stability, tests, and
invariant preservation matter more than style.

### Review stance

- Comment only on concrete bugs, regressions, unsafe behavior, missing tests for risky code, or
  architecture boundary violations documented in `AGENTS.md`.
- Do not comment on generated files, harmless formatting, import order, lock files, or changelog bumps.
- Keep comments inline, specific, actionable, and short.
- Prefer high-signal review over broad commentary. One concrete blocking bug beats many style notes.

### Severity prefixes

- `[critical]` security issue, data loss, broken invariant, or user-visible regression. Blocks merge.
- `[important]` correctness bug, missing coverage for risky code, contract drift, or architecture
  boundary violation. Blocks merge.
- `[suggestion]` non-blocking maintainability, simplification, performance, or readability improvement.
- `[question]` intent is ambiguous and must be clarified before judging.

### Repository contract

- Public CLI: `copilot-skill-sync`
- Commands: `init`, `sync`, `sync --profile <name>`, `config show`
- Exit codes: `0` success, `1` user error, `2` internal error
- Output files: `SKILL.md` (per skill), `skills.json` (full registry), `.checksums` (incremental sync)
- `context_mode` values: `eager` | `lazy` | `none`
- Error messages: one line, lowercase, actionable, no stack trace unless `COPILOT_SKILL_SYNC_DEBUG=1`

### Architecture boundaries

- `models.py` — pure frozen dataclasses, no I/O, no logic
- `ChecksumStore` lives in `sync.py`, not `models.py`
- `cli.py` delegates to `run_sync()` — no business logic
- Runtime adapters own consolidation; `sync.py` owns orchestration
- `_utc_now()` captured once per `_sync_group` call

### PR context checklist

- For CLI/sync changes: verify exit codes, output contract, checksum behavior, dry-run, force flags
- For config changes: verify precedence chain is preserved (`CLI flag > profile > global > default`)
- For runtime adapter changes: verify checksum_inputs matches consolidate inputs exactly
- For workflow changes: verify fail-closed behavior, matrix runner labels, PyInstaller entrypoint
- For docs: verify AGENTS.md stays consistent with implementation

### Comment format

```
[severity] Concrete problem.

Why: risk or regression.

Suggestion: specific fix.
```

------

# RTK — Token-Optimized CLI

**rtk** is a CLI proxy that filters and compresses command outputs, saving 60-90% tokens.

## Rule

Always prefix shell commands with `rtk`:

```bash
# Instead of:              Use:
git status                 rtk git status
git log -10                rtk git log -10
cargo test                 rtk cargo test
docker ps                  rtk docker ps
kubectl get pods           rtk kubectl pods
```

## Meta commands (use directly)

```bash
rtk gain              # Token savings dashboard
rtk gain --history    # Per-command savings history
rtk discover          # Find missed rtk opportunities
rtk proxy <cmd>       # Run raw (no filtering) but track usage
```

@./references/rtk-instructions.md