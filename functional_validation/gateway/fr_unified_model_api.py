"""FR-1: Applications access local and cloud-hosted models through a unified
interface, including switching between models within a single client session.

Verification approach:
    Pick two genuinely distinct provider models — local + OpenAI when a local
    model server is configured, otherwise OpenAI + Anthropic. Create one
    virtual key with access to both, instantiate a single OpenAI SDK client,
    issue completions against each model in sequence, and verify both return
    valid OpenAI-compatible responses. (Audit-log attribution for these calls
    is FR-5's responsibility.)
"""

from __future__ import annotations

import sys
import uuid

from ..common import litellm_client as ll
from ..common.config import CONFIG
from ..common.openai_client import make_openai_client
from ..common.runner import Recorder, requirement


def _is_valid_chat_response(resp) -> bool:
    return bool(
        resp
        and resp.choices
        and resp.choices[0].message
        and resp.choices[0].message.content
        and resp.id
        and resp.model
        and resp.usage
        and resp.usage.total_tokens > 0
    )


@requirement(
    "FR-1",
    "Applications access local and cloud-hosted models through a unified "
    "interface, including switching between models within a single client session.",
)
def run(rec: Recorder) -> None:
    marker = uuid.uuid4().hex[:8]

    # Pick two genuinely distinct providers.
    if CONFIG.has_local_model and CONFIG.test_local_model != CONFIG.test_cloud_model:
        model_a, model_b, scenario = CONFIG.test_local_model, CONFIG.test_cloud_model, "local+cloud"
    else:
        model_a, model_b, scenario = CONFIG.test_cloud_model, CONFIG.test_model_b, "openai+anthropic"
    if model_a == model_b:
        raise RuntimeError(
            f"FR-1 requires two distinct models but both resolved to {model_a!r}. "
            "Set TEST_CLOUD_MODEL and TEST_MODEL_B to different LiteLLM aliases."
        )
    rec.record("scenario", scenario)
    rec.record("model_a", model_a)
    rec.record("model_b", model_b)

    # Provision a virtual key with access to both models.
    key = ll.create_virtual_key(
        models=[model_a, model_b],
        key_alias=f"fr-validation-fr1-{marker}",
        metadata={"fr": "FR-1", "marker": marker},
    )
    rec.on_cleanup(lambda: ll.delete_virtual_key(key=key["key"]))
    client = make_openai_client(key["key"])

    # Same client, two different models.
    prompt = f"Reply with the single word OK. Marker={marker}"
    resp_a = client.chat.completions.create(
        model=model_a, messages=[{"role": "user", "content": prompt}], max_tokens=10
    )
    resp_b = client.chat.completions.create(
        model=model_b, messages=[{"role": "user", "content": prompt}], max_tokens=10
    )

    rec.record("model_a_returned", resp_a.model)
    rec.record("model_b_returned", resp_b.model)
    rec.record("sample_a", (resp_a.choices[0].message.content or "")[:80])
    rec.record("sample_b", (resp_b.choices[0].message.content or "")[:80])

    rec.check(
        f"{model_a} response has valid OpenAI-compatible schema",
        expected="non-empty content, id, model, usage.total_tokens > 0",
        actual=f"id={resp_a.id} model={resp_a.model} tokens={resp_a.usage.total_tokens}",
        passed=_is_valid_chat_response(resp_a),
    )
    rec.check(
        f"{model_b} response has valid OpenAI-compatible schema",
        expected="non-empty content, id, model, usage.total_tokens > 0",
        actual=f"id={resp_b.id} model={resp_b.model} tokens={resp_b.usage.total_tokens}",
        passed=_is_valid_chat_response(resp_b),
    )
    rec.check(
        f"Same client successfully called two distinct models ({scenario})",
        expected=f"non-empty completions for {model_a} and {model_b}",
        actual=f"a={bool(resp_a.choices[0].message.content)} b={bool(resp_b.choices[0].message.content)}",
        passed=bool(resp_a.choices[0].message.content) and bool(resp_b.choices[0].message.content),
    )
    rec.check(
        "Each response identifies the requested model in its `model` field",
        expected=f"resp_a.model contains {model_a!r}; resp_b.model contains {model_b!r}",
        actual=f"resp_a.model={resp_a.model!r}, resp_b.model={resp_b.model!r}",
        passed=(model_a in (resp_a.model or "")) and (model_b in (resp_b.model or "")),
    )


if __name__ == "__main__":
    sys.exit(run.standalone_main())
