"""Example 04 — A multi-step workflow as ONE Langfuse trace.

Demonstrates the alternative tracing pattern (vs. one-trace-per-message):
when an application processes many items as part of a single logical job
(batch summarization, agentic loops, multi-tool RAG), modeling the entire
job as one trace gives a top-down view of the whole operation.

Each item becomes a child span inside the workflow trace, and each item's LLM
call becomes a generation observation under that span. You see the whole
pipeline in one trace tree.

Maps to: FR-7 (application observability — workflow pattern).

Run:
    uv run python examples/04_workflow_as_single_trace.py
"""

from langfuse import Langfuse
from openai import OpenAI

from _config import (
    LITELLM_URL, LITELLM_KEY, MODEL_OPENAI,
    LANGFUSE_URL, LANGFUSE_PK, LANGFUSE_SK,
)


DOCUMENTS = [
    {"id": "doc-paris", "text": "Paris is the capital and most populous city of France."},
    {"id": "doc-tokyo", "text": "Tokyo is the capital of Japan and one of the world's largest metropolitan areas."},
    {"id": "doc-cairo", "text": "Cairo is Egypt's capital, set on the Nile River and home to the Giza pyramids."},
]


def main() -> None:
    gateway = OpenAI(api_key=LITELLM_KEY, base_url=f"{LITELLM_URL}/v1")
    langfuse = Langfuse(public_key=LANGFUSE_PK, secret_key=LANGFUSE_SK, host=LANGFUSE_URL)

    summaries: list[dict] = []

    # Single root trace for the whole workflow.
    with langfuse.start_as_current_observation(
        as_type="span", name="batch-summarization",
        input={"document_count": len(DOCUMENTS)},
    ) as workflow:
        trace_id = workflow.trace_id

        for doc in DOCUMENTS:
            messages = [
                {"role": "system", "content": "Summarize the document in one short sentence."},
                {"role": "user", "content": doc["text"]},
            ]

            with langfuse.start_as_current_observation(
                as_type="span", name=f"item-{doc['id']}",
                input={"document_id": doc["id"]},
            ) as item:
                with langfuse.start_as_current_observation(
                    as_type="generation", name="summarize",
                    model=MODEL_OPENAI, input=messages,
                ) as gen:
                    resp = gateway.chat.completions.create(
                        model=MODEL_OPENAI, messages=messages, max_tokens=40,
                    )
                    summary = resp.choices[0].message.content or ""
                    gen.update(
                        output=summary,
                        usage_details={
                            "input": resp.usage.prompt_tokens,
                            "output": resp.usage.completion_tokens,
                            "total": resp.usage.total_tokens,
                        },
                    )
                item.update(output={"summary": summary})
                summaries.append({"id": doc["id"], "summary": summary})

        workflow.update(output={"summaries": summaries})

    langfuse.flush()

    for s in summaries:
        print(f"  · {s['id']}: {s['summary']}")
    print(f"\nTrace: {LANGFUSE_URL}/project/my-project/traces/{trace_id}")


if __name__ == "__main__":
    main()
