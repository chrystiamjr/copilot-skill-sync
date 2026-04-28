---
description: 'Test writing conventions for copilot-skill-sync'
applyTo: 'tests/**'
---

# Test conventions

## Helpers in conftest.py

Always import helpers from `conftest` — do not redefine them inline:

```python
from conftest import make_codex_skill, make_claude_skill, make_config_toml
```

| Helper | Purpose |
|--------|---------|
| `make_codex_skill(tmp_path, name, ...)` | Creates a Codex skill directory with `SKILL.md` |
| `make_claude_skill(tmp_path, name, content)` | Creates a Claude flat `.md` file |
| `make_config_toml(tmp_path, ...)` | Writes a `config.toml` and returns its path |

`conftest` is importable because `pythonpath = ["tests"]` is set in `pyproject.toml`.

## Fixtures

- Use `tmp_path` (pytest built-in) for all filesystem operations — never hardcode paths
- Do not use `tmpdir` (legacy) or `os.getcwd()` in tests

## Naming

- Test functions **must** start with `test_`
- Names describe behavior: `test_sync_skips_unchanged_skill`, not `test_sync_1`
- Test files mirror source: `test_sync.py` ↔ `sync.py`

## Structure

- One `assert` per logical claim is preferred
- Use `result.exit_code == 0` + `assert ... in result.output` for CLI tests
- Use `typer.testing.CliRunner()` (default) — it mixes stderr into stdout
  - Parse `result.output` as TOML only when output is guaranteed clean (TOML comments are safe)

## Anti-patterns

- Do not mock filesystem — use `tmp_path` instead
- Do not import from `src/` directly using absolute paths — use the installed package
- Do not share mutable state between tests
- Do not use `time.sleep` — structure tests to avoid timing dependencies
- Do not leave `print()` statements in tests

## Coverage expectations

- Every code path that touches the filesystem needs a `tmp_path`-based test
- Every CLI command needs at least: success case, user error case
- Every skip/force/dry-run flag needs its own scenario
