# Private LLMOps Reference Stack

**A reference architecture for running LLMs on your own infrastructure, and a
working, benchmarked implementation of it.** Model serving, an API gateway and
observability under one operator-owned stack, built from open-source parts
(LiteLLM, Langfuse, GPUStack) and validated on 4× H100.

Research companion to the master's thesis
[*Automation of the Private LLM Environment and Implementation of the LLMOps Concept*](https://theses.cz/id/nam5k0/)
(Lukáš Večerka, Masaryk University, Faculty of Informatics, 2026).

[![Thesis](https://img.shields.io/badge/thesis-theses.cz-blue)](https://theses.cz/id/nam5k0/)
[![License: MIT](https://img.shields.io/badge/license-MIT-green)](LICENSE)
![Python 3.12](https://img.shields.io/badge/python-3.12-blue)
![Docker Compose](https://img.shields.io/badge/runs%20on-docker%20compose-2496ED)

![Architecture of the reference stack](docs/img/architecture.png)

## Why this exists

Organisations that want to run LLMs privately can find the pieces, but not the whole:

- **Research stops at concepts.** LLMOps literature defines the lifecycle, but
  the work surveyed in the thesis offers no concrete reference architecture for
  private deployment, and none validated on real hardware with realistic workloads.
- **Open-source tools cover single layers.** Langfuse, Opik or Agenta handle
  tracing, prompts and evaluation. The most integrated open combinations
  (Langfuse + LiteLLM, MLflow GenAI) add a gateway, but still assume someone
  else runs the models.
- **Nobody covers the GPUs.** None of the self-hostable LLMOps platforms surveyed
  includes model serving or GPU management, which is exactly the part private
  deployment needs.

This repository closes those gaps with a tool-agnostic architecture of three
blocks (model serving, API gateway, observability) under one operator-owned
stack, and a concrete implementation that was:

- **verified** against 10 functional requirements (42/42 assertions pass),
- **benchmarked** with a production workload trace on 4× H100 serving a 229B-parameter model,
- **costed** against commercial APIs,
- **piloted** in an internal AI research lab.

## What's inside

**In this repository**

| | What | Where |
|---|---|---|
| 🧱 | **Runnable stack**: [LiteLLM](https://github.com/BerriAI/litellm) gateway, [Langfuse](https://github.com/langfuse/langfuse) observability, [GPUStack](https://github.com/gpustack/gpustack) + vLLM model serving, [Open WebUI](https://github.com/open-webui/open-webui) chat, with PostgreSQL, ClickHouse, Redis and MinIO. Pinned versions, one command to start | [`docker-compose*.yml`](docker-compose.yml), [`litellm-config.yaml`](litellm-config.yaml) |
| 📊 | **4 Grafana dashboards**: platform overview, LiteLLM gateway, GPUStack inference, GPUStack workers & GPUs. Import the JSON into your own Grafana and pick your Prometheus data source | [`grafana/dashboards/`](grafana/dashboards/), [`prometheus.yml`](prometheus.yml) |
| 🧑‍💻 | **8 integration examples**: gateway calls, switching providers, chat and workflow tracing, linking gateway logs to traces, prompt management, dataset evaluation, PII guardrail | [`examples/`](examples/) |
| ✅ | **Functional validation suite**: 10 requirements, 42 assertions, run against the live stack; the thesis run is committed | [`functional_validation/`](functional_validation/) |
| ⚡ | **Benchmark harness and data**: AIPerf concurrency sweep on a production workload trace, raw results for 8 concurrency levels, GPU telemetry | [`benchmarking/`](benchmarking/) |
| 💰 | **Performance and cost analysis**: throughput, latency, GPU utilization, cost per million tokens, break-even against API providers | [`benchmarking/analysis.ipynb`](benchmarking/analysis.ipynb) |

**In the [thesis](https://theses.cz/id/nam5k0/) (PDF, 94 pages)**

- Why organisations deploy LLMs privately, and the open-weight models available as of February 2026
- LLMOps defined against MLOps and DevOps, and three gaps in existing self-hostable platforms
- A tool-agnostic reference architecture (serving, gateway, observability) with 4 design constraints, 10 functional, 4 non-functional and 7 operational requirements
- Tool selection with a catalog of surveyed LLMOps platforms and tools, and a survey of EU GPU providers
- Implementation walkthrough, evaluation, limitations and recommendations

## Key results

### All ten functional requirements verified at runtime (42/42 assertions)

| | Requirement | Result |
|---|---|---|
| FR-1 | Unified API for local and cloud models, switching within one client session | ✅ 4/4 |
| FR-2 | Rate limits enforced by the gateway | ✅ 4/4 |
| FR-3 | Budget limits enforced by the gateway | ✅ 3/3 |
| FR-4 | Per-key model access restrictions | ✅ 4/4 |
| FR-5 | Complete, attributed audit log (every request has a record) | ✅ 4/4 |
| FR-6 | Guardrails block content matching their rules (PII) | ✅ 3/3 |
| FR-7 | Hierarchical application traces with metadata | ✅ 10/10 |
| FR-8 | Versioned prompt management | ✅ 4/4 |
| FR-9 | Dataset management | ✅ 3/3 |
| FR-10 | Evaluation runs with scores and aggregated results | ✅ 3/3 |

Raw results: [`functional_validation/results/final/`](functional_validation/results/final/).

### Performance under a production workload

A 229B-parameter MoE model (**MiniMax M2.5**, 10B active) on **one node with
4× H100 80 GB** (vLLM, tensor parallel 4), driven through the full gateway path
by [AIPerf](https://github.com/ai-dynamo/aiperf) replaying request lengths from
Alibaba's [Bailian production trace](https://github.com/alibaba-edu/qwen-bailian-usagetraces-anon).
Eight concurrency levels, 10 minutes each.

| Concurrency | Total throughput | Output throughput | TTFT p50 | TTFT p99 | Inter-token p50 |
|---:|---:|---:|---:|---:|---:|
| 1 | 832 tok/s | 113 tok/s | 115 ms | 475 ms | 8.5 ms |
| 10 | 3,697 tok/s | 522 tok/s | 132 ms | 599 ms | 17.2 ms |
| 20 | 5,433 tok/s | 758 tok/s | 136 ms | 718 ms | 21.7 ms |
| **25** | **5,961 tok/s** | **867 tok/s** | **165 ms** | 6,654 ms | 24.4 ms |
| 40 | 6,376 tok/s | 921 tok/s | 1,882 ms | 31,515 ms | 27.5 ms |

Throughput levels off at about **25 concurrent requests**. The limit is the
GPU's KV-cache budget, not the stack: GPU power stays around a third of TDP,
the gateway and observability components keep working normally under
saturation, and **LiteLLM adds only 3 ms at p50** (12.8 ms p95) to each request.

![Throughput vs concurrency](docs/img/throughput.png)

<details>
<summary>Latency percentiles</summary>

![Latency vs concurrency](docs/img/latency.png)

</details>

### What it costs

At the saturation knee (c = 25) on a $11.61/h 4× H100 server, self-hosting
costs **$0.54 per million tokens** (blended, for this workload's ~85% input /
15% output mix).

![Blended cost per million tokens](docs/img/cost-comparison.png)

- **Cheaper than frontier APIs**: 2.9× below Claude Haiku 4.5 and 8.8× below
  Claude Sonnet 4.6 for the same token mix. Break-even against Sonnet needs
  only ~11% average utilization of the server (34% against Haiku).
- **Not cheaper than the same open model on a hosted API**: OpenRouter serves
  MiniMax M2.5 at about $0.30/Mtok. For an open-weight model, the case for
  self-hosting is data control and governance, not price.

Prices as of April 2026. Full analysis: [`benchmarking/analysis.ipynb`](benchmarking/analysis.ipynb).

### What you get to see

Every request is visible in two places: Langfuse shows what the application
did (traces, prompts, costs), Grafana shows how the gateway and GPUs behave.

![Grafana platform overview: gateway health, inference fleet, latency breakdown](docs/img/grafana-platform-overview.png)

<details>
<summary>Langfuse trace and Grafana GPU dashboard</summary>

![Langfuse: one workflow as a single trace with nested spans and per-step cost](docs/img/langfuse-trace.png)

![Grafana: GPUStack workers and GPUs during the benchmark](docs/img/grafana-gpu-workers.png)

</details>

The dashboards were built against **LiteLLM v1.82** and **GPUStack v2.1**
metrics; other versions may rename metrics, so some panels may need their
queries adjusted.

## Quick start

Requires Docker with Docker Compose. Every port binds to `127.0.0.1` only.

```bash
docker compose up -d                                        # core stack (start first)
docker compose -f docker-compose.observability.yml up -d    # Prometheus + Grafana (optional)
docker compose -f docker-compose.applications.yml up -d     # Open WebUI (optional)
```

| Service | URL | Default login |
|---|---|---|
| LiteLLM proxy + UI | <http://localhost:4000> | master key `sk-litellm-master-key` |
| Langfuse | <http://localhost:3000> | `admin@example.com` / `password` |
| Open WebUI | <http://localhost:8081> | none by default |
| GPUStack | <http://localhost:8080> | `admin` / `docker compose exec gpustack cat /var/lib/gpustack/initial_admin_password` |
| Grafana | <http://localhost:3001> | `admin` / `admin` |
| Prometheus | <http://localhost:9091> | |
| MinIO console | <http://localhost:9090> | `minio` / `miniosecret` |

The defaults are for local experiments; any of them can be overridden in a
`.env` file (see [`.env.example`](.env.example)). Add models in the LiteLLM UI
(`store_model_in_db` is on) or in `litellm-config.yaml`, then point any OpenAI
SDK at `http://localhost:4000` and try the [`examples/`](examples/).

## Reproducing the results

Python tooling uses [`uv`](https://docs.astral.sh/uv/) and Python 3.12.

**Functional validation** (needs the stack running plus OpenAI and Anthropic API keys):

```bash
cp .env.example .env                 # fill in OPENAI_API_KEY + ANTHROPIC_API_KEY
uv sync --extra validation
uv run fr-bootstrap                  # registers the test models in LiteLLM
uv run fr-validate                   # FR-1..FR-10 → functional_validation/results/<timestamp>/
```

Details: [`functional_validation/README.md`](functional_validation/README.md).

**Benchmark analysis** (no GPU or running stack needed; reads the committed results):

```bash
uv sync
uv run jupyter lab benchmarking/     # analysis.ipynb
```

`analyze_dataset.ipynb` (workload characterization) also needs the traces:
`benchmarking/download_dataset.sh` downloads them from the upstream repository
(~310 MB), checks the SHA-256 and rebuilds the merged files byte-for-byte.

**Re-running the benchmark** needs a GPU host and a model behind LiteLLM. The
exact GPUStack and vLLM settings are in [`benchmarking/README.md`](benchmarking/README.md).

## Limitations

- **One configuration, one run per level.** Performance and cost numbers come
  from a single 4× H100 node, one model, one workload mix and one run per
  concurrency level. They show the method more than a universal result.
- **Load generator not co-located with the GPUs.** The benchmark ran over a
  Tailscale tunnel (33.8 ms p50 round trip), which inflates time to first token
  at low concurrency. Details in [`benchmarking/README.md`](benchmarking/README.md).
- **Single-host research setup.** Docker Compose on one machine, with dev
  defaults. It is a reference for evaluating the approach, not a hardened
  deployment.
- **MinIO image.** MinIO stopped publishing community Docker images in late
  2025; the compose file uses Chainguard's build (`cgr.dev/chainguard/minio`,
  as upstream Langfuse does), which is only available as `:latest`.

## Citation

```bibtex
@mastersthesis{Vecerka_Automation_of_the_2026,
  author  = {Lukáš Večerka},
  title   = {{Automation of the Private LLM Environment and Implementation of the LLMOps Concept}},
  school  = {Masaryk University, Faculty of Informatics},
  address = {Brno, Czech Republic},
  type    = {Master's thesis},
  year    = {2026},
  url     = {https://theses.cz/id/nam5k0/}
}
```

Machine-readable form: [`CITATION.cff`](CITATION.cff).

## License and acknowledgements

Code and configuration: MIT, see [`LICENSE`](LICENSE).

The benchmark workload comes from the Alibaba Bailian anonymized usage traces
(Apache-2.0, Wang et al., USENIX ATC '25). They are not redistributed here; see
[`benchmarking/dataset/README.md`](benchmarking/dataset/README.md).
