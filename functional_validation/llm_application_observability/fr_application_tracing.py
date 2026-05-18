"""FR-7: Applications can create hierarchical traces with metadata via the
Langfuse SDK.

Verification approach:
    Exercise both canonical Langfuse tracing patterns in a single test:

    1. **Per-message tracing** — a 3-turn chat conversation where each turn
       is its own trace (one trace per user message; per-turn latency and
       cost). Each turn-trace has a `chat-turn` root span with `retrieval`
       and `generation` children. All three traces share `session_id`,
       so the Langfuse Sessions view groups them as one conversation.

    2. **Workflow tracing** — a batch document-summarization run modeled as
       a single trace: one root `batch-summarization` span containing one
       child span per document, and each document span contains its own
       `generation` observation.

    Each generation also exercises the bidirectional LiteLLM ↔ Langfuse
    cross-link: the request body carries `langfuse_trace_id` /
    `langfuse_trace_url` (forward link, visible in LiteLLM logs as tags +
    metadata), and the Langfuse generation records `litellm_request_id`
    (backward link, searchable in the LiteLLM logs UI).
"""

from __future__ import annotations

import sys
import time
import uuid
from typing import Any

from langfuse import propagate_attributes

from ..common import litellm_client as ll
from ..common.config import CONFIG
from ..common.langfuse_client import make_langfuse
from ..common.openai_client import make_openai_client
from ..common.runner import Recorder, requirement


CONVERSATION = [
    {"user": "Hi! What is 2 + 2? Reply with just the digit.",
     "retrieved_docs": ["arithmetic-basics", "addition-rules"]},
    {"user": "Now what is the capital of France? One word.",
     "retrieved_docs": ["geography-europe", "capitals-list"]},
    {"user": "Sort these in ascending order: 3, 1, 2. Reply with digits and commas only.",
     "retrieved_docs": ["sorting-algorithms", "comparison-rules"]},
]

BATCH_DOCUMENTS = [
    {"id": "doc-paris", "text": "Paris is the capital and most populous city of France. It is on the river Seine."},
    {"id": "doc-tokyo", "text": "Tokyo is the capital of Japan and one of the most populous metropolitan areas in the world."},
    {"id": "doc-cairo", "text": "Cairo is Egypt's sprawling capital, set on the Nile River and home to the Giza pyramids."},
]


def _call_with_links(client, *, model: str, messages, max_tokens: int, trace_id: str, trace_url: str, marker: str, extra_tags: list[str] | None = None) -> tuple[Any, dict[str, str], float]:
    """Wrap a single LiteLLM call with bidirectional Langfuse links.

    Returns (chat_completion, link_metadata, cost_usd). The link metadata is
    suitable for `gen.update(metadata=...)` and contains the litellm_request_id
    that's searchable in the LiteLLM logs UI.
    """
    raw = client.chat.completions.with_raw_response.create(
        model=model,
        messages=messages,
        max_tokens=max_tokens,
        extra_body={
            # Forward link: lands in spend log as
            # proxy_server_request.metadata.requester_metadata.* (and copied
            # into the parent metadata dict).
            "metadata": {
                "langfuse_trace_id": trace_id,
                "langfuse_trace_url": trace_url,
                "fr_marker": marker,
            },
            # Tags become request_tags — visible as chips in the LiteLLM
            # logs UI. The bare URL chip is typically auto-linked.
            "tags": [
                f"langfuse_trace_id:{trace_id}",
                f"fr_marker:{marker}",
                trace_url,
                *(extra_tags or []),
            ],
        },
    )
    resp = raw.parse()
    cost = float(raw.headers.get("x-litellm-response-cost", 0) or 0)
    link_metadata = {
        # resp.id == spend_log.request_id (chatcmpl-…) — searchable in UI.
        "litellm_request_id": resp.id,
        "litellm_call_id": raw.headers.get("x-litellm-call-id"),
        "litellm_model_id": raw.headers.get("x-litellm-model-id"),
    }
    return resp, link_metadata, cost


@requirement("FR-7", "Applications can create hierarchical traces with metadata via the Langfuse SDK.")
def run(rec: Recorder) -> None:
    marker = uuid.uuid4().hex[:8]
    session_id = f"fr-validation-fr7-{marker}"
    user_id = f"validator-{marker}"
    rec.record("session_id", session_id)
    rec.record("user_id", user_id)
    rec.record("marker", marker)

    # ── Setup ──────────────────────────────────────────────────────────────
    key = ll.create_virtual_key(
        models=[CONFIG.test_cloud_model],
        key_alias=f"fr-validation-fr7-{marker}",
        metadata={"fr": "FR-7", "marker": marker},
    )
    rec.on_cleanup(lambda: ll.delete_virtual_key(key=key["key"]))
    gateway_client = make_openai_client(key["key"])

    langfuse = make_langfuse()
    rec.on_cleanup(langfuse.shutdown)

    # ── Pattern 1: chat (one trace per turn, grouped by session). ──────────
    chat_history: list[dict[str, str]] = [
        {"role": "system", "content": "You are a concise assistant. Reply with the shortest correct answer."}
    ]
    turn_records: list[dict[str, Any]] = []
    n = len(CONVERSATION)

    for i, step in enumerate(CONVERSATION, start=1):
        user_msg = step["user"]
        chat_history.append({"role": "user", "content": user_msg})

        # Pre-create the trace_id so we can pass it to LiteLLM BEFORE the call.
        turn_trace_id = langfuse.create_trace_id()
        turn_trace_url = langfuse.get_trace_url(trace_id=turn_trace_id)

        with langfuse.start_as_current_observation(
            trace_context={"trace_id": turn_trace_id},
            as_type="span",
            name=f"chat-turn-{i}",
            input={"user_message": user_msg},
        ) as turn:
            with propagate_attributes(
                session_id=session_id, user_id=user_id,
                metadata={"component": "fr-validation", "marker": marker, "turn": str(i)},
            ):
                with langfuse.start_as_current_observation(
                    as_type="span", name="retrieval", input={"query": user_msg},
                ) as retrieval:
                    retrieval.update(output={"docs": step["retrieved_docs"], "k": len(step["retrieved_docs"])})

                with langfuse.start_as_current_observation(
                    as_type="generation", name="generation",
                    model=CONFIG.test_cloud_model, input=chat_history,
                ) as generation:
                    resp, link_md, cost = _call_with_links(
                        gateway_client,
                        model=CONFIG.test_cloud_model,
                        messages=chat_history,
                        max_tokens=20,
                        trace_id=turn_trace_id,
                        trace_url=turn_trace_url,
                        marker=marker,
                    )
                    completion = (resp.choices[0].message.content or "").strip()
                    generation.update(
                        output=completion,
                        usage_details={
                            "input": resp.usage.prompt_tokens if resp.usage else 0,
                            "output": resp.usage.completion_tokens if resp.usage else 0,
                            "total": resp.usage.total_tokens if resp.usage else 0,
                        },
                        cost_details={"total": cost},
                        metadata=link_md,
                    )

                chat_history.append({"role": "assistant", "content": completion})
                turn.update(output={"answer": completion})

        turn_records.append({"i": i, "trace_id": turn_trace_id, "user": user_msg, "answer": completion, "cost": cost})

    rec.record("turns", [
        {"i": t["i"], "trace_id": t["trace_id"], "answer": t["answer"][:60], "cost": t["cost"]}
        for t in turn_records
    ])

    # ── Pattern 2: workflow (one trace, many internal items). ──────────────
    m = len(BATCH_DOCUMENTS)
    workflow_trace_id = langfuse.create_trace_id()
    workflow_trace_url = langfuse.get_trace_url(trace_id=workflow_trace_id)
    item_summaries: list[dict[str, Any]] = []
    workflow_total_cost = 0.0

    with langfuse.start_as_current_observation(
        trace_context={"trace_id": workflow_trace_id},
        as_type="span", name="batch-summarization",
        input={"document_count": m, "doc_ids": [d["id"] for d in BATCH_DOCUMENTS]},
    ) as workflow:
        with propagate_attributes(
            session_id=session_id, user_id=user_id,
            metadata={"component": "fr-validation", "marker": marker, "scenario": "batch-workflow"},
        ):
            for doc in BATCH_DOCUMENTS:
                msgs = [
                    {"role": "system", "content": "Summarize the document in one short sentence."},
                    {"role": "user", "content": doc["text"]},
                ]
                with langfuse.start_as_current_observation(
                    as_type="span", name=f"item-{doc['id']}",
                    input={"document_id": doc["id"], "text": doc["text"]},
                ) as item:
                    with langfuse.start_as_current_observation(
                        as_type="generation", name="summarize",
                        model=CONFIG.test_cloud_model, input=msgs,
                    ) as gen:
                        resp, link_md, cost = _call_with_links(
                            gateway_client,
                            model=CONFIG.test_cloud_model,
                            messages=msgs,
                            max_tokens=40,
                            trace_id=workflow_trace_id,
                            trace_url=workflow_trace_url,
                            marker=marker,
                            extra_tags=[f"batch_item:{doc['id']}"],
                        )
                        summary = (resp.choices[0].message.content or "").strip()
                        workflow_total_cost += cost
                        gen.update(
                            output=summary,
                            usage_details={
                                "input": resp.usage.prompt_tokens if resp.usage else 0,
                                "output": resp.usage.completion_tokens if resp.usage else 0,
                                "total": resp.usage.total_tokens if resp.usage else 0,
                            },
                            cost_details={"total": cost},
                            metadata=link_md,
                        )
                    item.update(output={"summary": summary})
                    item_summaries.append({
                        "id": doc["id"], "summary": summary[:80], "cost": cost,
                        "litellm_request_id": link_md["litellm_request_id"],
                    })
            workflow.update(output={"summaries": item_summaries, "total_cost": workflow_total_cost})

    langfuse.flush()
    rec.record("workflow_trace_id", workflow_trace_id)
    rec.record("workflow_trace_url", workflow_trace_url)
    rec.record("workflow_summaries", item_summaries)
    rec.record("workflow_total_cost", workflow_total_cost)

    # ── Verification ───────────────────────────────────────────────────────
    # Fetch every turn-trace.
    fetched_traces: list[Any] = []
    for record in turn_records:
        fetched: Any = None
        for _ in range(10):
            time.sleep(1)
            try:
                fetched = langfuse.api.trace.get(record["trace_id"])
                if fetched and len(getattr(fetched, "observations", []) or []) >= 3:
                    break
            except Exception:  # noqa: BLE001
                fetched = None
        fetched_traces.append(fetched)

    valid_traces = 0
    traces_with_attribution = 0
    traces_with_retrieval_and_generation = 0
    gens_with_model = 0
    gens_with_io = 0
    gens_with_cost = 0
    gens_with_request_id = 0
    per_trace_summary: list[dict[str, Any]] = []

    for fetched, record in zip(fetched_traces, turn_records):
        if fetched is None:
            per_trace_summary.append({"i": record["i"], "trace_id": record["trace_id"], "fetched": False})
            continue
        valid_traces += 1
        obs = list(getattr(fetched, "observations", []) or [])
        obs_names = [getattr(o, "name", None) for o in obs]
        obs_types = [(getattr(o, "type", "") or "").upper() for o in obs]
        if (getattr(fetched, "session_id", None) == session_id
                and getattr(fetched, "user_id", None) == user_id):
            traces_with_attribution += 1
        if "retrieval" in obs_names and any(t == "GENERATION" for t in obs_types):
            traces_with_retrieval_and_generation += 1
        for o in obs:
            if (getattr(o, "type", "") or "").upper() != "GENERATION":
                continue
            if getattr(o, "model", None) == CONFIG.test_cloud_model:
                gens_with_model += 1
            if getattr(o, "input", None) and getattr(o, "output", None):
                gens_with_io += 1
            cd = getattr(o, "cost_details", None) or {}
            if isinstance(cd, dict) and float(cd.get("total") or 0) > 0:
                gens_with_cost += 1
            md = getattr(o, "metadata", None) or {}
            if isinstance(md, dict) and md.get("litellm_request_id"):
                gens_with_request_id += 1
        per_trace_summary.append({
            "i": record["i"], "trace_id": record["trace_id"], "fetched": True,
            "obs_names": obs_names,
        })
    rec.record("per_trace_summary", per_trace_summary)

    # Fetch the workflow trace.
    workflow_trace: Any = None
    for _ in range(10):
        time.sleep(1)
        try:
            workflow_trace = langfuse.api.trace.get(workflow_trace_id)
            if workflow_trace and len(getattr(workflow_trace, "observations", []) or []) >= 1 + 2 * m:
                break
        except Exception:  # noqa: BLE001
            workflow_trace = None

    workflow_obs_names: list[str] = []
    workflow_item_count = 0
    workflow_generation_count = 0
    workflow_session_match = False
    if workflow_trace is not None:
        wobs = list(getattr(workflow_trace, "observations", []) or [])
        workflow_obs_names = [getattr(o, "name", None) for o in wobs]
        workflow_item_count = sum(1 for n_ in workflow_obs_names if n_ and n_.startswith("item-"))
        workflow_generation_count = sum(
            1 for o in wobs if (getattr(o, "type", "") or "").upper() == "GENERATION"
        )
        workflow_session_match = (
            getattr(workflow_trace, "session_id", None) == session_id
            and getattr(workflow_trace, "user_id", None) == user_id
        )
        # Roll the workflow's generations into the same counters.
        for o in wobs:
            if (getattr(o, "type", "") or "").upper() != "GENERATION":
                continue
            cd = getattr(o, "cost_details", None) or {}
            if isinstance(cd, dict) and float(cd.get("total") or 0) > 0:
                gens_with_cost += 1
            md = getattr(o, "metadata", None) or {}
            if isinstance(md, dict) and md.get("litellm_request_id"):
                gens_with_request_id += 1
    rec.record("workflow_obs_names", workflow_obs_names)
    rec.record("gens_with_cost", gens_with_cost)
    rec.record("gens_with_request_id", gens_with_request_id)

    # Verify the session groups all turn traces + the workflow trace.
    total_expected_traces = n + 1
    session_trace_count: int | None = None
    try:
        session_record = langfuse.api.sessions.get(session_id)
        session_traces = list(getattr(session_record, "traces", []) or [])
        session_trace_count = len(session_traces)
        rec.record("session_trace_count", session_trace_count)
        rec.record("session_trace_ids", [getattr(t, "id", None) for t in session_traces])
    except Exception as e:  # noqa: BLE001
        rec.record("session_lookup_error", f"{type(e).__name__}: {e}")

    # Forward link: poll for spend log ingestion.
    def _requester_metadata(entry: dict[str, Any]) -> dict[str, Any]:
        psr = entry.get("proxy_server_request") or {}
        inner = psr.get("metadata") or {}
        req = inner.get("requester_metadata") or {}
        return req if isinstance(req, dict) else {}

    total_generations = n + m
    marker_logs: list[dict[str, Any]] = []
    logs_with_trace_url = 0
    for _ in range(8):
        marker_logs = [
            entry for entry in ll.get_spend_logs(api_key=key["key"])
            if marker in repr(entry)
        ]
        logs_with_trace_url = sum(
            1 for entry in marker_logs
            if _requester_metadata(entry).get("langfuse_trace_url")
        )
        if logs_with_trace_url >= total_generations:
            break
        time.sleep(2)
    rec.record("litellm_logs_for_marker", len(marker_logs))
    rec.record("litellm_logs_with_langfuse_url", logs_with_trace_url)
    rec.record("sample_requester_metadata",
               _requester_metadata(marker_logs[0]) if marker_logs else {})

    # ── Assertions ─────────────────────────────────────────────────────────
    rec.check(
        "Each turn is fetchable as a Langfuse trace",
        expected=f"{n} traces retrievable", actual=f"{valid_traces}/{n} retrievable",
        passed=valid_traces == n,
    )
    rec.check(
        "All turn-traces share the same session_id and user_id",
        expected=f"all {n} carry session_id={session_id}, user_id={user_id}",
        actual=f"{traces_with_attribution}/{n} match",
        passed=traces_with_attribution == n,
    )
    rec.check(
        "Each turn-trace contains both a retrieval and a generation observation",
        expected=f"{n} traces with retrieval + generation children",
        actual=f"{traces_with_retrieval_and_generation}/{n} match",
        passed=traces_with_retrieval_and_generation == n,
    )
    rec.check(
        "Each generation records the correct model + non-empty input/output",
        expected=f"{n} generations matching model and {n} with input+output",
        actual=f"model={gens_with_model}/{n}, io={gens_with_io}/{n}",
        passed=gens_with_model >= n and gens_with_io >= n,
    )
    rec.check(
        "Workflow trace contains one item-* span per document",
        expected=f"{m} item-* spans in the workflow trace",
        actual=f"{workflow_item_count} found",
        passed=workflow_item_count == m,
    )
    rec.check(
        "Workflow trace contains one generation per document with session attribution",
        expected=f"{m} generations + session_id={session_id}",
        actual=f"generations={workflow_generation_count}, session_match={workflow_session_match}",
        passed=workflow_generation_count == m and workflow_session_match,
    )
    rec.check(
        "Langfuse session groups all turn-traces AND the workflow trace",
        expected=f"session contains ≥ {total_expected_traces} traces",
        actual=f"session_trace_count={session_trace_count}",
        passed=session_trace_count is not None and session_trace_count >= total_expected_traces,
    )
    rec.check(
        "Backward link: each Langfuse generation carries the LiteLLM request_id",
        expected=f"{total_generations} generations with metadata.litellm_request_id",
        actual=f"{gens_with_request_id} found",
        passed=gens_with_request_id >= total_generations,
    )
    rec.check(
        "Cost correlation: each Langfuse generation has a non-zero cost",
        expected=f"{total_generations} generations with cost_details.total > 0",
        actual=f"{gens_with_cost} have cost",
        passed=gens_with_cost >= total_generations,
    )
    rec.check(
        "Forward link: LiteLLM spend logs reference the Langfuse trace URL",
        expected=f"≥ {total_generations} spend logs with requester_metadata.langfuse_trace_url",
        actual=f"{logs_with_trace_url}/{len(marker_logs)} entries carry the URL",
        passed=logs_with_trace_url >= total_generations,
    )


if __name__ == "__main__":
    sys.exit(run.standalone_main())
