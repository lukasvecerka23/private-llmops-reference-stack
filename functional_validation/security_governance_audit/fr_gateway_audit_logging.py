"""FR-5: Every request is logged to the gateway audit store with correct
attribution, with completeness (every request sent ↔ every record present).

Verification approach:
    Send a deterministic set of requests across two keys with distinct team
    metadata, embedding unique markers in each prompt. Read back via
    /spend/logs and assert one record per request, with correct key/model
    attribution and the markers preserved in the stored prompt content.
"""

from __future__ import annotations

import sys
import time
import uuid
from typing import Any

from ..common import litellm_client as ll
from ..common.config import CONFIG
from ..common.openai_client import make_openai_client
from ..common.runner import Recorder, requirement


def _send(client, model: str, marker: str) -> str:
    resp = client.chat.completions.create(
        model=model,
        messages=[{"role": "user", "content": f"Reply with OK. Marker={marker}"}],
        max_tokens=10,
    )
    return resp.id


@requirement(
    "FR-5",
    "Every request is logged to the gateway audit store with correct attribution, "
    "with completeness (every request sent ↔ every record present).",
)
def run(rec: Recorder) -> None:
    run_marker = uuid.uuid4().hex[:8]

    first_model = CONFIG.test_cloud_model
    second_model = CONFIG.test_model_b
    if first_model == second_model:
        raise RuntimeError(
            f"FR-5 needs two distinct models but TEST_CLOUD_MODEL and TEST_MODEL_B "
            f"both resolved to {first_model!r}."
        )

    ka = ll.create_virtual_key(
        models=[first_model, second_model],
        key_alias=f"fr-validation-fr5-a-{run_marker}",
        metadata={"fr": "FR-5", "team": "team-alpha", "marker": run_marker},
    )
    kb = ll.create_virtual_key(
        models=[first_model, second_model],
        key_alias=f"fr-validation-fr5-b-{run_marker}",
        metadata={"fr": "FR-5", "team": "team-beta", "marker": run_marker},
    )
    rec.on_cleanup(lambda: ll.delete_virtual_key(key=ka["key"]))
    rec.on_cleanup(lambda: ll.delete_virtual_key(key=kb["key"]))

    client_a = make_openai_client(ka["key"])
    client_b = make_openai_client(kb["key"])

    # 5 + 3 + 2 = 10 requests, two distinct models.
    plan: list[tuple[str, Any, str, str]] = [  # (label, client, model, marker)
        *((f"a-1st-{i}", client_a, first_model, f"{run_marker}-a-1{i}") for i in range(5)),
        *((f"b-1st-{i}", client_b, first_model, f"{run_marker}-b-1{i}") for i in range(3)),
        *((f"b-2nd-{i}", client_b, second_model, f"{run_marker}-b-2{i}") for i in range(2)),
    ]

    sent: list[dict[str, Any]] = []
    for label, client, model, marker in plan:
        try:
            rid = _send(client, model, marker)
            sent.append({"label": label, "model": model, "marker": marker, "id": rid, "ok": True})
        except Exception as e:  # noqa: BLE001
            sent.append({"label": label, "model": model, "marker": marker, "ok": False, "error": str(e)[:200]})

    successful_sent = sum(1 for s in sent if s["ok"])
    rec.record("plan_size", len(plan))
    rec.record("sent_count", successful_sent)
    rec.record("sample_sent", sent[:3])

    # Poll for log ingestion (LiteLLM writes asynchronously; ~16s budget).
    # No date filters — passing both start_date+end_date together makes
    # /spend/logs return an empty list. The api_key filter is enough.
    all_logs: list[dict[str, Any]] = []
    for _ in range(8):
        time.sleep(2)
        all_logs = ll.get_spend_logs(api_key=ka["key"]) + ll.get_spend_logs(api_key=kb["key"])
        if len(all_logs) >= successful_sent:
            break

    run_logs = [e for e in all_logs if run_marker in repr(e)]
    markers_in_logs = {
        s["marker"] for s in sent
        if s["ok"] and any(s["marker"] in repr(e) for e in run_logs)
    }
    # `model_group` is the LiteLLM alias; `model` is the underlying provider id.
    models_in_logs = {(e.get("model_group") or e.get("model")) for e in run_logs}
    models_in_logs = {m for m in models_in_logs if m}
    non_zero_costs = sum(
        1 for e in run_logs
        if (e.get("spend") or e.get("response_cost") or 0.0) > 0
    )

    rec.record("captured_count", len(run_logs))
    rec.record("sample_captured", run_logs[:2])
    rec.record("markers_present_in_logs", sorted(markers_in_logs))
    rec.record("models_in_logs", sorted(models_in_logs))
    rec.record("non_zero_cost_count", non_zero_costs)

    rec.check(
        "Every successfully sent request appears in audit logs",
        expected=f"≥ {successful_sent} matching records",
        actual=f"{len(run_logs)} captured",
        passed=len(run_logs) >= successful_sent,
    )
    rec.check(
        "Every prompt marker is preserved in stored audit content",
        expected=f"{successful_sent} markers found",
        actual=f"{len(markers_in_logs)} markers found",
        passed=len(markers_in_logs) == successful_sent,
    )
    rec.check(
        "Logs reference both invoked models",
        expected=f"both {first_model} and {second_model} present",
        actual=str(sorted(models_in_logs)),
        passed=first_model in models_in_logs and second_model in models_in_logs,
    )
    rec.check(
        "Each captured record carries a non-zero cost attribution",
        expected="all records spend > 0",
        actual=f"{non_zero_costs}/{len(run_logs)} non-zero",
        passed=len(run_logs) > 0 and non_zero_costs == len(run_logs),
    )


if __name__ == "__main__":
    sys.exit(run.standalone_main())
