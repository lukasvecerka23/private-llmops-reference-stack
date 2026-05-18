"""Example 01 — Basic chat completion through the LiteLLM gateway.

Demonstrates: the OpenAI Python SDK pointed at LiteLLM at http://localhost:4000.
Whatever model you ask for is dispatched by LiteLLM to the correct upstream
provider. No code change needed to swap providers — just change the model name.

Maps to: FR-1 (unified model API surface).

Run:
    uv run python examples/01_basic_gateway_call.py

You'll see in the output: model name, completion text, token usage. The same
call appears in the LiteLLM UI under Logs.
"""

from openai import OpenAI

from _config import LITELLM_URL, LITELLM_KEY, MODEL_OPENAI


def main() -> None:
    client = OpenAI(api_key=LITELLM_KEY, base_url=f"{LITELLM_URL}/v1")

    resp = client.chat.completions.create(
        model=MODEL_OPENAI,  # e.g. "cloud-openai" — a LiteLLM alias
        messages=[
            {"role": "system", "content": "You are a concise assistant."},
            {"role": "user", "content": "What's the capital of Japan? Reply in one word."},
        ],
        max_tokens=20,
    )

    print(f"Model:      {resp.model}")
    print(f"Completion: {resp.choices[0].message.content}")
    print(f"Tokens:     in={resp.usage.prompt_tokens} out={resp.usage.completion_tokens}")


if __name__ == "__main__":
    main()
