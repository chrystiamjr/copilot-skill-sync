from __future__ import annotations

import hashlib
from pathlib import Path

from .base import ConsolidationError, RuntimeAdapter, perform_consolidation


class ClaudeAdapter(RuntimeAdapter):
    def discover_skills(self, source_dir: Path) -> list[str]:
        return sorted(
            f.stem
            for f in source_dir.glob("*.md")
            if not f.name.endswith(".bak") and not f.name.startswith(".")
        )

    def compute_checksum(
        self,
        skill_name: str,
        source_dir: Path,
        context_file: Path,
        context_mode: str,
    ) -> str:
        h = hashlib.sha256()
        src = source_dir / f"{skill_name}.md"
        if src.exists():
            h.update(src.read_bytes())
        return self._finalize_checksum(h, context_file, context_mode)

    def consolidate(
        self,
        skill_name: str,
        source_dir: Path,
        out_dir: Path,
        context_file: Path,
        context_mode: str,
    ) -> None:
        src = source_dir / f"{skill_name}.md"
        if not src.exists():
            raise ConsolidationError(f"command file '{src}' not found")

        content = src.read_text(encoding="utf-8")

        perform_consolidation(content, context_file, context_mode, out_dir, skill_name)
