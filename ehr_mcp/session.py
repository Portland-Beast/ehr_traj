"""Shared history conditions and tool errors for the local EHR MCP."""

CONDITIONS = ("full_history", "current_only", "matched_irrelevant")


class Denied(Exception):
    """Stable tool error code with no record or reference material."""
