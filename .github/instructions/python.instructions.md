---
description: 'Python coding conventions for copilot-skill-sync'
applyTo: '**/*.py'
---

# Python conventions

## Required at the top of every file

```python
from __future__ import annotations
```

This enables PEP 604 `X | Y` union syntax and deferred evaluation of type annotations on Python 3.13.

## Type hints

- Use `X | Y` not `Optional[X]` or `Union[X, Y]`
- Use `X | None` not `Optional[X]`
- Type hints are required on all public functions and methods
- Prefer explicit return types — never leave them implicit

## Dataclasses

- All domain types are `@dataclass(frozen=True)` in `models.py`
- Use `dataclasses.replace(obj, field=new_value)` for mutations — never reconstruct manually
- No business logic in `models.py` — pure data containers only

## Error handling and exit codes

| Code | Meaning |
|------|---------|
| 0 | Success |
| 1 | User error (invalid flag, missing dir, invalid config) |
| 2 | Unexpected internal error |

- Error messages: one line, lowercase, no trailing period, actionable
- Use `typer.echo(f"error: {msg}", err=True)` then `raise typer.Exit(code=1)` for user errors
- Stack traces only when `COPILOT_SKILL_SYNC_DEBUG=1`

## Imports

- Standard library first, then third-party, then local — separated by blank lines
- Relative imports within the package (`from . import config`)
- No wildcard imports

## What to avoid

- `Optional[X]` — use `X | None`
- `Union[X, Y]` — use `X | Y`
- Mutable default arguments
- Logic in `models.py` (pure data only)
- New abstractions for single-use cases
- New dependencies without explicit discussion
