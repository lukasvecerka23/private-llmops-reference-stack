"""Thin wrappers around the LiteLLM admin API.

Reference: https://docs.litellm.ai/docs/proxy/management_endpoints
"""

from __future__ import annotations

from datetime import datetime
from typing import Any

import httpx

from .config import CONFIG


class LiteLLMAdminError(RuntimeError):
    """Raised when the LiteLLM admin API returns a non-success response."""

    def __init__(self, status: int, body: str, *, path: str):
        super().__init__(f"LiteLLM admin API {path} -> {status}: {body[:500]}")
        self.status = status
        self.body = body


def _client(timeout: float = 30.0) -> httpx.Client:
    return httpx.Client(
        base_url=CONFIG.litellm_base_url,
        headers={"Authorization": f"Bearer {CONFIG.litellm_master_key}"},
        timeout=timeout,
    )


def _post(path: str, payload: dict[str, Any], timeout: float = 30.0) -> dict[str, Any]:
    with _client(timeout) as c:
        r = c.post(path, json=payload)
    if r.status_code >= 400:
        raise LiteLLMAdminError(r.status_code, r.text, path=path)
    return r.json() if r.content else {}


def _get(path: str, params: dict[str, Any] | None = None, timeout: float = 30.0) -> Any:
    with _client(timeout) as c:
        r = c.get(path, params=params or {})
    if r.status_code >= 400:
        raise LiteLLMAdminError(r.status_code, r.text, path=path)
    return r.json() if r.content else {}


# ── Health ──────────────────────────────────────────────────────────────────


def check_health() -> bool:
    try:
        with httpx.Client(base_url=CONFIG.litellm_base_url, timeout=5.0) as c:
            r = c.get("/health/liveliness")
        return r.status_code == 200
    except Exception:
        return False


# ── Models ──────────────────────────────────────────────────────────────────


def list_models() -> list[dict[str, Any]]:
    """Return the model entries currently registered in LiteLLM."""
    data = _get("/model/info")
    # Endpoint returns {"data": [{"model_name": ..., "litellm_params": ..., ...}]}
    return data.get("data", []) if isinstance(data, dict) else []


def add_model(model_name: str, litellm_params: dict[str, Any], model_info: dict[str, Any] | None = None) -> dict[str, Any]:
    payload = {"model_name": model_name, "litellm_params": litellm_params}
    if model_info:
        payload["model_info"] = model_info
    return _post("/model/new", payload)


def delete_model(model_id: str) -> dict[str, Any]:
    return _post("/model/delete", {"id": model_id})


# ── Virtual keys ────────────────────────────────────────────────────────────


def create_virtual_key(
    *,
    models: list[str] | None = None,
    rpm_limit: int | None = None,
    tpm_limit: int | None = None,
    max_budget: float | None = None,
    metadata: dict[str, Any] | None = None,
    key_alias: str | None = None,
    guardrails: list[str] | None = None,
    duration: str | None = None,
) -> dict[str, Any]:
    payload: dict[str, Any] = {}
    if models is not None:
        payload["models"] = models
    if rpm_limit is not None:
        payload["rpm_limit"] = rpm_limit
    if tpm_limit is not None:
        payload["tpm_limit"] = tpm_limit
    if max_budget is not None:
        payload["max_budget"] = max_budget
    if metadata is not None:
        payload["metadata"] = metadata
    if key_alias is not None:
        payload["key_alias"] = key_alias
    if guardrails is not None:
        payload["guardrails"] = guardrails
    if duration is not None:
        payload["duration"] = duration
    return _post("/key/generate", payload)


def delete_virtual_key(key: str | None = None, key_id: str | None = None) -> dict[str, Any]:
    """Delete a virtual key.

    LiteLLM accepts either the key string in `keys` or the token id in `key_aliases`.
    Most reliable is to delete by the literal key value.
    """
    if not key and not key_id:
        raise ValueError("Must provide key or key_id")
    payload: dict[str, Any] = {}
    if key:
        payload["keys"] = [key]
    if key_id:
        payload.setdefault("keys", []).append(key_id)
    return _post("/key/delete", payload)


def get_key_info(key: str) -> dict[str, Any]:
    return _get("/key/info", params={"key": key})


def get_key_spend(key: str) -> float:
    info = get_key_info(key)
    # LiteLLM returns {"key": "...", "info": {"spend": 0.0, ...}}
    inner = info.get("info", info) if isinstance(info, dict) else {}
    return float(inner.get("spend", 0.0) or 0.0)


# ── Audit / spend logs ──────────────────────────────────────────────────────


def get_spend_logs(
    *,
    api_key: str | None = None,
    start_date: datetime | None = None,
    end_date: datetime | None = None,
) -> list[dict[str, Any]]:
    """Fetch spend / audit log records.

    LiteLLM exposes /spend/logs returning a list of request records with
    prompt, response, model, key, user, cost, tokens, timestamps.
    """
    params: dict[str, Any] = {}
    if api_key:
        params["api_key"] = api_key
    if start_date:
        params["start_date"] = start_date.strftime("%Y-%m-%d")
    if end_date:
        params["end_date"] = end_date.strftime("%Y-%m-%d")
    data = _get("/spend/logs", params=params)
    if isinstance(data, list):
        return data
    if isinstance(data, dict):
        return data.get("data", []) or []
    return []


# ── Guardrails ──────────────────────────────────────────────────────────────


def list_guardrails() -> list[dict[str, Any]]:
    data = _get("/guardrails/list")
    if isinstance(data, dict):
        return data.get("guardrails", []) or data.get("data", []) or []
    return data if isinstance(data, list) else []


def add_guardrail(guardrail_name: str, litellm_params: dict[str, Any]) -> dict[str, Any]:
    """Register a guardrail at runtime via the management API.

    LiteLLM accepts guardrails declaratively in litellm-config.yaml or via the
    `/guardrails` endpoint at runtime (DB-backed).
    """
    payload = {
        "guardrail": {
            "guardrail_name": guardrail_name,
            "litellm_params": litellm_params,
        }
    }
    return _post("/guardrails", payload)
