"""Example 03 — Multi-turn chat with Langfuse tracing.

Demonstrates the canonical Langfuse pattern for chat applications:
    - One trace per user turn (so per-turn latency/cost are visible).
    - All turns share session_id + user_id (so the Langfuse Sessions view
      groups them as one conversation).
    - Each turn is a span with a nested generation observation.

Maps to: FR-7 (application observability — chat pattern).

Run:
    uv run python examples/03_chat_with_langfuse_tracing.py

You'll see in the output: a Langfuse session URL. Open it to see the 3 traces
grouped under one conversation, with full prompts, completions, and token usage.
"""

import uuid

from langfuse import Langfuse, propagate_attributes
from openai import OpenAI

from _config import (
    LITELLM_URL, LITELLM_KEY, MODEL_OPENAI,
    LANGFUSE_URL, LANGFUSE_PK, LANGFUSE_SK,
)


CONVERSATION = [
    "What is 2 + 2? Reply with just the digit.",
    "Now what is the capital of France? One word.",
    "Sort 3, 1, 2 in ascending order. Digits and commas only.",
]


def main() -> None:
    session_id = f"example-chat-{uuid.uuid4().hex[:8]}"
    user_id = "demo-user"

    gateway = OpenAI(api_key=LITELLM_KEY, base_url=f"{LITELLM_URL}/v1")
    langfuse = Langfuse(public_key=LANGFUSE_PK, secret_key=LANGFUSE_SK, host=LANGFUSE_URL)

    history = [{"role": "system", "content": "You are a concise assistant."}]

    for i, user_msg in enumerate(CONVERSATION, start=1):
        history.append({"role": "user", "content": user_msg})

        with langfuse.start_as_current_observation(
            as_type="span", name=f"chat-turn-{i}",
            input={"user_message": user_msg},
        ) as turn:
            with propagate_attributes(session_id=session_id, user_id=user_id):
                with langfuse.start_as_current_observation(
                    as_type="generation", name="generation",
                    model=MODEL_OPENAI, input=history,
                ) as gen:
                    resp = gateway.chat.completions.create(
                        model=MODEL_OPENAI, messages=history, max_tokens=20,
                    )
                    answer = resp.choices[0].message.content or ""
                    gen.update(
                        output=answer,
                        usage_details={
                            "input": resp.usage.prompt_tokens,
                            "output": resp.usage.completion_tokens,
                            "total": resp.usage.total_tokens,
                        },
                    )
                history.append({"role": "assistant", "content": answer})
                turn.update(output={"answer": answer})

        print(f"Turn {i}: user={user_msg!r}")
        print(f"        bot={answer!r}")

    langfuse.flush()
    print(f"\nSession: {LANGFUSE_URL}/sessions?sessionId={session_id}")


if __name__ == "__main__":
    main()
