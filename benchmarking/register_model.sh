#!/bin/bash
# Register MiniMax M2.5 in LiteLLM and mint a virtual key for the sweep.
# Idempotency note: re-running creates duplicate model entries / keys in
# LiteLLM. Delete prior entries from the UI if you re-run.
#
# Usage:
#   export LITELLM_MASTER_KEY=<from project .env>   # required
#   ./register_model.sh

set -euo pipefail

MASTER_KEY="${LITELLM_MASTER_KEY:?LITELLM_MASTER_KEY must be set (see project .env)}"
LITELLM_URL="${LITELLM_URL:-http://localhost:4000}"

# How LiteLLM (running inside the compose network) reaches GPUStack. The
# `gpustack` hostname resolves via Docker DNS on the shared `llmops-net`.
GPUSTACK_URL="${GPUSTACK_URL:-http://gpustack:80/v1}"

# The model id GPUStack exposes at /v1/models. Verify with:
#   curl http://localhost:8080/v1/models | jq '.data[].id'
GPUSTACK_MODEL_NAME="${GPUSTACK_MODEL_NAME:-MiniMaxAI/MiniMax-M2.5}"

# Public name aiperf requests (must match `MODEL` in run_sweep.sh).
PUBLIC_NAME="${PUBLIC_NAME:-local/minimax-m2.5}"

KEY_ALIAS="${KEY_ALIAS:-benchmarking-sweep}"

echo "→ Registering '${PUBLIC_NAME}' in LiteLLM at ${LITELLM_URL}"
# extra_body.ignore_eos=true is for benchmarking only — it tells vLLM to keep
# generating until max_tokens instead of stopping at EOS, so per-request decode
# work matches the trace's output_length distribution. Remove for production.
curl -fsS -X POST "${LITELLM_URL}/model/new" \
    -H "Authorization: Bearer ${MASTER_KEY}" \
    -H "Content-Type: application/json" \
    -d "{
        \"model_name\": \"${PUBLIC_NAME}\",
        \"litellm_params\": {
            \"model\": \"openai/${GPUSTACK_MODEL_NAME}\",
            \"api_base\": \"${GPUSTACK_URL}\",
            \"api_key\": \"dummy\",
            \"extra_body\": {\"ignore_eos\": true}
        }
    }" | jq .

echo
echo "→ Generating virtual key (alias=${KEY_ALIAS})"
RESPONSE=$(curl -fsS -X POST "${LITELLM_URL}/key/generate" \
    -H "Authorization: Bearer ${MASTER_KEY}" \
    -H "Content-Type: application/json" \
    -d "{
        \"models\": [\"${PUBLIC_NAME}\"],
        \"key_alias\": \"${KEY_ALIAS}\"
    }")

KEY=$(echo "${RESPONSE}" | jq -r .key)
echo "${RESPONSE}" | jq .

echo
echo "✓ Done. Export this for the sweep:"
echo
echo "  export LITELLM_API_KEY=${KEY}"
