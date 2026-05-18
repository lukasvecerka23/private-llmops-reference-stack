"""Example 05 — Bidirectional cross-linking between LiteLLM logs and Langfuse traces.

Demonstrates how to record both directions of a navigable link between a
gateway log entry and the Langfuse generation that produced it:

    Forward (LiteLLM → Langfuse):
      - In the request body's `metadata`, pass `langfuse_trace_url` so it
        lands in the spend log under proxy_server_request.metadata.requester_metadata.
      - In `tags`, pass the trace_id and the bare URL — LiteLLM stores them
        in `request_tags`, which the LiteLLM UI renders as visible chips.

    Backward (Langfuse → LiteLLM):
      - Read the response header `x-litellm-call-id` and (more usefully)
        the chat completion `resp.id` — the LATTER equals the spend log's
        `request_id` field, which is the value the LiteLLM logs UI searches by.
      - Attach as Langfuse generation metadata.

    Cost correlation:
      - `x-litellm-response-cost` header carries the per-call cost. Attach it
        via `cost_details={"total": cost}` so Langfuse shows it on the trace
        without needing the LiteLLM→Langfuse callback (which would otherwise
        forward EVERY call to Langfuse).

Maps to: FR-7 (the cross-linking layer).

Run:
    uv run python examples/05_bidirectional_linking.py
"""

from langfuse import Langfuse
from openai import OpenAI

from _config import (
    LITELLM_URL, LITELLM_KEY, MODEL_OPENAI,
    LANGFUSE_URL, LANGFUSE_PK, LANGFUSE_SK,
)


def main() -> None:
    gateway = OpenAI(api_key=LITELLM_KEY, base_url=f"{LITELLM_URL}/v1")
    langfuse = Langfuse(public_key=LANGFUSE_PK, secret_key=LANGFUSE_SK, host=LANGFUSE_URL)

    # Pre-create the trace_id so we can pass it to LiteLLM in the same call.
    trace_id = langfuse.create_trace_id()
    trace_url = langfuse.get_trace_url(trace_id=trace_id)

    with langfuse.start_as_current_observation(
        trace_context={"trace_id": trace_id},
        as_type="generation", name="example-call",
        model=MODEL_OPENAI,
        input=[{"role": "user", "content": "Reply with OK."}],
    ) as gen:
        # with_raw_response exposes LiteLLM's response headers (cost, call-id).
        raw = gateway.chat.completions.with_raw_response.create(
            model=MODEL_OPENAI,
            messages=[{"role": "user", "content": "Reply with OK."}],
            max_tokens=5,
            extra_body={
                # Forward link: visible in the LiteLLM logs UI.
                "metadata": {
                    "langfuse_trace_id": trace_id,
                    "langfuse_trace_url": trace_url,
                },
                "tags": [
                    f"langfuse_trace_id:{trace_id}",
                    trace_url,  # bare URL chip — UIs typically auto-link it
                ],
            },
        )
        resp = raw.parse()
        cost = float(raw.headers.get("x-litellm-response-cost", 0) or 0)
        gen.update(
            output=resp.choices[0].message.content,
            usage_details={
                "input": resp.usage.prompt_tokens,
                "output": resp.usage.completion_tokens,
                "total": resp.usage.total_tokens,
            },
            cost_details={"total": cost},
            metadata={
                # Backward link: resp.id == spend_log.request_id, searchable
                # in the LiteLLM logs UI.
                "litellm_request_id": resp.id,
                "litellm_call_id": raw.headers.get("x-litellm-call-id"),
            },
        )

    langfuse.flush()

    print(f"Cost (USD):       ${cost:.6f}")
    print(f"\nFrom LiteLLM → click the trace URL chip on the log row, or open:")
    print(f"  {trace_url}")
    print(f"\nFrom Langfuse → copy `litellm_request_id` from the generation's metadata,")
    print(f"  paste into the LiteLLM logs page search:")
    print(f"  {resp.id}")


if __name__ == "__main__":
    main()
