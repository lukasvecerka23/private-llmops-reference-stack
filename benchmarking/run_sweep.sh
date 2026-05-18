#!/bin/bash
# Concurrency sweep against the LLMOps platform reference architecture
# (4xH100, MiniMax M2.5 TP=4) using prompts sampled from the Bailian
# (Alibaba Qwen) production usage trace.
#
# Usage:
#   ./run_sweep.sh                  # full sweep, ~110 min total
#   ./run_sweep.sh --test           # smoke test: c=1 only, ~3 min total,
#                                   # output to results/test/
#   ./run_sweep.sh 50               # re-run only c=50 (full duration),
#                                   # overwriting results/conc_50/
#   ./run_sweep.sh 50 100 200       # re-run only c=50, c=100, c=200
#
# Trace handling:
#   The Bailian trace is loaded as `mooncake_trace` after stripping the
#   `timestamp` field (see ./dataset/qwen_all_no_ts.jsonl). This avoids the
#   auto-enabled fixed-schedule mode that `bailian_trace` triggers, while
#   still preserving:
#     - input_length / output_length distributions (per-row prompt synthesis)
#     - hash_ids prefix-cache sharing (with --prompt-input-tokens-block-size 16
#       to match the Bailian SipHash block size)
#   We lose the multi-turn structure (chat_id/parent_chat_id/turn) — each row
#   becomes a single-turn conversation. That is the price of using
#   --concurrency + --arrival-pattern poisson instead of replaying timestamps.
#
#   --dataset-sampling-strategy shuffle        random order without replacement,
#                                              re-shuffles after exhaustion
#
# Flags verified against `aiperf profile --help` (aiperf >=0.5.0, NVIDIA Inc.).

set -euo pipefail

TEST_MODE=false
SELECTED_CONCURRENCIES=()
if [[ "${1:-}" == "--test" || "${1:-}" == "-t" ]]; then
    TEST_MODE=true
elif (( $# > 0 )); then
    # Positional args = explicit concurrency levels to (re-)run.
    for arg in "$@"; do
        if ! [[ "${arg}" =~ ^[1-9][0-9]*$ ]]; then
            echo "ERROR: '${arg}' is not a positive integer" >&2
            echo "Usage: $0 [--test | <concurrency> [<concurrency>...]]" >&2
            exit 2
        fi
        SELECTED_CONCURRENCIES+=("${arg}")
    done
fi

# ---- Configuration ----------------------------------------------------------

MODEL="local/minimax-m2.5"
TOKENIZER="MiniMaxAI/MiniMax-M2.5"
URL="${LITELLM_URL:-http://localhost:4000}"
DCGM_URL="${DCGM_URL:-http://gpu-server:9400/metrics}"
RESULTS_DIR="${RESULTS_DIR:-results}"
TRACE_FILE="${TRACE_FILE:-./dataset/qwen_all_no_ts.jsonl}"
LITELLM_API_KEY="${LITELLM_API_KEY:-sk-litellm-master-key}"

AUTH_ARGS=()
if [[ -n "${LITELLM_API_KEY}" ]]; then
    AUTH_ARGS=(--api-key "${LITELLM_API_KEY}")
else
    echo "WARNING: LITELLM_API_KEY not set; running without authentication." >&2
    echo "         Export it before running: export LITELLM_API_KEY=<your-key>" >&2
fi

WARMUP_SECONDS=60
DURATION_SECONDS=600
GRACE_SECONDS=60
COOLDOWN_SECONDS=60
SLICE_SECONDS=60
RANDOM_SEED=42

CONCURRENCIES=(1 2 5 10 20 30 40)

if [[ "${TEST_MODE}" == "true" ]]; then
    echo "=== TEST MODE: c=1 only, shortened durations (~3 min total) ==="
    echo "    Output: ${RESULTS_DIR:-results}/test/"
    echo
    CONCURRENCIES=(1)
    WARMUP_SECONDS=30
    DURATION_SECONDS=120
    GRACE_SECONDS=15
    COOLDOWN_SECONDS=0
elif (( ${#SELECTED_CONCURRENCIES[@]} > 0 )); then
    echo "=== Re-run mode: ${SELECTED_CONCURRENCIES[*]} (full duration) ==="
    echo "    Output: ${RESULTS_DIR}/conc_<level>/  (will overwrite)"
    echo
    CONCURRENCIES=("${SELECTED_CONCURRENCIES[@]}")
fi

if [[ ! -f "${TRACE_FILE}" ]]; then
    echo "ERROR: trace file not found at ${TRACE_FILE}" >&2
    echo "See README for download/merge instructions." >&2
    exit 1
fi

mkdir -p "${RESULTS_DIR}"

# Track per-level outcomes so a transient aiperf failure on one concurrency
# doesn't blow up the whole sweep. Re-run failed levels manually afterwards.
SUCCEEDED=()
FAILED=()

run_one() {
    local conc="$1"
    local artifact_dir="$2"
    aiperf profile \
        --model "${MODEL}" \
        --tokenizer "${TOKENIZER}" \
        --endpoint-type chat \
        --url "${URL}" \
        "${AUTH_ARGS[@]}" \
        --streaming \
        --use-server-token-count \
        --input-file "${TRACE_FILE}" \
        --custom-dataset-type mooncake_trace \
        --prompt-input-tokens-block-size 16 \
        --dataset-sampling-strategy shuffle \
        --concurrency "${conc}" \
        --arrival-pattern poisson \
        --warmup-duration "${WARMUP_SECONDS}" \
        --benchmark-duration "${DURATION_SECONDS}" \
        --benchmark-grace-period "${GRACE_SECONDS}" \
        --slice-duration "${SLICE_SECONDS}" \
        --random-seed "${RANDOM_SEED}" \
        --export-level records \
        --gpu-telemetry "${DCGM_URL}" \
        --ui-type simple \
        --artifact-dir "${artifact_dir}"
}

# ---- Sweep ------------------------------------------------------------------

for CONC in "${CONCURRENCIES[@]}"; do
    if [[ "${TEST_MODE}" == "true" ]]; then
        ARTIFACT_DIR="${RESULTS_DIR}/test"
        echo "=== Test run: concurrency=${CONC} ==="
    else
        ARTIFACT_DIR="${RESULTS_DIR}/conc_${CONC}"
        echo "=== Sweep: concurrency=${CONC} ==="
    fi
    echo "    Warmup ${WARMUP_SECONDS}s, measure ${DURATION_SECONDS}s"

    # Allow one retry per concurrency. Disable -e locally so a non-zero exit
    # from aiperf doesn't kill the whole sweep — we track it and continue.
    set +e
    run_one "${CONC}" "${ARTIFACT_DIR}"
    rc=$?
    if (( rc != 0 )); then
        echo "    aiperf returned ${rc} for c=${CONC}, retrying once..." >&2
        sleep 30
        run_one "${CONC}" "${ARTIFACT_DIR}"
        rc=$?
    fi
    set -e

    if (( rc == 0 )); then
        SUCCEEDED+=("${CONC}")
        # aiperf materializes the synthesized dataset to inputs.json (~2.6 GB
        # per run). It's identical across concurrency levels and not needed
        # for analysis — the export files alone are sufficient. Drop it.
        rm -f "${ARTIFACT_DIR}/inputs.json"
    else
        FAILED+=("${CONC}")
        echo "    ✗ c=${CONC} failed twice (rc=${rc}); continuing sweep" >&2
    fi

    if (( COOLDOWN_SECONDS > 0 )); then
        echo "    Cooling down ${COOLDOWN_SECONDS}s..."
        sleep "${COOLDOWN_SECONDS}"
    fi
    echo
done

echo
echo "=== Sweep summary ==="
echo "    succeeded: ${SUCCEEDED[*]:-none}"
echo "    failed:    ${FAILED[*]:-none}"

if [[ "${TEST_MODE}" == "true" ]]; then
    echo "Test run complete. Results in ${RESULTS_DIR}/test/"
else
    echo "Sweep complete. Results in ${RESULTS_DIR}/"
fi
