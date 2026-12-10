# Benchmarking

A concurrency sweep of the platform under a realistic production workload,
plus the analysis that turns the raw sweep results into the figures and
tables used in the thesis.

## Layout

| Path | Contents |
|---|---|
| `dataset/` | Bailian (Alibaba Qwen) production usage trace — four sub-traces (chat / API / coding / thinking) plus the merged files. Not committed; fetch with `download_dataset.sh` (~310 MB download, ~890 MB on disk). See [`dataset/README.md`](dataset/README.md) for license and citation. |
| `download_dataset.sh` | Downloads the upstream traces (pinned commit, SHA-256 verified) and rebuilds the merged files byte-for-byte. |
| `run_sweep.sh` | The AIPerf sweep driver. Eight concurrency levels, ~110 min total against the reference hardware. |
| `register_model.sh` | Helper that registers a model in LiteLLM and mints a virtual key. |
| `results/` | Raw artifacts from the reference sweep. Inputs to the analysis notebook. |
| `analyze_dataset.ipynb` | Characterization of the Bailian trace (lengths, distributions, multi-turn structure). |
| `analysis.ipynb` | Performance, GPU telemetry, and cost analysis on top of `results/`. |

## Reference architecture

The published `results/` were collected against this configuration:

| | |
|---|---|
| Hardware | 4× NVIDIA H100 80 GB HBM3 with NVLink on a single node (Scaleway, $11.61/h), 64 CPU cores, 472 GiB RAM |
| Model | [MiniMax M2.5](https://huggingface.co/MiniMaxAI/MiniMax-M2.5) (229 B total / 10 B active MoE, native FP8) |
| Serving | GPUStack v2.1.0 worker → vLLM 0.16.0, one replica, tensor parallel 4 (all four GPUs) |
| Gateway | LiteLLM v1.82.0-stable.patch5, response cache off |
| Platform host + load generator | MacBook M5 Pro (48 GB, OrbStack with 16 GB for containers) running the compose stack and AIPerf; reaches the GPU server over Tailscale |
| Observability | Prometheus + Grafana (platform metrics), DCGM exporter on the GPU host (sampled by AIPerf) |

vLLM backend parameters, set in GPUStack's advanced deployment settings
(everything else is the vLLM default):

```text
--max-model-len=160000          # the only performance-relevant change from defaults
--reasoning-parser=minimax_m2_append_think
--tool-call-parser=minimax_m2
--enable-auto-tool-choice
--trust-remote-code
--enable-expert-parallel
```

The GPU worker was registered with the `docker run` command GPUStack generates
under *Workers → Add worker* (`gpustack/gpustack:v2.1.0`, `--runtime nvidia`,
`--network=host`); see Listing 5.1 of the thesis.

**Network latency in the numbers.** The load generator was not co-located with
the GPUs. The Tailscale round trip was 33.8 ms at p50 and 110.7 ms at p99
(1,000 ICMP probes). It adds directly to TTFT (~30% of p50 TTFT at c = 1, under
2% at c = 40) but not to inter-token latency. A co-located deployment would see
TTFT lower by roughly that amount. LiteLLM's own overhead was 3 ms p50 /
12.8 ms p95 / 28.6 ms p99 across c = 25–40.

**One run per concurrency level.** Each level was measured once (10 minutes
after a 1-minute warmup), so the knee at c = 25 is the observed point for this
setup, not a confidence interval. Above c ≈ 50 the KV cache was exhausted and
the backend returned out-of-memory errors, so the sweep stops at c = 40.

The methodology is hardware-agnostic — any LiteLLM endpoint with a
registered model works.

## Workload

Prompts are sampled from the Bailian usage trace (Alibaba Qwen platform,
anonymized — <https://github.com/alibaba-edu/qwen-bailian-usagetraces-anon>,
Apache-2.0, Wang et al., USENIX ATC '25),
covering four production workload archetypes:

| Trace file | Archetype |
|---|---|
| `qwen_traceA_blksz_16.jsonl` | To-C — chat-style interactive |
| `qwen_traceB_blksz_16.jsonl` | To-B — API-driven task automation |
| `qwen_coder_blksz_16.jsonl`  | Code generation |
| `qwen_thinking_blksz_16.jsonl` | Reasoning-intensive (long outputs) |

The four sub-traces are merged into a single combined dataset that AIPerf
samples with `--dataset-sampling-strategy shuffle`. Concurrency levels:
1, 2, 5, 10, 20, 25, 30, 40. Poisson arrival, seed 42, 60 s warmup +
600 s measurement + 60 s grace per level.

## Reproducing the analysis (no GPU needed)

Neither notebook needs the GPU host or the platform stack to be running.
`analysis.ipynb` reads only the checked-in `results/` directory;
`analyze_dataset.ipynb` needs the traces downloaded first.

```bash
uv sync
./download_dataset.sh            # only for analyze_dataset.ipynb
uv run jupyter lab               # open analyze_dataset.ipynb or analysis.ipynb
```

## Running the sweep against your own deployment

The sweep talks to any OpenAI-compatible chat endpoint reachable from the
machine running `aiperf`. How you provision the GPU host, register the
model, and expose the gateway is up to you — the procedure below assumes
those pieces are already in place.

### Prerequisites

0. **The workload traces**: run `./download_dataset.sh` once.

1. **A LiteLLM proxy reachable from this host**, with a model registered and
   a virtual key in hand. The platform compose in this repo provides one at
   `http://localhost:4000` — see the root [README](../README.md) for setup.
   Any other LiteLLM deployment works equally well; export `LITELLM_URL` to
   point at it.

2. **A model deployed behind LiteLLM.** The reference sweep uses MiniMax M2.5
   served through GPUStack + vLLM, but the harness is model-agnostic — set
   `MODEL` and `TOKENIZER` env vars to use a different one. `register_model.sh`
   shows how to register a GPUStack-hosted OpenAI-compatible endpoint
   through the LiteLLM admin API; equivalent steps via the LiteLLM UI work
   too.

3. **(Optional) A DCGM exporter on the GPU host**, reachable from this host
   on `:9400/metrics`. AIPerf scrapes it through `--gpu-telemetry $DCGM_URL`
   to correlate GPU power / utilization / temperature with each run. Unset
   `DCGM_URL` if you don't have one — the sweep will still produce all
   non-GPU metrics.

4. **`aiperf` installed.**
   ```bash
   uv venv --python 3.12 && source .venv/bin/activate
   uv pip install aiperf
   ```

### Running

```bash
export LITELLM_URL=http://localhost:4000      # or wherever your gateway is
export LITELLM_API_KEY=<virtual-key>
export DCGM_URL=http://gpu-server:9400/metrics  # optional

./run_sweep.sh --test                          # smoke test, c=1, ~3 min, output to results/test/
./run_sweep.sh                                 # full sweep, ~110 min on reference hw
./run_sweep.sh 25 30                           # re-run only c=25 and c=30
```

Edit `MODEL` and `TOKENIZER` near the top of `run_sweep.sh` if you're
benchmarking something other than MiniMax M2.5. Concurrency levels and the
warmup / measurement / grace / cooldown durations live in the same block.

### Output

Each `results/conc_<c>/` directory contains:

| File | What |
|---|---|
| `profile_export_aiperf.json` | Aggregated metrics (avg, p50, p90, p99) — primary analysis input |
| `profile_export.csv` | Same data, tabular |
| `profile_export.jsonl` | Per-request records — used for slice / distribution analysis |
| `gpu_telemetry_export.jsonl` | DCGM samples correlated with the run window (only when `DCGM_URL` was set) |

`analysis.ipynb` expects this layout — point its `RESULTS_DIR` at any
directory that follows it.
