"""Typed adapters for external providers. Agents use these, never a provider directly."""

from travelmind.tools.search import (
    ClaudeWebSearch,
    Finding,
    SearchError,
    SearchProvider,
    SearchResult,
)

__all__ = ["ClaudeWebSearch", "Finding", "SearchError", "SearchProvider", "SearchResult"]
