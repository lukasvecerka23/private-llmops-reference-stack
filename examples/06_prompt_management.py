"""Example 06 — Versioned prompts with labels.

Demonstrates the canonical Langfuse prompt-management workflow:
    - Create v1 of a prompt and label it `staging`.
    - Iterate, create v2, label it `production`.
    - Application code fetches by label so promotions don't require code
      changes — just relabel in the Langfuse UI or API.

Maps to: FR-8.

Run:
    uv run python examples/06_prompt_management.py
"""

import uuid

from langfuse import Langfuse
from openai import OpenAI

from _config import (
    LITELLM_URL, LITELLM_KEY, MODEL_OPENAI,
    LANGFUSE_URL, LANGFUSE_PK, LANGFUSE_SK,
)


def main() -> None:
    langfuse = Langfuse(public_key=LANGFUSE_PK, secret_key=LANGFUSE_SK, host=LANGFUSE_URL)

    name = f"example-prompt-{uuid.uuid4().hex[:8]}"

    # Author v1 and label as staging.
    langfuse.create_prompt(
        name=name,
        prompt="Answer the question concisely. Question: {{question}}",
        type="text",
        labels=["staging"],
    )
    print(f"Created {name}@v1 (label: staging)")

    # Improve, create v2 and label as production.
    langfuse.create_prompt(
        name=name,
        prompt="You are a helpful assistant. Answer in one short sentence.\nQuestion: {{question}}",
        type="text",
        labels=["production"],
    )
    print(f"Created {name}@v2 (label: production)")

    # Application code: always fetch by label, never hardcode versions.
    prod = langfuse.get_prompt(name, label="production")
    print(f"\nProduction template ({prod.version=}):")
    print(f"  {prod.prompt}")

    # Use it: the prompt's compile() interpolates variables.
    rendered = prod.prompt.replace("{{question}}", "What is the speed of light?")
    gateway = OpenAI(api_key=LITELLM_KEY, base_url=f"{LITELLM_URL}/v1")
    resp = gateway.chat.completions.create(
        model=MODEL_OPENAI,
        messages=[{"role": "user", "content": rendered}],
        max_tokens=40,
    )
    print(f"\nAnswer: {resp.choices[0].message.content}")


if __name__ == "__main__":
    main()
