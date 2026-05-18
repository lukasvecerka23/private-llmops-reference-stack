"""Example 08 — Per-request PII guardrail opt-in.

Demonstrates how an application activates LiteLLM's content-filter guardrail
for specific requests. The guardrail (`pii-redactor`) is declared in
`litellm-config.yaml` with `pattern_name: email/us_ssn`, action: BLOCK.

The platform uses per-request opt-in (LiteLLM OSS doesn't support per-key
guardrails), so apps choose call-by-call whether to apply it. Default behavior
is OFF; pass `extra_body={"guardrails": ["pii-redactor"]}` to turn it on.

Maps to: FR-6 (governance / guardrails).

Run:
    uv run python examples/08_pii_guardrail_optin.py
"""

from openai import BadRequestError, PermissionDeniedError, OpenAI

from _config import LITELLM_URL, LITELLM_KEY, MODEL_OPENAI


def main() -> None:
    client = OpenAI(api_key=LITELLM_KEY, base_url=f"{LITELLM_URL}/v1")

    # Case 1: benign request, guardrail not opted in — succeeds.
    resp = client.chat.completions.create(
        model=MODEL_OPENAI,
        messages=[{"role": "user", "content": "What is 2+2? Reply with just the digit."}],
        max_tokens=5,
    )
    print(f"[benign] {resp.choices[0].message.content}")

    # Case 2: prompt contains an email AND opts into the guardrail — blocked.
    try:
        client.chat.completions.create(
            model=MODEL_OPENAI,
            messages=[{"role": "user", "content": "Email me at user@example.com about the project."}],
            max_tokens=20,
            extra_body={"guardrails": ["pii-redactor"]},
        )
        print("[guardrail] unexpected: completion succeeded")
    except (BadRequestError, PermissionDeniedError) as e:
        # LiteLLM returns 400 (BadRequest) or 403 (PermissionDenied) depending
        # on configuration; both are fine — content was rejected.
        print(f"[guardrail] BLOCKED ({e.status_code}): {str(e)[:120]}…")


if __name__ == "__main__":
    main()
