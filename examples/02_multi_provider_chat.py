"""Example 02 — One client, two providers (OpenAI + Anthropic).

Demonstrates the gateway's main value: an application uses ONE OpenAI SDK client
instance to call models from different providers. Switching is just a model
name change. The provider-specific authentication, request shape, and response
shape are all handled by LiteLLM behind the scenes.

This script also shows how to provision a virtual key with restricted model
access — a pattern apps use to give different teams different model budgets.

Maps to: FR-1 (unified API + multi-provider).

Run:
    uv run python examples/02_multi_provider_chat.py
"""

import httpx
from openai import OpenAI

from _config import LITELLM_URL, LITELLM_KEY, MODEL_OPENAI, MODEL_ANTHROPIC


def create_virtual_key(models: list[str], alias: str) -> str:
    """Use LiteLLM's admin API to mint a key with the given model allow-list."""
    r = httpx.post(
        f"{LITELLM_URL}/key/generate",
        headers={"Authorization": f"Bearer {LITELLM_KEY}"},
        json={"models": models, "key_alias": alias},
        timeout=10,
    )
    r.raise_for_status()
    return r.json()["key"]


def main() -> None:
    # Provision a key scoped to both providers.
    user_key = create_virtual_key(
        models=[MODEL_OPENAI, MODEL_ANTHROPIC],
        alias="example-multi-provider",
    )
    print(f"Provisioned key with access to {MODEL_OPENAI!r} + {MODEL_ANTHROPIC!r}")

    # One client, both providers.
    client = OpenAI(api_key=user_key, base_url=f"{LITELLM_URL}/v1")

    for model in (MODEL_OPENAI, MODEL_ANTHROPIC):
        resp = client.chat.completions.create(
            model=model,
            messages=[{"role": "user", "content": "Reply with one word: hello."}],
            max_tokens=10,
        )
        print(f"\n[{model}]")
        print(f"  reply:  {resp.choices[0].message.content}")
        print(f"  tokens: {resp.usage.total_tokens}")


if __name__ == "__main__":
    main()
