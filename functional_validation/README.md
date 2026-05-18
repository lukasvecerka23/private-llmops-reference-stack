# Functional validation suite

Runtime verification that the platform satisfies its functional requirements
(FR-1..FR-10). Each script exercises one requirement through the public API
surface (gateway endpoints, Langfuse SDK) and produces a structured JSON
record. The orchestrator aggregates them into a single `summary.json`.

The directory `results/final/` holds the run that produced the verification
table in the thesis — you can inspect those JSONs directly without rerunning
the suite.

## Layout

```
functional_validation/
├── bootstrap.py                          # one-shot platform pre-config (idempotent)
├── run_all.py                            # orchestrator
├── common/                               # config, recorder, gateway/SDK clients
├── gateway/
│   ├── fr_unified_model_api.py           # FR-1
│   ├── fr_rate_limiting.py               # FR-2
│   └── fr_budget_enforcement.py          # FR-3
├── security_governance_audit/
│   ├── fr_virtual_key_access_control.py  # FR-4
│   ├── fr_gateway_audit_logging.py       # FR-5
│   └── fr_guardrails.py                  # FR-6
├── llm_application_observability/
│   ├── fr_application_tracing.py         # FR-7
│   ├── fr_prompt_management.py           # FR-8
│   ├── fr_datasets.py                    # FR-9
│   └── fr_evaluations.py                 # FR-10
└── results/
    └── final/                            # canonical run included with this archive
        ├── summary.json
        └── fr_*.json                     # one per script
```

## Prerequisites

1. **Platform running.** From the repo root:
   ```bash
   docker compose up -d
   ```
   Wait until `http://localhost:4000/health/liveliness` and
   `http://localhost:3000` both respond.

2. **Validation dependencies installed.**
   ```bash
   uv sync --extra validation
   ```

3. **A `.env` file with provider keys.** Copy `.env.example` → `.env` and
   fill in:
   - `OPENAI_API_KEY` — **required**; used to register the `cloud-openai` test model.
   - `ANTHROPIC_API_KEY` — **required**; used to register the `cloud-anthropic` test model.
   - `LOCAL_BASE_URL`, `LOCAL_PROVIDER`, `LOCAL_MODEL` — *optional*; only set
     when you have a locally-served model (Ollama or LM Studio) and want
     FR-1/2/4/5 to exercise the genuinely-local path. **The URL must be
     reachable from inside the LiteLLM container** — use
     `http://host.docker.internal:11434` (Ollama) or
     `http://host.docker.internal:1234/v1` (LM Studio), not `localhost`.

   Without `OPENAI_API_KEY` and `ANTHROPIC_API_KEY` the bootstrap step
   refuses to run — there is no fully-local fallback for cloud-provider
   validation (FR-1 specifically tests provider switching).

4. **Bootstrap the platform.**
   ```bash
   uv run fr-bootstrap
   ```
   Idempotently registers the test models and runs a tiny smoke completion
   against each. Also confirms the `pii-redactor` guardrail (declared in
   `litellm-config.yaml`) is loaded.

## Running

```bash
uv run fr-validate                            # full suite
uv run fr-validate --only gateway.fr_rate_limiting    # one script
uv run fr-validate --skip llm_application_observability.fr_evaluations
uv run fr-validate --output-dir results/manual-2026-05-18
```

Exits 0 only if every script passes; otherwise exits 1.

Results land under `results/<utc-timestamp>/` (or `--output-dir`); the
default is gitignored.

## Inspecting results

`summary.json` — counts, per-script status, durations, captured environment
(Python, SDK, gateway versions).

`fr_<name>.json` — per-script `ValidationResult`:
- `requirement_id`, `requirement_description` — the FR being verified
- `passed` — overall pass/fail
- `assertions[]` — one record per individual check (`description`,
  `expected`, `actual`, `passed`)
- `evidence` — raw data captured during the run
- `error` — Python traceback if the script crashed

## Adding a new script

The runner uses a small `Recorder` + `@requirement` pattern (see
`common/runner.py`). Each FR script looks like:

```python
from ..common.runner import Recorder, requirement

@requirement("FR-N", "Human-readable description.")
def run(rec: Recorder) -> None:
    key = ll.create_virtual_key(...)
    rec.on_cleanup(lambda: ll.delete_virtual_key(key=key["key"]))

    resp = client.chat.completions.create(...)

    rec.check(
        "Description of the assertion",
        expected="...",
        actual=f"...",
        passed=<bool>,
    )
    rec.record("evidence_key", value)

if __name__ == "__main__":
    sys.exit(run.standalone_main())
```

The decorator handles timing, exception capture, cleanup ordering, and
`ValidationResult` construction. The orchestrator picks up `fr_*.py` files
automatically via glob — no registration step.

## Troubleshooting

| Symptom | Likely cause |
|---|---|
| `LiteLLM is not reachable at http://localhost:4000` | Platform not running — `docker compose up -d` |
| `OPENAI_API_KEY is not set` / `ANTHROPIC_API_KEY is not set` | Missing in `.env`; both are required for bootstrap |
| FR-6 prints `pii-redactor: NOT loaded` | `litellm-config.yaml` changed; `docker compose restart litellm` |
| FR-2 succeeds with `successes > RPM` | Rate limiting disabled, or another validation run interleaved with this one |
| FR-3 never gets rejected | Budget too high or model too cheap — lower `MAX_BUDGET_USD` in the script |
| FR-7 trace not found within 20 s | Langfuse worker slow — `docker compose logs langfuse-worker` |
| FR-7 / FR-10 fail with auth error | `VALIDATION_LANGFUSE_*` keys don't match the project keys baked into `docker-compose.yml` |
| Local model unreachable from LiteLLM | `LOCAL_BASE_URL` set to `localhost` instead of `host.docker.internal` |

## Cleanup

Every script deletes the virtual keys it creates in a `finally` block.
Langfuse prompts / datasets / traces are named with `fr-validation-` prefix
so they can be filtered in the UI — they're not auto-deleted (the SDK does
not expose deletion for these resources). Use a dedicated project for the
validation suite if you want a clean slate.
