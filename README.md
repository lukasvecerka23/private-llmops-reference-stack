# LLMOps Platform

Source archive accompanying the master's thesis *Automation of the Private
LLM Environment and Implementation of the LLMOps Concept* (Masaryk
University, Faculty of Informatics, 2026).

A self-hosted LLMOps reference stack combining **LiteLLM** (unified
LLM gateway), **Langfuse** (observability, prompt management, evaluations),
**GPUStack** (local model serving via vLLM), and **Open WebUI** (chat
interface), plus the analytical artifacts (functional validation suite +
performance and cost benchmark) used to evaluate it in the thesis.

## Repository layout

| Path | Contents |
|---|---|
| `docker-compose.yml` | Platform: LiteLLM, Langfuse, GPUStack, Postgres, ClickHouse, Redis, MinIO |
| `docker-compose.observability.yml` | Prometheus + Grafana, joins the platform network |
| `docker-compose.applications.yml` | Open WebUI, joins the platform network |
| `litellm-config.yaml` | LiteLLM proxy settings, Prometheus metrics groups, PII guardrail |
| `prometheus.yml` | Prometheus scrape config (LiteLLM, GPUStack, DCGM) |
| `init-db.sql` | Creates the `langfuse` and `litellm` databases on first Postgres boot |
| `grafana/` | Provisioned dashboards (LiteLLM, GPUStack inference, GPUStack workers, platform overview) |
| `functional_validation/` | FR-1..FR-10 verification suite with the canonical run under `results/final/` |
| `examples/` | Minimal Python scripts demonstrating platform usage from an application's perspective |
| `benchmarking/` | AIPerf concurrency sweep, Bailian workload dataset, raw results, analysis notebooks |
| `pyproject.toml` / `uv.lock` | Python dependencies pinned via `uv` |

## Service map

| Service | Purpose | Default host port |
|---|---|---|
| LiteLLM | Unified gateway, 100+ providers, key management, cost tracking | `4000` |
| Langfuse | Tracing, evaluations, prompt management, usage analytics | `3000` |
| Open WebUI | Chat interface against LiteLLM | `8081` |
| GPUStack | Local model inference (vLLM backend) | `8080` |
| Grafana | Dashboards (uses Prometheus + LiteLLM/DCGM exporters) | `3001` |
| Prometheus | Metrics scraping | `9091` |
| MinIO console | Object storage for Langfuse events and media | `9090` |

## Prerequisites

- Docker + Docker Compose
- Python 3.12 and [`uv`](https://docs.astral.sh/uv/) — for the validation suite, examples, and analysis notebooks
- (re-running the benchmark only) A Linux GPU host with the NVIDIA Container Toolkit and DCGM exporter

If you obtained this archive as a zip / tarball (e.g. from a thesis-deposit
system), all data files are already in place — skip the next paragraph.

If you cloned this repo from a Git host, the Bailian workload traces under
`benchmarking/dataset/` (~850 MB total) are stored via [Git LFS](https://git-lfs.com/).
Install git-lfs first, then either re-clone, or run `git lfs install && git lfs pull`
inside your existing clone. The benchmark results under `benchmarking/results/` and
everything else are in plain git and need no special handling.

## Deploy — local development

The compose files have dev-safe defaults baked in — no `.env` is required to
bring the stack up. All three compose files share the `llmops-net` Docker
network, which the platform compose creates, so the platform must start
first.

```bash
docker compose up -d                                        # platform (required first)
docker compose -f docker-compose.observability.yml up -d    # Prometheus + Grafana (optional)
docker compose -f docker-compose.applications.yml up -d     # Open WebUI (optional)
```

Every published port is bound to `127.0.0.1` only — services are not
exposed on your machine's external interfaces.

Default access:

- Langfuse: <http://localhost:3000> — `admin@example.com` / `password`
- LiteLLM proxy + UI: <http://localhost:4000> — master key `sk-litellm-master-key`
- GPUStack: <http://localhost:8080>
- Open WebUI: <http://localhost:8081> (create an account on first visit)
- Grafana: <http://localhost:3001> — `admin` / `admin`
- Prometheus: <http://localhost:9091>

Configure LLM providers either via the LiteLLM admin UI (`store_model_in_db`
is enabled) or by editing `litellm-config.yaml`.

## Deploy — production

The same compose files drive a production deployment. Every dev default is
declared in the compose YAML as `${VAR:-default}`, so any value can be
overridden by setting `VAR` in `.env` — no compose-file edits required.

```bash
cp .env.example .env
# Uncomment and rotate every secret in section 4 of .env.
# Generate values with: openssl rand -hex 32
# Set NEXTAUTH_URL to the public Langfuse URL.

docker compose up -d
docker compose -f docker-compose.observability.yml up -d
docker compose -f docker-compose.applications.yml up -d
```

Section 4 of `.env.example` is a self-documenting checklist of every
overridable secret. If you change `LITELLM_MASTER_KEY` or the
`LANGFUSE_INIT_PROJECT_*_KEY` values, also update the `VALIDATION_*` lines in
section 2 to match — the validation suite uses them to authenticate against
the running stack.

To put a reverse proxy in front of the stack, connect the proxy container to
the `llmops-net` network and forward each subdomain to the corresponding
container by name:

```bash
docker network connect llmops-net <your-reverse-proxy>
```

| Subdomain (example) | Internal target |
|---|---|
| `langfuse.example.com` | `langfuse-web:3000` |
| `litellm.example.com`  | `litellm:4000` |
| `chat.example.com`     | `open-webui:8080` |
| `gpustack.example.com` | `gpustack:80` |
| `grafana.example.com`  | `grafana:3000` |

## Verifying the functional requirements

```bash
cp .env.example .env                          # fill in OPENAI_API_KEY + ANTHROPIC_API_KEY
uv sync --extra validation
uv run fr-bootstrap                           # registers test models
uv run fr-validate                            # runs FR-1..FR-10 → results/<timestamp>/
```

The canonical run shipped with the archive is in
`functional_validation/results/final/`. See
[`functional_validation/README.md`](functional_validation/README.md) for
details on each FR and the result format.

## Inspecting the benchmark

The analysis is self-contained — it does not need the platform running or a
GPU. Both notebooks read from the checked-in `benchmarking/results/` data.

```bash
uv sync                       # installs pandas / numpy / matplotlib
uv run jupyter lab benchmarking/
```

Open `analyze_dataset.ipynb` for the Bailian workload characterization or
`analysis.ipynb` for the performance / GPU telemetry / cost analysis.

## Re-running the benchmark

The sweep harness targets any OpenAI-compatible model served through
LiteLLM — bring your own GPU host and model deployment. See
[`benchmarking/README.md`](benchmarking/README.md) for prerequisites,
invocation, and output format. Reference numbers in the thesis were
collected against a 4×H100 80 GB node serving MiniMax M2.5 via vLLM
under GPUStack.

## License

MIT — see [`LICENSE`](LICENSE).

## Citation

```bibtex
@mastersthesis{Vecerka_Automation_of_the_2026,
  author  = {Bc.~Lukáš Večerka},
  title   = {{Automation of the Private LLM Environment and Implementation of the LLMOps Concept}},
  school  = {Masaryk University, Faculty of Informatics},
  address = {Brno, Czech Republic},
  type    = {Master's thesis},
  year    = {2026}
}
```

See also [`CITATION.cff`](CITATION.cff) for the machine-readable form.
