from __future__ import annotations

from .base import ConsolidationError, RuntimeAdapter
from .claude import ClaudeAdapter
from .codex import CodexAdapter

__all__ = ["ConsolidationError", "RuntimeAdapter", "CodexAdapter", "ClaudeAdapter", "get_adapter"]


def get_adapter(runtime: str) -> RuntimeAdapter:
    if runtime == "codex":
        return CodexAdapter()
    if runtime == "claude":
        return ClaudeAdapter()
    raise ValueError(f"unknown runtime: '{runtime}'")
