"""FR-2: The gateway enforces configured rate limits at runtime.

Verification approach:
    Create a virtual key with a low RPM limit, issue more requests than the
    limit in rapid succession, and assert at least one is rejected with HTTP
    429. Capture rate-limit headers from the rejected response.
"""

from __future__ import annotations

import sys
import time
import uuid
from typing import Any

from openai import RateLimitError

from ..common import litellm_client as ll
from ..common.config import CONFIG
from ..common.openai_client import make_openai_client
from ..common.runner import Recorder, requirement


RPM = 5
TOTAL_REQUESTS = 10


@requirement("FR-2", "The gateway enforces configured rate limits at runtime.")
def run(rec: Recorder) -> None:
    marker = uuid.uuid4().hex[:8]

    key = ll.create_virtual_key(
        models=[CONFIG.test_local_model],
        rpm_limit=RPM,
        key_alias=f"fr-validation-fr2-{marker}",
        metadata={"fr": "FR-2", "marker": marker},
    )
    rec.on_cleanup(lambda: ll.delete_virtual_key(key=key["key"]))
    # max_retries=0: surface 429 immediately. The OpenAI SDK otherwise sleeps
    # the Retry-After interval and silently retries — masking the rate limit.
    client = make_openai_client(key["key"], timeout=15.0, max_retries=0)

    successes = 0
    rate_limited = 0
    first_429_headers: dict[str, str] | None = None
    history: list[dict[str, Any]] = []

    for i in range(TOTAL_REQUESTS):
        t0 = time.monotonic()
        entry: dict[str, Any] = {"i": i}
        try:
            resp = client.chat.completions.create(
                model=CONFIG.test_local_model,
                messages=[{"role": "user", "content": "Reply with OK."}],
                max_tokens=5,
            )
            entry["status"] = 200
            entry["latency_ms"] = round((time.monotonic() - t0) * 1000)
            entry["id"] = resp.id
            successes += 1
        except RateLimitError as e:
            entry["status"] = getattr(e, "status_code", 429)
            entry["latency_ms"] = round((time.monotonic() - t0) * 1000)
            entry["error"] = str(e)[:200]
            if first_429_headers is None and getattr(e, "response", None) is not None:
                first_429_headers = {
                    k.lower(): v
                    for k, v in e.response.headers.items()
                    if k.lower().startswith("x-ratelimit") or k.lower() == "retry-after"
                }
                entry["headers"] = first_429_headers
            rate_limited += 1
        except Exception as e:  # noqa: BLE001
            entry["status"] = "error"
            entry["error"] = f"{type(e).__name__}: {e}"
        history.append(entry)

    rec.record("requests", history)
    rec.record("success_count", successes)
    rec.record("rate_limited_count", rate_limited)
    rec.record("first_429_headers", first_429_headers)

    rec.check(
        f"At least one request succeeds (within RPM={RPM})",
        expected="≥ 1 HTTP 200",
        actual=f"{successes} HTTP 200",
        passed=successes >= 1,
    )
    rec.check(
        "At least one subsequent request is rejected with 429",
        expected="≥ 1 HTTP 429",
        actual=f"{rate_limited} HTTP 429",
        passed=rate_limited >= 1,
    )
    rec.check(
        "Successes do not exceed configured RPM",
        expected=f"successes ≤ {RPM}",
        actual=f"{successes} successes",
        passed=successes <= RPM,
    )
    rec.check(
        "Rate-limit response includes informative headers",
        expected="x-ratelimit-* or retry-after header present",
        actual=f"headers={first_429_headers}",
        passed=bool(first_429_headers),
    )


if __name__ == "__main__":
    sys.exit(run.standalone_main())
