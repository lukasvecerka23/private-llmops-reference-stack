# LLMOps Platform

Self-hosted LLMOps stack combining **LiteLLM** (unified LLM proxy), **Langfuse** (observability & tracing), **Open WebUI** (chat interface), and **GPUStack** (local model inference).

## Architecture

| Service | Purpose | Default Port |
|---------|---------|-------------|
| **LiteLLM** | Unified API proxy for 100+ LLM providers with rate limiting, cost tracking, and key management | `4000` |
| **Langfuse** | LLM observability — traces, evaluations, prompt management, and usage analytics | `3000` |
| **Open WebUI** | Chat interface for interacting with models via LiteLLM | `8081` |
| **GPUStack** | Local model inference server (optional, for self-hosted models) | `8080` |
| **PostgreSQL** | Shared database for Langfuse and LiteLLM | `5432` |
| **ClickHouse** | Analytics database for Langfuse v3 | — |
| **Redis** | Cache and queue for Langfuse workers | — |
| **MinIO** | S3-compatible object storage for Langfuse events and media | `9090` (console) |

LiteLLM automatically sends all LLM call traces to Langfuse via built-in callback integration.

## Quick Start (Development)

```bash
docker compose up -d
```

This starts all services with default credentials baked into `docker-compose.yml`. Access:
- Langfuse UI: http://localhost:3000 (login: `admin@example.com` / `password`)
- LiteLLM Proxy: http://localhost:4000 (master key: `sk-litellm-master-key`)
- Open WebUI: http://localhost:8081 (create an account on first visit)
- GPUStack UI: http://localhost:8080

## Production Setup

1. **Copy and fill in the environment file:**

   ```bash
   cp .env.example .env
   ```

   Generate secrets for all blank fields — for passwords, keys, and encryption values use:

   ```bash
   openssl rand -hex 32
   ```

2. **Start the stack:**

   ```bash
   docker compose -f docker-compose.prod.yml --env-file .env up -d
   ```

3. **Configure LLM providers** via the LiteLLM admin UI at port `4000` or by editing `litellm-config.yaml`.

## Configuration

- `litellm-config.yaml` — LiteLLM proxy settings and model definitions. Models can also be managed via the LiteLLM UI since `store_model_in_db` is enabled.
- `init-db.sql` — Creates the `langfuse` and `litellm` databases in PostgreSQL on first startup.

## Reverse Proxy

The production compose file does not expose any ports. Instead, the four public services join an external Docker network (`REVERSE_PROXY_NETWORK` in `.env`) so your reverse proxy can reach them by container name.

| Service | Internal address |
|---------|-----------------|
| Langfuse | `langfuse-web:3000` |
| LiteLLM | `litellm:4000` |
| Open WebUI | `open-webui:8080` |
| GPUStack | `gpustack:80` |

Configure your reverse proxy to forward each subdomain/path to the corresponding internal address. Example with **Caddy**:

```
langfuse.example.com {
    reverse_proxy langfuse-web:3000
}

litellm.example.com {
    reverse_proxy litellm:4000
}

chat.example.com {
    reverse_proxy open-webui:8080
}

gpustack.example.com {
    reverse_proxy gpustack:80
}
```

Example with **Nginx**:

```nginx
server {
    listen 443 ssl;
    server_name langfuse.example.com;

    location / {
        proxy_pass http://langfuse-web:3000;
        proxy_set_header Host $host;
        proxy_set_header X-Real-IP $remote_addr;
        proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
        proxy_set_header X-Forwarded-Proto $scheme;
    }
}

# Repeat for litellm:4000, open-webui:8080, gpustack:80
```

Make sure the reverse proxy container is on the same Docker network defined by `REVERSE_PROXY_NETWORK` in `.env` (defaults to `bitswan_network`).

**Important:** Set `NEXTAUTH_URL` in `.env` to the public Langfuse URL (e.g. `https://langfuse.example.com`) — Langfuse needs this for authentication redirects.

## GPU Support (Linux)

To enable GPU passthrough for GPUStack, uncomment the `deploy` section in the gpustack service definition in the compose file.
