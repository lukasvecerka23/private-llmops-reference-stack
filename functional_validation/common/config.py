"""Configuration loaded from environment variables (with .env file support)."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

from dotenv import load_dotenv


# Load .env from repo root (one level up from this file's package).
_REPO_ROOT = Path(__file__).resolve().parents[2]
load_dotenv(_REPO_ROOT / ".env")


def _required(name: str) -> str:
    val = os.getenv(name)
    if not val:
        raise RuntimeError(
            f"Required environment variable {name!r} is not set. "
            f"See .env.example."
        )
    return val


def _optional(name: str, default: str = "") -> str:
    return os.getenv(name) or default


@dataclass(frozen=True)
class Config:
    # Platform endpoints (host-side).
    litellm_base_url: str
    langfuse_host: str

    # Credentials.
    litellm_master_key: str
    langfuse_public_key: str
    langfuse_secret_key: str

    # Cloud provider keys (used by bootstrap; validation scripts don't read directly).
    openai_api_key: str
    anthropic_api_key: str

    # Local model.
    local_base_url: str
    local_provider: str
    local_model: str

    # Test model registry names.
    test_local_model: str
    test_cloud_model: str
    test_model_b: str

    @property
    def has_local_model(self) -> bool:
        return bool(self.local_base_url)


def load_config() -> Config:
    """Build a Config from the environment. Required keys raise on access."""
    return Config(
        litellm_base_url=_optional("LITELLM_BASE_URL", "http://localhost:4000").rstrip("/"),
        langfuse_host=_optional("LANGFUSE_HOST", "http://localhost:3000").rstrip("/"),
        litellm_master_key=_required("VALIDATION_LITELLM_MASTER_KEY"),
        langfuse_public_key=_required("VALIDATION_LANGFUSE_PUBLIC_KEY"),
        langfuse_secret_key=_required("VALIDATION_LANGFUSE_SECRET_KEY"),
        openai_api_key=_optional("OPENAI_API_KEY"),
        anthropic_api_key=_optional("ANTHROPIC_API_KEY"),
        local_base_url=_optional("LOCAL_BASE_URL"),
        local_provider=_optional("LOCAL_PROVIDER", "ollama"),
        local_model=_optional("LOCAL_MODEL", "qwen3:1.7b"),
        # Default falls back to the cloud-openai alias so the suite runs
        # without a local model server. Override in .env when you have one.
        test_local_model=_optional("TEST_LOCAL_MODEL", "cloud-openai"),
        test_cloud_model=_optional("TEST_CLOUD_MODEL", "cloud-openai"),
        test_model_b=_optional("TEST_MODEL_B", "cloud-anthropic"),
    )


CONFIG = load_config()
