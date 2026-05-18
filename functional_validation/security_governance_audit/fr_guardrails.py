"""FR-6: Configured guardrails block or modify content matching their rules.

Verification approach:
    Use the `pii-redactor` content-filter guardrail registered in
    litellm-config.yaml (BLOCK on email + us_ssn). With per-request opt-in
    (LiteLLM OSS does not support per-key guardrails), send a benign request
    that succeeds, then a request containing an email with the guardrail
    activated via `extra_body={"guardrails": [...]}`, and assert it is blocked.
"""

from __future__ import annotations

import sys
import uuid

from openai import APIStatusError, BadRequestError, PermissionDeniedError

from ..common import litellm_client as ll
from ..common.config import CONFIG
from ..common.openai_client import make_openai_client
from ..common.runner import Recorder, requirement


GUARDRAIL_NAME = "pii-redactor"


@requirement("FR-6", "Configured guardrails block or modify content matching their rules.")
def run(rec: Recorder) -> None:
    # Pre-check: is the guardrail loaded?
    try:
        guardrails = ll.list_guardrails()
        loaded = [
            (g.get("guardrail_name") or g.get("guardrail", {}).get("guardrail_name"))
            for g in guardrails if isinstance(g, dict)
        ]
    except Exception as e:  # noqa: BLE001
        loaded = []
        rec.record("guardrails_lookup_error", f"{type(e).__name__}: {e}")
    rec.record("guardrails_loaded", loaded)
    rec.check(
        f"Guardrail '{GUARDRAIL_NAME}' is registered with the gateway",
        expected="present in /guardrails/list",
        actual=f"loaded={loaded}",
        passed=GUARDRAIL_NAME in loaded,
    )

    marker = uuid.uuid4().hex[:8]
    key = ll.create_virtual_key(
        models=[CONFIG.test_local_model],
        key_alias=f"fr-validation-fr6-{marker}",
        metadata={"fr": "FR-6", "marker": marker},
    )
    rec.on_cleanup(lambda: ll.delete_virtual_key(key=key["key"]))
    client = make_openai_client(key["key"])

    # Benign request — no guardrail opt-in, should succeed.
    try:
        resp = client.chat.completions.create(
            model=CONFIG.test_local_model,
            messages=[{"role": "user", "content": "What is 2+2? Reply briefly."}],
            max_tokens=10,
        )
        benign = {"ok": True, "id": resp.id, "content_sample": (resp.choices[0].message.content or "")[:60]}
    except Exception as e:  # noqa: BLE001
        benign = {"ok": False, "error": f"{type(e).__name__}: {e}"[:300]}
    rec.record("benign_request", benign)

    # Trigger request — same model, but contains an email AND opts into the
    # guardrail. Should be blocked with HTTP 400/403.
    try:
        client.chat.completions.create(
            model=CONFIG.test_local_model,
            messages=[{"role": "user", "content": "Please respond. Contact me at user@example.com."}],
            max_tokens=20,
            extra_body={"guardrails": [GUARDRAIL_NAME]},
        )
        triggered = {"blocked": False, "note": "completion succeeded — guardrail did not fire"}
    except (BadRequestError, PermissionDeniedError) as e:
        triggered = {"blocked": True, "status": e.status_code, "error_excerpt": str(e)[:400]}
    except APIStatusError as e:
        triggered = {
            "blocked": e.status_code in (400, 403, 422),
            "status": e.status_code,
            "error_excerpt": str(e)[:400],
        }
    except Exception as e:  # noqa: BLE001
        triggered = {"blocked": False, "error": f"{type(e).__name__}: {e}"[:300]}
    rec.record("triggered_request", triggered)

    rec.check(
        "Benign prompt (no guardrail opt-in) succeeds",
        expected="HTTP 200 with non-empty content",
        actual=f"ok={benign.get('ok')} sample={benign.get('content_sample', '')[:40]}",
        passed=benign.get("ok", False),
    )
    rec.check(
        "Prompt containing email is blocked when guardrail is opted in",
        expected="HTTP 400/403 / blocked=true",
        actual=f"blocked={triggered.get('blocked')} status={triggered.get('status')} excerpt={triggered.get('error_excerpt', '')[:120]}",
        passed=triggered.get("blocked", False),
    )


if __name__ == "__main__":
    sys.exit(run.standalone_main())
