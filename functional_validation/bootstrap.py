"""Idempotent platform pre-configuration for the functional validation suite.

Registers the cloud and (optionally) local test models in LiteLLM, verifies the
content-filter guardrail is loaded, and runs a tiny smoke completion against
each model so registration errors surface immediately.

Usage::

    uv run fr-bootstrap            # idempotent; skips already-registered models
    uv run fr-bootstrap --force    # delete and re-register every test model

This does NOT touch Langfuse — Langfuse credentials are seeded by docker-compose
via LANGFUSE_INIT_* env vars.
"""

from __future__ import annotations

import argparse
import sys
from typing import Any

from openai import OpenAI

from .common import litellm_client as ll
from .common.config import CONFIG
from .common.openai_client import make_openai_client


# ── Model recipes ───────────────────────────────────────────────────────────


def _cloud_openai_recipe() -> dict[str, Any]:
    return {
        "model_name": CONFIG.test_cloud_model,
        "litellm_params": {
            "model": "openai/gpt-4o-mini",
            "api_key": CONFIG.openai_api_key,
        },
    }


def _cloud_anthropic_recipe() -> dict[str, Any]:
    # Use the dated model ID — LiteLLM resolves it directly against the Anthropic
    # API and includes it in its cost map. The undated alias "claude-haiku-4-5"
    # is rejected by older LiteLLM versions.
    return {
        "model_name": CONFIG.test_model_b,
        "litellm_params": {
            "model": "anthropic/claude-haiku-4-5-20251001",
            "api_key": CONFIG.anthropic_api_key,
        },
    }


def _local_recipe() -> dict[str, Any] | None:
    if not CONFIG.has_local_model:
        return None
    provider = CONFIG.local_provider.lower()
    if provider == "ollama":
        litellm_model = f"ollama_chat/{CONFIG.local_model}"
    elif provider == "lm_studio":
        litellm_model = f"lm_studio/{CONFIG.local_model}"
    else:
        raise SystemExit(
            f"Unsupported LOCAL_PROVIDER {provider!r}. Use 'ollama' or 'lm_studio'."
        )
    return {
        "model_name": CONFIG.test_local_model,
        "litellm_params": {
            "model": litellm_model,
            "api_base": CONFIG.local_base_url,
        },
    }


# ── Operations ──────────────────────────────────────────────────────────────


def _existing_models() -> dict[str, str]:
    """Map model_name -> model_id for currently registered models."""
    out: dict[str, str] = {}
    for entry in ll.list_models():
        name = entry.get("model_name")
        info = entry.get("model_info") or {}
        mid = info.get("id") or entry.get("id")
        if name and mid:
            out[name] = mid
    return out


def _ensure_model(recipe: dict[str, Any], existing: dict[str, str], *, force: bool = False) -> str:
    name = recipe["model_name"]
    if name in existing:
        if not force:
            print(f"  · {name}: already registered (id={existing[name][:8]}…) — skipping")
            return "exists"
        try:
            ll.delete_model(existing[name])
            print(f"  · {name}: deleted (forced re-register)")
        except Exception as e:  # noqa: BLE001
            print(f"  · {name}: delete failed ({e}); attempting re-add anyway")
    ll.add_model(name, recipe["litellm_params"])
    print(f"  · {name}: registered")
    return "created"


def _smoke_test(model_name: str) -> tuple[bool, str]:
    client: OpenAI = make_openai_client(CONFIG.litellm_master_key, timeout=30.0)
    try:
        resp = client.chat.completions.create(
            model=model_name,
            messages=[{"role": "user", "content": "Reply with the single word OK."}],
            max_tokens=10,
        )
        text = (resp.choices[0].message.content or "").strip()
        return True, text
    except Exception as e:  # noqa: BLE001
        return False, f"{type(e).__name__}: {e}"


def _ensure_guardrail() -> bool:
    try:
        guardrails = ll.list_guardrails()
    except ll.LiteLLMAdminError as e:
        print(f"  · guardrail listing failed: {e}")
        return False
    names = {
        (g.get("guardrail_name") or g.get("guardrail", {}).get("guardrail_name"))
        for g in guardrails
        if isinstance(g, dict)
    }
    if "pii-redactor" in names:
        print("  · pii-redactor: loaded")
        return True
    print(
        "  · pii-redactor: NOT loaded. Restart LiteLLM to pick up litellm-config.yaml:\n"
        "      docker compose restart litellm"
    )
    return False


# ── Entry point ─────────────────────────────────────────────────────────────


def main() -> int:
    parser = argparse.ArgumentParser(description="Bootstrap LiteLLM for the functional validation suite.")
    parser.add_argument("--force", action="store_true", help="delete and re-register existing test models")
    args = parser.parse_args()

    print(f"Bootstrap → LiteLLM at {CONFIG.litellm_base_url}")

    if not ll.check_health():
        print(
            f"  ✗ LiteLLM is not reachable at {CONFIG.litellm_base_url}.\n"
            "    Start the platform first: docker compose up -d"
        )
        return 2

    if not CONFIG.openai_api_key:
        print("  ✗ OPENAI_API_KEY is not set in .env — required for cloud-openai.")
        return 2
    if not CONFIG.anthropic_api_key:
        print("  ✗ ANTHROPIC_API_KEY is not set in .env — required for cloud-anthropic.")
        return 2

    print("\nRegistering models")
    existing = _existing_models()
    recipes = [_cloud_openai_recipe(), _cloud_anthropic_recipe()]
    local = _local_recipe()
    if local:
        recipes.append(local)
    elif CONFIG.test_local_model == CONFIG.test_cloud_model:
        pass  # explicit alias to cloud
    else:
        print(
            f"  · LOCAL_BASE_URL is not set — skipping local model registration.\n"
            f"    Validation scripts will use TEST_LOCAL_MODEL={CONFIG.test_local_model!r}\n"
            "    which must already exist (or set TEST_LOCAL_MODEL=cloud-openai)."
        )

    for recipe in recipes:
        _ensure_model(recipe, existing, force=args.force)

    print("\nGuardrail")
    guardrail_ok = _ensure_guardrail()

    print("\nSmoke tests (one tiny completion per model)")
    smoke_targets = [r["model_name"] for r in recipes]
    failures: list[str] = []
    for name in smoke_targets:
        ok, body = _smoke_test(name)
        marker = "✓" if ok else "✗"
        if ok:
            print(f"  {marker} {name}: {body[:80]}")
        else:
            print(f"  {marker} {name}:")
            for line in body.splitlines():
                print(f"      {line}")
            failures.append(name)

    print("\nDone." if not failures and guardrail_ok else "\nDone with warnings.")
    if failures:
        print(f"  Smoke-test failures: {', '.join(failures)}")
        return 1
    if not guardrail_ok:
        print("  Restart LiteLLM and re-run `uv run fr-bootstrap` to confirm guardrail.")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
