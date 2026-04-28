---
description: 'GitHub Actions workflow conventions for copilot-skill-sync'
applyTo: '.github/workflows/*.yml'
---

# Workflow conventions

## Trigger rules

| Workflow | Trigger |
|----------|---------|
| `ci.yml` | PR to `master` — lint + test + PyInstaller smoke build |
| `build.yml` | Push to `master` — 4-platform binary matrix, artifact upload |
| `version.yml` | Push to `master` — `python-semantic-release version --push` (creates tag if releasable commits) |
| `release.yml` | Push to `v*` tags — 4-platform build + GitHub Release creation with CHANGELOG notes |

## Platform matrix

Always use explicit runner labels — never `macos-latest` (it's a moving target):

```yaml
matrix:
  include:
    - os: macos-14       # Apple Silicon (arm64)
      platform: macos-arm64
    - os: macos-13       # Intel (x86_64)
      platform: macos-x86_64
    - os: ubuntu-22.04
      platform: linux-x86_64
    - os: windows-latest
      platform: windows-x64
```

## Python setup

Always include `cache: "pip"`:

```yaml
- uses: actions/setup-python@v5
  with:
    python-version: "3.13"
    cache: "pip"
```

## PyInstaller

- Entrypoint is always `src/copilot_skill_sync/__main__.py` — not `cli.py`
- `cli.py` only defines `app = typer.Typer(...)` with no `if __name__ == "__main__"` guard
- Always run a smoke test after build:

```yaml
- name: Smoke test
  run: ./dist/${{ matrix.binary }} --help
  shell: bash
```

## Artifact naming

Binaries get a platform suffix before upload:

```
copilot-skill-sync-macos-arm64
copilot-skill-sync-macos-x86_64
copilot-skill-sync-linux-x86_64
copilot-skill-sync-windows-x64.exe
```

## Release notes

Extract from `CHANGELOG.md` — do not use `--generate-notes`:

```yaml
- name: Extract release notes
  run: |
    awk '/^## /{found++} found==1{print} found==2{exit}' CHANGELOG.md \
      | tail -n +2 > notes.md
```

## Permissions

- Workflows that push commits or create releases need `contents: write`
- Follow least-privilege: only grant what the job actually needs
