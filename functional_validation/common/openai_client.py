"""Factory for OpenAI SDK clients pointed at the LiteLLM gateway."""

from __future__ import annotations

from openai import OpenAI

from .config import CONFIG


def make_openai_client(api_key: str, *, timeout: float = 60.0, max_retries: int = 2) -> OpenAI:
    return OpenAI(
        api_key=api_key,
        base_url=f"{CONFIG.litellm_base_url}/v1",
        timeout=timeout,
        max_retries=max_retries,
    )
