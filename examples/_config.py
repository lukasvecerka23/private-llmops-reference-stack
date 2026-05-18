"""Tiny shared config for the examples — loads `.env` at the repo root.

Examples import the values they need from this module. We deliberately keep
this file ~15 lines so anyone reading an example doesn't need to chase a
nested config system.
"""

from __future__ import annotations

import os
from pathlib import Path

from dotenv import load_dotenv

load_dotenv(Path(__file__).resolve().parent.parent / ".env")

LITELLM_URL = os.getenv("LITELLM_BASE_URL", "http://localhost:4000")
LITELLM_KEY = os.getenv("VALIDATION_LITELLM_MASTER_KEY", "sk-litellm-master-key")
LANGFUSE_URL = os.getenv("LANGFUSE_HOST", "http://localhost:3000")
LANGFUSE_PK = os.getenv("VALIDATION_LANGFUSE_PUBLIC_KEY", "pk-lf-1234567890")
LANGFUSE_SK = os.getenv("VALIDATION_LANGFUSE_SECRET_KEY", "sk-lf-1234567890")

MODEL_OPENAI = os.getenv("TEST_CLOUD_MODEL", "cloud-openai")
MODEL_ANTHROPIC = os.getenv("TEST_MODEL_B", "cloud-anthropic")
