from __future__ import annotations

from pathlib import Path

# ---------------------------------------------------------------------------
# Shared helpers (used by test_sync.py, test_cli.py, test_integration.py)
# ---------------------------------------------------------------------------


def make_codex_skill(src: Path, name: str, content: str = "# Skill") -> None:
    """Create a minimal Codex skill directory with SKILL.md."""
    skill_dir = src / name
    skill_dir.mkdir(parents=True, exist_ok=True)
    (skill_dir / "SKILL.md").write_text(content, encoding="utf-8")


def make_claude_skill(src: Path, name: str, content: str = "# Claude cmd") -> None:
    """Create a minimal Claude command file."""
    src.mkdir(parents=True, exist_ok=True)
    (src / f"{name}.md").write_text(content, encoding="utf-8")


def make_config_toml(
    profiles: list[dict],
    output_dir: str | None = None,
    context_mode: str = "lazy",
) -> str:
    """Build a minimal config.toml string for tests."""
    out = output_dir or "~/.copilot/skills"
    lines = [f'output_dir = "{out}"\n', f'context_mode = "{context_mode}"\n']
    for p in profiles:
        lines.append("\n[[profiles]]")
        for k, v in p.items():
            if isinstance(v, bool):
                lines.append(f"{k} = {str(v).lower()}")
            else:
                lines.append(f'{k} = "{v}"')
    return "\n".join(lines) + "\n"
