#!/usr/bin/env bash
# Download the Bailian (Alibaba Qwen) usage traces used by the benchmark and
# rebuild the two merged files that run_sweep.sh / analyze_dataset.ipynb read.
#
# Source: https://github.com/alibaba-edu/qwen-bailian-usagetraces-anon
#         (Apache License 2.0 — see dataset/README.md for attribution)
#
# The upstream files are pinned to a specific commit and verified by SHA-256,
# so the rebuilt dataset is byte-identical to the one used in the thesis.
#
# Usage:
#   ./download_dataset.sh            # download + rebuild into ./dataset/
#   DATASET_DIR=/some/path ./download_dataset.sh
#
# Requires: curl, python3 (stdlib only), sha256sum or shasum.

set -euo pipefail

cd "$(dirname "$0")"
DATASET_DIR="${DATASET_DIR:-dataset}"

UPSTREAM_REPO="alibaba-edu/qwen-bailian-usagetraces-anon"
UPSTREAM_COMMIT="5f7439c51ec248a0c585f7d90a41a6f57773b912"
BASE_URL="https://media.githubusercontent.com/media/${UPSTREAM_REPO}/${UPSTREAM_COMMIT}"

# file → expected sha256 (upstream Git LFS object ids)
UPSTREAM_FILES=(
    "qwen_coder_blksz_16.jsonl 3d74974cebb7bccb69b1ca6ea210a44d9a3033443c0271ed015327284dea1aff"
    "qwen_thinking_blksz_16.jsonl 41ac36d9d1b54d084eeb6b05e9d142ba9d02f8bf79cfc9fff418d8ab7cdee906"
    "qwen_traceA_blksz_16.jsonl 07cedc9ed8aff301994ac68ed4aede8123b7603673575eeba9dd677de663db17"
    "qwen_traceB_blksz_16.jsonl 68e3f98e2d601d60d0abf4b89bc8a3654372abab7b1cde6373a13d0054379d59"
)
MERGED_SHA="6fb5bb42d809e2cbead1898cc899515a4c53ee4f31ac67188b9b9c3cc994deb0"
MERGED_NO_TS_SHA="37f94573121fdb6ea929ca364d6082aa6cf44526eccc92f7cdcbd65c8081786b"

if command -v sha256sum >/dev/null 2>&1; then
    sha256() { sha256sum "$1" | awk '{print $1}'; }
else
    sha256() { shasum -a 256 "$1" | awk '{print $1}'; }
fi

verify() {
    local file="$1" expected="$2" actual
    actual="$(sha256 "${file}")"
    if [[ "${actual}" != "${expected}" ]]; then
        echo "ERROR: checksum mismatch for ${file}" >&2
        echo "       expected ${expected}" >&2
        echo "       got      ${actual}" >&2
        return 1
    fi
}

mkdir -p "${DATASET_DIR}"

# ---- 1. Upstream sub-traces (~310 MB) ---------------------------------------
for entry in "${UPSTREAM_FILES[@]}"; do
    read -r name sha <<<"${entry}"
    path="${DATASET_DIR}/${name}"
    if [[ -f "${path}" ]] && verify "${path}" "${sha}" 2>/dev/null; then
        echo "✓ ${name} (already present)"
        continue
    fi
    echo "↓ ${name}"
    curl -fL --retry 3 --progress-bar -o "${path}.part" "${BASE_URL}/${name}"
    verify "${path}.part" "${sha}"
    mv "${path}.part" "${path}"
done

# ---- 2. Merged trace: plain concatenation in alphabetical order --------------
merged="${DATASET_DIR}/qwen_all.jsonl"
echo "⚙ building qwen_all.jsonl"
cat "${DATASET_DIR}/qwen_coder_blksz_16.jsonl" \
    "${DATASET_DIR}/qwen_thinking_blksz_16.jsonl" \
    "${DATASET_DIR}/qwen_traceA_blksz_16.jsonl" \
    "${DATASET_DIR}/qwen_traceB_blksz_16.jsonl" > "${merged}"
verify "${merged}" "${MERGED_SHA}"

# ---- 3. AIPerf input: drop `timestamp` and `type`, compact JSON ---------------
# Without `timestamp`, AIPerf's mooncake_trace loader does not switch to
# fixed-schedule replay, so --concurrency / --arrival-pattern apply instead.
merged_no_ts="${DATASET_DIR}/qwen_all_no_ts.jsonl"
echo "⚙ building qwen_all_no_ts.jsonl"
python3 - "${merged}" "${merged_no_ts}" <<'PY'
import json, sys
src, dst = sys.argv[1], sys.argv[2]
with open(src) as fin, open(dst, "w") as fout:
    for line in fin:
        rec = json.loads(line)
        rec.pop("timestamp", None)
        rec.pop("type", None)
        fout.write(json.dumps(rec, separators=(",", ":")) + "\n")
PY
verify "${merged_no_ts}" "${MERGED_NO_TS_SHA}"

echo
echo "Done — dataset in ${DATASET_DIR}/ matches the thesis run byte-for-byte."
