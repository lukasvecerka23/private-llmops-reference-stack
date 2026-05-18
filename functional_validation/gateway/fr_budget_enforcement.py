"""FR-3: The gateway enforces configured budget limits at runtime.

Verification approach:
    Create a virtual key with a tiny max_budget, send completions in a loop
    until LiteLLM rejects a request for budget reasons, and confirm cumulative
    spend reached or exceeded the budget at the rejection point.
"""

from __future__ import annotations

import re
import sys
import time
import uuid
from typing import Any

from openai import APIError

from ..common import litellm_client as ll
from ..common.config import CONFIG
from ..common.openai_client import make_openai_client
from ..common.runner import Recorder, requirement


MAX_BUDGET_USD = 0.005
MAX_ITERATIONS = 50  # safety cap


def _looks_like_budget_error(exc: Exception) -> bool:
    msg = str(exc).lower()
    return any(token in msg for token in ("budget", "exceeded budget", "max_budget"))


@requirement("FR-3", "The gateway enforces configured budget limits at runtime.")
def run(rec: Recorder) -> None:
    marker = uuid.uuid4().hex[:8]
    # Use the more expensive cloud model so the per-iteration cost is large
    # enough to hit a $0.01 budget within MAX_ITERATIONS. With gpt-4o-mini we'd
    # need ~130 iterations.
    test_model = CONFIG.test_model_b

    key = ll.create_virtual_key(
        models=[test_model],
        max_budget=MAX_BUDGET_USD,
        key_alias=f"fr-validation-fr3-{marker}",
        metadata={"fr": "FR-3", "marker": marker},
    )
    rec.on_cleanup(lambda: ll.delete_virtual_key(key=key["key"]))
    client = make_openai_client(key["key"], timeout=30.0)

    rejected = False
    rejection_message = ""
    rejection_status: int | None = None
    successes = 0
    last_spend = 0.0
    iterations: list[dict[str, Any]] = []

    # Per-iteration marker forces a cache miss in LiteLLM (the proxy has a
    # 600s local cache on /chat/completions). Without it, only the first call
    # is billed and the budget is never reached.
    prompt_template = (
        "[{marker}-{i}] List 5 random English nouns separated by commas, "
        "then explain each in one short sentence."
    )

    for i in range(MAX_ITERATIONS):
        iteration: dict[str, Any] = {"i": i}
        try:
            resp = client.chat.completions.create(
                model=test_model,
                messages=[{"role": "user", "content": prompt_template.format(marker=marker, i=i)}],
                max_tokens=120,
            )
            iteration["status"] = 200
            iteration["tokens"] = resp.usage.total_tokens if resp.usage else None
            successes += 1
        except APIError as e:
            iteration["status"] = getattr(e, "status_code", None) or "error"
            iteration["error"] = str(e)[:300]
            if _looks_like_budget_error(e):
                rejected = True
                rejection_message = str(e)[:500]
                rejection_status = iteration["status"] if isinstance(iteration["status"], int) else 400
                iterations.append(iteration)
                break
        time.sleep(0.2)
        try:
            last_spend = ll.get_key_spend(key["key"])
            iteration["spend_after"] = last_spend
        except Exception:  # noqa: BLE001
            pass
        iterations.append(iteration)
        if last_spend >= MAX_BUDGET_USD * 2:
            break

    final_spend = last_spend
    try:
        final_spend = ll.get_key_spend(key["key"])
    except Exception:  # noqa: BLE001
        pass

    # The /key/info spend is DB-lagged. The rejection error message reports
    # the real-time cost from LiteLLM's in-memory tracker — parse it for an
    # accurate "did we hit the budget?" signal.
    rejection_cost = 0.0
    m = re.search(r"current cost:\s*([0-9.]+)", rejection_message, re.IGNORECASE)
    if m:
        try:
            rejection_cost = float(m.group(1))
        except ValueError:
            pass
    observed_spend = max(final_spend, rejection_cost)

    rec.record("iterations", iterations)
    rec.record("successes", successes)
    rec.record("rejected", rejected)
    rec.record("rejection_status", rejection_status)
    rec.record("rejection_message", rejection_message)
    rec.record("final_spend", final_spend)
    rec.record("rejection_cost", rejection_cost)

    rec.check(
        "At least one request succeeded while under budget",
        expected="≥ 1 HTTP 200",
        actual=f"{successes} HTTP 200",
        passed=successes >= 1,
    )
    rec.check(
        "A subsequent request is rejected with a budget-related error",
        expected="rejection containing 'budget' (status 400/429)",
        actual=f"rejected={rejected} status={rejection_status} msg={rejection_message[:100]}",
        passed=rejected,
    )
    rec.check(
        "Reported spend reached the configured budget",
        expected=f"observed spend ≥ {MAX_BUDGET_USD}",
        actual=f"final_spend={final_spend:.6f} rejection_cost={rejection_cost:.6f}",
        passed=observed_spend >= MAX_BUDGET_USD,
    )


if __name__ == "__main__":
    sys.exit(run.standalone_main())
