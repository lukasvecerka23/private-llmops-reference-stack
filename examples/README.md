# Examples

Minimal Python scripts that demonstrate how applications integrate with the
platform. Companion to `../functional_validation/` — the validation suite
proves each functional requirement holds; these examples show how to use
the same features from real code, top-to-bottom imperative, no test
boilerplate.

## Prerequisites

- The platform must be running: `docker compose up -d`
- Validation dependencies installed: `uv sync --extra validation`
- `.env` populated with `OPENAI_API_KEY` and `ANTHROPIC_API_KEY`
- Models registered in LiteLLM: `uv run fr-bootstrap`

## Running

```bash
uv run python examples/01_basic_gateway_call.py
```

Each script prints what happened plus URLs into the LiteLLM and Langfuse
UIs where the result can be inspected.

## Index

| # | File | What it shows | Maps to FR |
|---|---|---|---|
| 01 | `01_basic_gateway_call.py` | OpenAI SDK pointed at LiteLLM, single chat completion | FR-1 |
| 02 | `02_multi_provider_chat.py` | One client switching between OpenAI and Anthropic via virtual keys | FR-1 |
| 03 | `03_chat_with_langfuse_tracing.py` | Multi-turn chat as separate traces grouped by `session_id` | FR-7 |
| 04 | `04_workflow_as_single_trace.py` | Multi-step workflow (batch summarization) as one trace with nested spans | FR-7 |
| 05 | `05_bidirectional_linking.py` | Cross-link a LiteLLM log entry with a Langfuse trace via metadata + tags + headers | FR-7 |
| 06 | `06_prompt_management.py` | Versioned prompts with label-based fetch (`staging`, `production`) | FR-8 |
| 07 | `07_dataset_evaluation.py` | Dataset, custom scorer, evaluation run with aggregated results | FR-9 + FR-10 |
| 08 | `08_pii_guardrail_optin.py` | Per-request PII guardrail activation; benign vs blocked request | FR-6 |
