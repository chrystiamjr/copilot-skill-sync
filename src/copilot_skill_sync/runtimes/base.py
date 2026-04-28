from __future__ import annotations

from abc import ABC, abstractmethod
from pathlib import Path
from typing import Protocol


class ConsolidationError(Exception):
    pass


class _Hasher(Protocol):
    def update(self, data: bytes) -> None: ...
    def hexdigest(self) -> str: ...


def insert_after_frontmatter(content: str, inject: str) -> str:
    """Insert `inject` content immediately after YAML frontmatter closing `---`.

    Only treats opening `---` at the start of the file as a frontmatter fence.
    Falls back to appending if no complete frontmatter is found (matches shell behavior).
    """
    lines = content.splitlines(keepends=True)
    if not lines or lines[0].rstrip("\n\r") != "---":
        return content + "\n" + inject.rstrip("\n") + "\n"

    for i in range(1, len(lines)):
        if lines[i].rstrip("\n\r") == "---":
            before = "".join(lines[: i + 1])
            after = "".join(lines[i + 1 :])
            return before + "\n" + inject.rstrip("\n") + "\n\n" + after

    return content + "\n" + inject.rstrip("\n") + "\n"


def perform_consolidation(
    content: str, context_file: Path, context_mode: str, out_dir: Path, skill_name: str
) -> None:
    if context_mode == "eager" and context_file.exists():
        content = insert_after_frontmatter(content, context_file.read_text(encoding="utf-8"))

    out_skill_dir = out_dir / skill_name
    out_skill_dir.mkdir(parents=True, exist_ok=True)
    (out_skill_dir / "SKILL.md").write_text(content, encoding="utf-8")


class RuntimeAdapter(ABC):
    def _finalize_checksum(self, h: _Hasher, context_file: Path, context_mode: str) -> str:
        """Finalize a hashlib digest with optional context file, return hex digest."""
        if context_mode == "eager" and context_file.exists():
            h.update(context_file.read_bytes())
        return h.hexdigest()

    @abstractmethod
    def consolidate(
        self,
        skill_name: str,
        source_dir: Path,
        out_dir: Path,
        context_file: Path,
        context_mode: str,
    ) -> None:
        """Build output skill file at `out_dir / skill_name / SKILL.md`."""

    @abstractmethod
    def compute_checksum(
        self,
        skill_name: str,
        source_dir: Path,
        context_file: Path,
        context_mode: str,
    ) -> str:
        """Return SHA256 hex digest over all inputs that affect the output skill."""

    @abstractmethod
    def discover_skills(self, source_dir: Path) -> list[str]:
        """Return sorted skill names found in source_dir, excluding infrastructure."""

