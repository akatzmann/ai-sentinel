# AI Sentinel (`ai-sentinel`)

> **Minimalist, Zero-Dependency AI Cost Sentinel & Credential Proxy Container**  
> Built end-to-end with [Six Pillars](https://github.com/akatzmann/six-pillars) - inspect real archived specs in [`openspec/changes/archive/`](openspec/changes/archive/), institutional memory in [`openwiki/`](openwiki/index.md), and the `[AI]` commit history.

AI Sentinel is a lightweight, containerized HTTP proxy that keeps upstream LLM API keys out of client environments and enforces fail-closed USD spend ceilings and rate limits. It runs in rootless Podman or Docker using only the Python standard library (`http.server`, `urllib.request`, `sqlite3`, `json`) plus `cryptography`, proxies OpenAI / Azure OpenAI / Hugging Face chat completions and embeddings, and logs consumption to a persistent SQLite WAL ledger.

---

## Key Features

- **Zero Key Leakage:** Client apps connect to `http://localhost:8088/v1` with a dummy or sentinel-issued client token. Upstream keys live strictly in container memory (via `UPSTREAM_API_KEY` or optional in-memory Fernet decryption of a read-only `.enc` file).
- **Fail-Closed Spend Guard:** Enforces hard session (`$0.25`) and rolling 24-hour (`$2.00`) USD ceilings plus leaky-bucket rate limiting (`30 RPM`). Threshold breaches fail closed with HTTP `429`.
- **Opt-In Multi-Tenant Token Guarding:** Enable `--multi-tenant` (`SENTINEL_MULTI_TENANT=true`) to gate inference behind hashed `sk-snt-...` tokens over standard `Authorization: Bearer` / `api-key` headers, with shared-pool vs. per-token caps bounded by a global hard ceiling (`--max-daily-budget`).
- **SSE Streaming & Embeddings:** Full Server-Sent Events (`stream: true`) pass-through and `/v1/embeddings` support with automatic token accounting and prompt-cache discount calculation.
- **Zero-Cost Mock Mode:** Run with `--mock` or pass `X-Mock-Mode: true` for deterministic chat completions and unit-normalized embeddings at `$0.00` spend and `0 ms` upstream latency.
- **Self-Documenting Offline API:** Built-in `GET /`, `GET /openapi.json` (OpenAPI 3.1.0), offline zero-CDN `GET /docs`, `GET /health`, `GET /budget`, and `GET /metrics`.

---

## Quick Start (Podman or Docker)

`./start.sh` auto-detects `podman` or `docker` (override via `--runtime docker`).

### 1. Try It in 10 Seconds (Zero API Key Needed)
```bash
# Build the image and launch in zero-cost mock mode on 127.0.0.1:8088
./start.sh start --build --mock

# Verify health and send a mock completion
curl http://localhost:8088/health
curl -X POST http://localhost:8088/v1/chat/completions \
  -H "Content-Type: application/json" \
  -d '{"model": "gpt-4o-mini", "messages": [{"role": "user", "content": "Hello Sentinel"}]}'

# Open offline interactive API docs in your browser: http://localhost:8088/docs
./start.sh status
./start.sh stop
```

### 2. Run Against a Live Upstream (`UPSTREAM_API_KEY`)
```bash
# Standard OpenAI (default provider: openai, endpoint: https://api.openai.com)
export UPSTREAM_API_KEY="sk-your-openai-key"
./start.sh replace --session-budget 0.50 --daily-budget 2.00 --max-rpm 30

# Or Azure OpenAI (explicit provider + endpoint required)
export UPSTREAM_API_KEY="your-azure-key"
./start.sh replace --provider azure --endpoint "https://your-resource.openai.azure.com/" --model gpt-4o-mini

# Or Hugging Face Router
export UPSTREAM_API_KEY="hf_your_token"
./start.sh replace --provider huggingface --model "meta-llama/Llama-3.3-70B-Instruct"
```
`./start.sh` forwards `UPSTREAM_API_KEY` into the container by variable name (`-e UPSTREAM_API_KEY`), keeping the key value out of process arguments and `--dry-run` output.

### 3. Optional: Encrypted Key File (`SENTINEL_FERNET_KEY`)
If you prefer storing your upstream key encrypted on disk and mounting it read-only (`:ro`):
```bash
# 1) Generate a Fernet key (keep SENTINEL_FERNET_KEY in your host secret store / env)
export SENTINEL_FERNET_KEY="$(python3 -c 'from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())')"

# 2) Encrypt your upstream API key into ./oai_key.enc
python3 -c '
import os
from cryptography.fernet import Fernet
f = Fernet(os.environ["SENTINEL_FERNET_KEY"].encode())
open("oai_key.enc", "wb").write(f.encrypt(os.environ["UPSTREAM_API_KEY"].encode()))
'
chmod 600 ./oai_key.enc
unset UPSTREAM_API_KEY

# 3) Mount read-only and start (SENTINEL_FERNET_KEY is forwarded without exposing its value in argv)
./start.sh replace --key-file ./oai_key.enc
```

### 4. Multi-Tenant Client Tokens (Optional)
```bash
# Enable multi-tenant token guarding (shared $2/day pool, $5/day global absolute ceiling)
./start.sh replace --multi-tenant --session-budget 2.00 --daily-budget 2.00 --max-daily-budget 5.00

# Create, inspect, adjust, and revoke persistent client tokens live (zero restart)
./start.sh token create app-one                       # draws from shared $2.00 pool
./start.sh token create heavy-app --daily 5.00        # custom cap, bounded by $5.00 global ceiling
./start.sh token list
./start.sh token set app-one --daily 1.00
./start.sh token set app-one --daily shared
./start.sh token revoke app-one
```

---

## Architecture & OpenWiki Knowledge Graph

![AI Sentinel OpenWiki Knowledge Graph](openwiki/knowledge-graph.svg)

Explore the full institutional memory in [`openwiki/`](openwiki/index.md):
- **[Architecture Overview](openwiki/architecture/ai-sentinel.md)** - topology, SQLite WAL schema, and runtime invariants.
- **[ADR-0001](openwiki/adr/ADR-0001-zero-dependency-containerized-cost-sentinel.md)** & **[ADR-0002](openwiki/adr/ADR-0002-opt-in-multi-tenant-token-guarding.md)** - why stdlib + SQLite + RAM-only keys, and why three-gate multi-tenant auth.
- **[Production Caveats](openwiki/caveats/auth-and-proxy-gotchas.md)** - dated fail-closed auth, header precedence, and immutable scope gotchas.
- **[Live Showcase & Architecture Map](https://akatzmann.github.io/ai-sentinel/)** - clickable SVG map linking specs, ADRs, caveats, and source modules on GitHub.
- **[Live OpenWiki Graph & Reader](https://akatzmann.github.io/ai-sentinel/wiki/)** - static `openwiki visualize --export` force-directed knowledge graph and interactive wiki reader.

---

## Client Integration Examples

### Python (OpenAI SDK)
```python
from openai import OpenAI

# In single-tenant mode any dummy api_key works; in --multi-tenant mode use a token from `./start.sh token create`
client = OpenAI(
    base_url="http://localhost:8088/v1",
    api_key="sentinel-local",
)

completion = client.chat.completions.create(
    model="gpt-4o-mini",
    messages=[{"role": "user", "content": "Hello from AI Sentinel!"}],
)
print(completion.choices[0].message.content)
```

### Azure OpenAI Client Path
```bash
curl -X POST http://localhost:8088/openai/deployments/gpt-4o-mini/chat/completions \
  -H "Content-Type: application/json" \
  -d '{"messages": [{"role": "user", "content": "Azure path test"}]}'
```

### Per-Request Zero-Cost Mock Header
```bash
curl -X POST http://localhost:8088/v1/chat/completions \
  -H "Content-Type: application/json" \
  -H "X-Mock-Mode: true" \
  -d '{"model": "gpt-4o-mini", "messages": [{"role": "user", "content": "Mock test"}]}'
```

---

## Configuration Reference

| Environment Variable | Default | Purpose |
| :--- | :--- | :--- |
| `SENTINEL_PORT` | `8088` | Port to bind inside the container |
| `UPSTREAM_PROVIDER` | `openai` | `openai`, `azure`, or `huggingface` |
| `UPSTREAM_ENDPOINT` | `https://api.openai.com` | Upstream base URL (required explicitly when `UPSTREAM_PROVIDER=azure`) |
| `UPSTREAM_API_KEY` | *(unset)* | Direct upstream API key (used if set; takes precedence over key file) |
| `SENTINEL_FERNET_KEY` | *(unset)* | Fernet key (44-byte URL-safe base64 or 32-byte raw) used to decrypt `SENTINEL_KEY_FILE` in RAM |
| `SENTINEL_KEY_FILE` | `/keys/oai_key.enc` | Path to optional read-only Fernet-encrypted key file |
| `SENTINEL_DATA_DIR` | `/data` | Directory for persistent SQLite WAL audit ledger |
| `SENTINEL_SESSION_BUDGET_USD` | `0.10` (`0.25` via `start.sh`) | Hard spending ceiling for current session (shared pool cap in multi-tenant mode) |
| `SENTINEL_DAILY_BUDGET_USD` | `1.00` (`2.00` via `start.sh`) | Rolling 24-hour spending ceiling (shared pool cap in multi-tenant mode) |
| `SENTINEL_MULTI_TENANT` | `false` | Require registered `sk-snt-...` token via `Authorization: Bearer` or `api-key` (`HTTP 401` otherwise) |
| `SENTINEL_MAX_DAILY_BUDGET_USD` | `SENTINEL_DAILY_BUDGET_USD` | Global absolute 24-hour USD ceiling across all tokens combined |
| `SENTINEL_MAX_SESSION_BUDGET_USD` | *(unset)* | Optional global absolute session USD ceiling across all tokens combined |
| `SENTINEL_RATE_LIMIT_RPM` | `30` | Maximum live requests per minute |
| `SENTINEL_DEFAULT_MOCK` | `false` | When `true`, forces mock responses for all calls |
| `DEFAULT_MODEL` | `gpt-4o-mini` | Default chat model when not passed by client |
| `DEFAULT_EMBEDDING_MODEL` | `text-embedding-3-large` | Default embedding model when not passed by client |
| `SENTINEL_MODEL_PRICING_JSON` | *(unset)* | Optional JSON overrides for per-model USD/1M token rates (`prompt`, `cached_prompt`, `completion`) |

---

## Endpoints

- `GET /`: Compact JSON discovery index listing all routes and links to `/docs` and `/openapi.json`.
- `GET /openapi.json`: OpenAPI 3.1.0 specification covering all endpoints, auth schemes, and `X-Mock-Mode`.
- `GET /docs`: Self-contained offline HTML API reference (zero CDN fetches) with mock-by-default interactive testing.
- `POST /v1/chat/completions`, `POST /hf/v1/chat/completions`, `POST /openai/deployments/{deployment}/chat/completions`: Streaming and non-streaming chat proxy routes.
- `POST /v1/embeddings`, `POST /hf/v1/embeddings`, `POST /openai/deployments/{deployment}/embeddings`: Single and batch embeddings proxy routes.
- `GET /health`, `GET /budget`, `GET /metrics`, `GET /v1/models`: Health, spend ceilings, token breakdowns (zero secrets), and model catalog.

---

## Running Tests

```bash
# Fast unit and integration suite (zero container required)
PYTHONPATH=src python3 -m unittest tests.test_crypto tests.test_ledger tests.test_server tests.test_server_ledger_integration tests.test_token_cli -v

# Full suite including live Podman/Docker container & start.sh E2E tests
PYTHONPATH=src python3 -m unittest discover -s tests -v
```

---

## License
MIT
