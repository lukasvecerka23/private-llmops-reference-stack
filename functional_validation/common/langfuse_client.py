"""Thin wrappers around the Langfuse SDK, configured from Config."""

from __future__ import annotations

from langfuse import Langfuse

from .config import CONFIG


def make_langfuse() -> Langfuse:
    """Return a Langfuse SDK instance configured for the validation project."""
    return Langfuse(
        public_key=CONFIG.langfuse_public_key,
        secret_key=CONFIG.langfuse_secret_key,
        host=CONFIG.langfuse_host,
    )
