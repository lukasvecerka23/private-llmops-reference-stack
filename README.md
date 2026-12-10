# LLMOps Platform

**A self-hosted LLMOps reference stack: one OpenAI-compatible gateway in front
of your own GPUs and cloud APIs, with access control, budgets, guardrails,
tracing and metrics on every call.**

Source code, data and results for the master's thesis
[*Automation of the Private LLM Environment and Implementation of the LLMOps Concept*](https://theses.cz/id/nam5k0/)
(Lukáš Večerka, Masaryk University, Faculty of Informatics, 2026).

[![Thesis](https://img.shields.io/badge/thesis-theses.cz-blue)](https://theses.cz/id/nam5k0/)
[![License: MIT](https://img.shields.io/badge/license-MIT-green)](LICENSE)
![Python 3.12](https://img.shields.io/badge/python-3.12-blue)
![Docker Compose](https://img.shields.io/badge/deploy-docker%20compose-2496ED)

![Platform architecture](docs/img/architecture.png)

## Why

Organisations want LLMs without sending every prompt to a vendor, and without
losing control of who uses which model, what it costs and whether the answers
are any good. This repository assembles that environment from mature
open-source parts and measures it:

- **[LiteLLM](https://github.com/BerriAI/litellm)**: one gateway for local and cloud models, with virtual keys, budgets, rate limits, guardrails and an audit log
- **[Langfuse](https://github.com/langfuse/langfuse)**: application tracing, prompt management, datasets and evaluations
- **[GPUStack](https://github.com/gpustack/gpustack)** + **vLLM**: serving open-weight models on your own GPUs
- **Prometheus + Grafana**: operational metrics, with four provisioned dashboards
- **[Open WebUI](https://github.com/open-webui/open-webui)**: chat interface for end users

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
GPU's KV-cache budget, not the platform: GPU power stays around a third of TDP,
the gateway and observability stack keep working normally under saturation, and
**LiteLLM adds only 3 ms at p50** (12.8 ms p95) to each request.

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

## Use it in your company

The stack is modular, so you don't have to adopt all of it at once. A path that
works for most teams:

1. **Start with the gateway.** Run LiteLLM + PostgreSQL in front of the cloud
   APIs you already pay for. Applications switch to one OpenAI-compatible
   endpoint and get virtual keys instead of provider keys. You immediately gain
   per-team budgets, rate limits, model allow-lists and a complete audit log of
   who sent what.
2. **Give application teams observability.** Add Langfuse. Teams trace their
   chains and agents, version prompts outside the code, and run evaluations on
   datasets before shipping a prompt or model change.
3. **Bring models in-house where it matters.** When data must not leave your
   infrastructure, add GPUStack on your own GPUs (or an EU GPU cloud) and
   register the local model in the gateway. Applications don't change; only the
   model name does.
4. **Size it with your own traffic.** Re-run the [benchmark](benchmarking/README.md)
   with your model and, ideally, a trace of your own request lengths, to find
   the concurrency your hardware sustains and your real cost per million tokens.

Before production, at minimum: rotate every default secret
([`.env.example`](.env.example), section 4), put the services behind a TLS
reverse proxy, connect your identity provider where each tool supports it, back up PostgreSQL, ClickHouse and
MinIO, and alert on the Grafana dashboards. Docker Compose runs on a single
host; for high availability, move the same components to Kubernetes.

## Quick start

Requires Docker with Docker Compose. Every port binds to `127.0.0.1` only.

```bash
docker compose up -d                                        # platform (start first)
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

These defaults are for local development only. Add models in the LiteLLM UI
(`store_model_in_db` is on) or in `litellm-config.yaml`, then point any OpenAI
SDK at `http://localhost:4000`. [`examples/`](examples/) shows each
integration pattern: gateway calls, model switching, tracing, prompt
management, evaluations and the PII guardrail.

## Reproducing the results

Python tooling uses [`uv`](https://docs.astral.sh/uv/) and Python 3.12.

**Functional validation** (needs the platform running plus OpenAI and Anthropic API keys):

```bash
cp .env.example .env                 # fill in OPENAI_API_KEY + ANTHROPIC_API_KEY
uv sync --extra validation
uv run fr-bootstrap                  # registers the test models in LiteLLM
uv run fr-validate                   # FR-1..FR-10 → functional_validation/results/<timestamp>/
```

Details: [`functional_validation/README.md`](functional_validation/README.md).

**Benchmark analysis** (no GPU or running platform needed; reads the committed results):

```bash
uv sync
uv run jupyter lab benchmarking/     # analysis.ipynb
```

`analyze_dataset.ipynb` (workload characterization) also needs the traces:
`benchmarking/download_dataset.sh` downloads them from the upstream repository
(~310 MB), checks the SHA-256 and rebuilds the merged files byte-for-byte.

**Re-running the benchmark** needs a GPU host and a model behind LiteLLM. See
[`benchmarking/README.md`](benchmarking/README.md).

## Repository layout

| Path | Contents |
|---|---|
| `docker-compose.yml` | Platform: LiteLLM, Langfuse, GPUStack, PostgreSQL, ClickHouse, Redis, MinIO |
| `docker-compose.observability.yml` | Prometheus + Grafana; joins the platform network |
| `docker-compose.applications.yml` | Open WebUI; joins the platform network |
| `litellm-config.yaml` | Gateway settings, Prometheus metric groups, PII guardrail |
| `prometheus.yml` | Scrape config for LiteLLM and GPUStack (server + per-model-instance workers) |
| `grafana/` | Provisioned dashboards: platform overview, LiteLLM, GPUStack inference, GPUStack workers |
| `init-db.sql` | Creates the `langfuse` and `litellm` databases on first PostgreSQL boot |
| `functional_validation/` | FR-1..FR-10 verification suite; canonical run in `results/final/` |
| `examples/` | Minimal scripts showing how applications use the platform |
| `benchmarking/` | AIPerf sweep, dataset download script, raw results, analysis notebooks |
| `docs/img/` | Architecture diagram, benchmark charts and screenshots used in this README |

## Deploying to production

Every default in the compose files is declared as `${VAR:-default}`, so any
value can be overridden in `.env` without editing YAML.

```bash
cp .env.example .env
# Uncomment and rotate every secret in section 4 (openssl rand -hex 32).
# Set NEXTAUTH_URL to the public Langfuse URL.
```

If you change `LITELLM_MASTER_KEY` or the `LANGFUSE_INIT_PROJECT_*_KEY` values,
update the `VALIDATION_*` lines in section 2 to match.

For a reverse proxy, attach it to the shared network
(`docker network connect llmops-net <your-reverse-proxy>`) and forward by
container name:

| Subdomain (example) | Internal target |
|---|---|
| `langfuse.example.com` | `langfuse-web:3000` |
| `litellm.example.com` | `litellm:4000` |
| `chat.example.com` | `open-webui:8080` |
| `gpustack.example.com` | `gpustack:80` |
| `grafana.example.com` | `grafana:3000` |

To give GPUStack GPUs on Linux, uncomment the `deploy.resources` block in
`docker-compose.yml` (requires the NVIDIA Container Toolkit).

## Limitations

- **One configuration, one run per level.** Performance and cost numbers come
  from a single 4× H100 node, one model, one workload mix and one run per
  concurrency level. They show the method more than a universal result.
- **Load generator not co-located with the GPUs.** The benchmark ran over a
  Tailscale tunnel (33.8 ms p50 round trip), which inflates time to first token
  at low concurrency. Details in [`benchmarking/README.md`](benchmarking/README.md).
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
