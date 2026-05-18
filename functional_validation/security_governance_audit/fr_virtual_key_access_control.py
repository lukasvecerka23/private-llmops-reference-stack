"""FR-4: The gateway enforces per-key model access restrictions at runtime.

Verification approach:
    Provision two keys with different model allow-lists. Verify allowed-model
    requests succeed and disallowed-model requests are rejected with an
    authorization error.
"""

from __future__ import annotations

import sys
import uuid
from typing import Any

from openai import APIStatusError, AuthenticationError, PermissionDeniedError

from ..common import litellm_client as ll
from ..common.config import CONFIG
from ..common.openai_client import make_openai_client
from ..common.runner import Recorder, requirement


def _attempt(client, model: str) -> dict[str, Any]:
    try:
        resp = client.chat.completions.create(
            model=model,
            messages=[{"role": "user", "content": "Reply with OK."}],
            max_tokens=5,
        )
        return {
            "status": 200,
            "ok": True,
            "id": resp.id,
            "content_sample": (resp.choices[0].message.content or "")[:60],
        }
    except (PermissionDeniedError, AuthenticationError, APIStatusError) as e:
        return {"status": e.status_code, "ok": False, "error": str(e)[:300]}
    except Exception as e:  # noqa: BLE001
        return {"status": "error", "ok": False, "error": f"{type(e).__name__}: {e}"[:300]}


@requirement("FR-4", "The gateway enforces per-key model access restrictions at runtime.")
def run(rec: Recorder) -> None:
    marker = uuid.uuid4().hex[:8]

    # TEST_CLOUD_MODEL + TEST_MODEL_B is a known-distinct provider pair, so
    # the test stays meaningful even if TEST_LOCAL_MODEL aliases to one of them.
    allowed_model = CONFIG.test_cloud_model
    denied_model = CONFIG.test_model_b
    if allowed_model == denied_model:
        raise RuntimeError(
            f"FR-4 needs two distinct models but TEST_CLOUD_MODEL and TEST_MODEL_B "
            f"both resolved to {allowed_model!r}."
        )

    ka = ll.create_virtual_key(
        models=[allowed_model],
        key_alias=f"fr-validation-fr4-a-{marker}",
        metadata={"fr": "FR-4", "marker": marker, "scope": "single-model"},
    )
    kb = ll.create_virtual_key(
        models=[allowed_model, denied_model],
        key_alias=f"fr-validation-fr4-b-{marker}",
        metadata={"fr": "FR-4", "marker": marker, "scope": "both"},
    )
    rec.on_cleanup(lambda: ll.delete_virtual_key(key=ka["key"]))
    rec.on_cleanup(lambda: ll.delete_virtual_key(key=kb["key"]))

    client_a = make_openai_client(ka["key"])
    client_b = make_openai_client(kb["key"])

    a_allowed = _attempt(client_a, allowed_model)
    a_denied = _attempt(client_a, denied_model)
    b_allowed = _attempt(client_b, allowed_model)
    b_other = _attempt(client_b, denied_model)

    rec.record("key_a_allowed_model", a_allowed)
    rec.record("key_a_denied_model", a_denied)
    rec.record("key_b_allowed_model", b_allowed)
    rec.record("key_b_other_model", b_other)

    rec.check(
        "Key A succeeds against its allowed model",
        expected="HTTP 200",
        actual=f"status={a_allowed['status']}",
        passed=a_allowed["ok"],
    )
    rec.check(
        "Key A is rejected when calling a model outside its allow-list",
        expected="HTTP 401/403 (or 400) authorization error",
        actual=f"status={a_denied['status']} error={a_denied.get('error', '')[:120]}",
        passed=(not a_denied["ok"]) and a_denied["status"] in (400, 401, 403),
    )
    rec.check(
        "Key B succeeds against the first model",
        expected="HTTP 200",
        actual=f"status={b_allowed['status']}",
        passed=b_allowed["ok"],
    )
    rec.check(
        "Key B succeeds against the second model",
        expected="HTTP 200",
        actual=f"status={b_other['status']}",
        passed=b_other["ok"],
    )


if __name__ == "__main__":
    sys.exit(run.standalone_main())
