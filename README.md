# AI Sentinel (`ai-sentinel`)

> **Minimalist, Zero-Dependency AI Cost Sentinel & Credential Proxy Container**

AI Sentinel is a containerized, lightweight HTTP proxy designed to eliminate upstream API credential leakage and enforce fail-closed token budget limits. It runs inside a rootless Podman/Docker container, reads Fernet-encrypted keys in-memory, proxies OpenAI/Azure/HuggingFace requests, and logs consumption to an embedded SQLite ledger.

---

## Key Features

- 🔒 **Zero Key Leakage:** Client apps connect to `http://localhost:8088/v1` with a dummy token. Upstream API keys are decrypted strictly in container RAM and never touch client environments or host disks.
- 🔑 **In-Memory Fernet Decryption:** Mounts `oai_key.enc` read-only (`:ro`) and decrypts upstream keys in memory using Fernet derivation.
- 💰 **Fail-Closed Budget Guard:** Enforces hard spend ceilings (default: `$0.10/session`, `$1.00/day`) and leaky-bucket rate limiting (default: `30 RPM`). Requests exceeding thresholds fail closed with HTTP 429.
- 🎫 **Opt-In Multi-Tenant Token Guarding:** Enable `--multi-tenant` (`SENTINEL_MULTI_TENANT=true`) to gate inference behind persistent hashed client tokens over native `Authorization: Bearer` / `api-key` headers, with shared-pool vs. custom per-token caps and a fail-closed global absolute ceiling (`--max-daily-budget`).
- ⚡ **SSE Streaming Pass-Through:** Full Server-Sent Events (`stream: true`) support with real-time chunk forwarding and automatic token accounting.
- 🧪 **Zero-Cost Development Mock Mode:** Passing `X-Mock-Mode: true` (or `SENTINEL_DEFAULT_MOCK=true`) returns realistic fixture completions with $0.00 spend and 0ms network latency for testing.
- 📊 **Live Observability:** Built-in `GET /health`, `GET /budget`, and `GET /metrics` endpoints for health monitoring and token audit breakdowns.
- 🛡️ **Zero Third-Party Bloat:** Built strictly with Python standard library (`http.server`, `urllib.request`, `sqlite3`, `json`) and `cryptography`. No LiteLLM or vulnerable proxy dependencies.

---

## Quick Start (Podman / Docker)

### Recommended: Lifecycle Script (`./start.sh`)
```bash
# Show all subcommands and flags (start, stop, replace, build, status, logs, --daemon/--foreground)
./start.sh help

# Rebuild and replace running container with default settings ($HOME/oai_key.enc, 127.0.0.1:8088)
./start.sh replace --build

# Launch with higher research-pilot ceilings
./start.sh replace --session-budget 5.00 --daily-budget 10.00 --max-rpm 300

# Enable opt-in multi-tenant token guarding (shared $2/day pool, $5/day global hard cap)
./start.sh replace --multi-tenant --session-budget 2.00 --daily-budget 2.00 --max-daily-budget 5.00

# Manage persistent client tokens live (no container restart required)
./start.sh token create app-one                       # draws from shared $2.00 pool
./start.sh token create heavy-app --daily 5.00        # exempt from shared pool; bounded by $5.00 global cap
./start.sh token list                                 # inspect labels, scopes, caps, and 24h spend
./start.sh token set app-one --daily 1.00             # switch to custom cap live
./start.sh token set app-one --daily shared           # return to shared pool live
./start.sh token revoke app-one                       # disable immediately while keeping audit history

# Inspect health + budget or stop cleanly
./start.sh status
./start.sh stop
```

### Manual Container Commands
#### 1. Build Container Image
```bash
podman build -t ai-sentinel:latest .
```

### 2. Run Container with Encrypted Key Volume
```bash
podman run -d \
  --name ai-sentinel \
  -p 8088:8088 \
  -v ./oai_key.enc:/keys/oai_key.enc:ro \
  -v ai_sentinel_data:/data \
  -e SENTINEL_SESSION_BUDGET_USD=0.25 \
  -e SENTINEL_DAILY_BUDGET_USD=2.00 \
  -e SENTINEL_RATE_LIMIT_RPM=30 \
  ai-sentinel:latest
```

### 3. Verify Health
```bash
curl http://localhost:8088/health
# {"status":"healthy","provider":"azure","default_model":"gpt-4o-mini","has_key":true,"timestamp":...}
```

---

## Client Integration Examples

### Python (OpenAI SDK)
Simply point `base_url` to the Sentinel proxy:

```python
from openai import OpenAI

# Connect to local Sentinel proxy (no upstream key needed!
# When --multi-tenant is enabled, replace api_key with a token from `./start.sh token create <label>`)
client = OpenAI(
    base_url="http://localhost:8088/v1",
    api_key="sentinel-local"
)

# Standard non-streaming
completion = client.chat.completions.create(
    model="gpt-4o-mini",
    messages=[{"role": "user", "content": "Hello from AI Sentinel!"}]
)
print(completion.choices[0].message.content)

# Streaming
stream = client.chat.completions.create(
    model="gpt-4o-mini",
    messages=[{"role": "user", "content": "Count from 1 to 5"}],
    stream=True
)
for chunk in stream:
    if chunk.choices[0].delta.content:
        print(chunk.choices[0].delta.content, end="", flush=True)
```

### Azure OpenAI Client Path
The proxy also accepts standard Azure endpoint formats:
```bash
curl -X POST http://localhost:8088/openai/deployments/gpt-4o-mini/chat/completions \
  -H "Content-Type: application/json" \
  -d '{"messages": [{"role": "user", "content": "Azure test"}]}'
```

### Zero-Cost Development / Mock Mode
In test suites, add the `X-Mock-Mode: true` header to bypass upstream calls entirely:
```bash
curl -X POST http://localhost:8088/v1/chat/completions \
  -H "Content-Type: application/json" \
  -H "X-Mock-Mode: true" \
  -d '{"model": "gpt-4o-mini", "messages": [{"role": "user", "content": "Test"}]}'
```

---

## Configuration Reference

| Environment Variable | Default | Purpose |
| :--- | :--- | :--- |
| `SENTINEL_PORT` | `8088` | Port to bind inside the container |
| `SENTINEL_KEY_FILE` | `/keys/oai_key.enc` | Path to Fernet-encrypted key file |
| `SENTINEL_DATA_DIR` | `/data` | Directory for persistent SQLite audit ledger |
| `SENTINEL_SESSION_BUDGET_USD` | `0.10` | Hard spending ceiling for current container session (shared pool cap in multi-tenant mode) |
| `SENTINEL_DAILY_BUDGET_USD` | `1.00` | Rolling 24-hour spending ceiling (shared pool cap in multi-tenant mode) |
| `SENTINEL_MULTI_TENANT` | `false` | When `true`, requires a registered client token via `Authorization: Bearer` or `api-key` (HTTP 401 otherwise) |
| `SENTINEL_MAX_DAILY_BUDGET_USD` | `SENTINEL_DAILY_BUDGET_USD` | Global absolute 24-hour USD ceiling across all tokens combined (shared + custom-capped) |
| `SENTINEL_MAX_SESSION_BUDGET_USD` | *(unset)* | Optional global absolute session USD ceiling across all tokens combined |
| `SENTINEL_RATE_LIMIT_RPM` | `30` | Maximum requests per minute |
| `SENTINEL_DEFAULT_MOCK` | `false` | When `true`, forces mock responses for all calls |
| `UPSTREAM_PROVIDER` | `azure` | `azure`, `openai`, or `huggingface` |
| `UPSTREAM_ENDPOINT` | Azure Sweden | Upstream base URL |
| `DEFAULT_MODEL` | `gpt-4o-mini` | Default chat model when not explicitly passed |
| `DEFAULT_EMBEDDING_MODEL` | `text-embedding-3-large` | Default embedding model when not explicitly passed |
| `SENTINEL_MODEL_PRICING_JSON` | *(unset)* | Optional JSON overrides for per-model USD/1M rates (`prompt`, `cached_prompt`, `completion`), e.g. for Azure regional Data Zones |

### Model Pricing & Prompt Cache Accounting
- Built-in pricing uses OpenAI / Azure Global Standard USD per 1M token rates for GPT-6.1 (`gpt-6.1-sol`), GPT-5.4 (`gpt-5.4`, `gpt-5.4-mini`, `gpt-5.4-nano`), GPT-5, GPT-4.1, GPT-4o, and embedding models (`text-embedding-3-large`, `text-embedding-3-small`, `text-embedding-ada-002`).
- Versioned snapshots and provider-prefixed model names resolve via longest boundary prefix matching (for example, `gpt-5.4-nano-2026-08-01` -> `gpt-5.4-nano`, `openai/gpt-6.1-sol` -> `gpt-6.1-sol`). Unrecognized models log a one-time warning and use a conservative fail-closed default (`$2.50` prompt / `$15.00` completion per 1M tokens).
- Live responses returning `usage.prompt_tokens_details.cached_tokens` automatically apply cached-input discounts.
- To adjust rates for Azure regional Data Zones or custom deployments without rebuilding, pass `SENTINEL_MODEL_PRICING_JSON`, for example:
  ```bash
  SENTINEL_MODEL_PRICING_JSON='{"gpt-6.1-sol":{"prompt":2.40,"cached_prompt":0.12,"completion":12.00}}'
  ```

---

## Endpoints

- `GET /`: Compact JSON discovery index listing all routes and links to `/docs` and `/openapi.json`.
- `GET /openapi.json`: Machine-readable OpenAPI 3.1.0 specification covering all endpoints, schemas, and `X-Mock-Mode`.
- `GET /docs`: Self-contained offline HTML API reference (zero CDN fetches) with safe mock-by-default interactive "Try it" execution.
- `POST /v1/chat/completions`: Standard OpenAI chat completions endpoint (streaming + non-streaming).
- `POST /hf/v1/chat/completions`: Hugging Face router chat completions endpoint.
- `POST /openai/deployments/{deployment}/chat/completions`: Azure OpenAI compatible chat endpoint.
- `POST /v1/embeddings`: Standard OpenAI embeddings endpoint (single string or batch list, deterministic unit-normalized vectors in mock mode).
- `POST /hf/v1/embeddings`: Hugging Face router embeddings endpoint.
- `POST /openai/deployments/{deployment}/embeddings`: Azure OpenAI compatible embeddings endpoint.
- `GET /health`: Health probe reporting provider, default chat/embedding models, `multi_tenant` and `default_mock` flags, key status, and timestamp.
- `GET /budget`: Budget status with session/daily spend, global ceilings, shared-pool totals, transaction counts, and caller-scoped `token` breakdown when authenticated.
- `GET /metrics`: Detailed token metrics and transaction counts grouped by model and by registered token (zero secrets).
- `GET /v1/models`: OpenAI-compatible model listing (chat and embedding models).

---

## License
MIT
