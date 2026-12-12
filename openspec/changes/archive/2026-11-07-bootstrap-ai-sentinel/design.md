# Design: AI Sentinel Architecture & Container Pipeline

## Architectural Overview

```mermaid
flowchart TD
    subgraph ClientSpace["Client Apps & Test Suites"]
        Client["Language Trainer / Scripts / Pytest"]
    end

    subgraph ContainerBoundary["Podman Container: ai-sentinel (:8088)"]
        Server["Standard Library HTTP Server<br/>(ThreadingHTTPServer)"]
        KeyStore["In-Memory Fernet Key Manager<br/>(Reads /keys/oai_key.enc)"]
        MockRouter{"X-Mock-Mode or CI?"}
        MockHandler["Deterministic Mock Generator<br/>(0ms, $0.00 cost)"]
        BudgetEngine{"Budget & Rate Limiter<br/>• Session Cap ($0.10)<br/>• Daily Cap ($1.00)<br/>• RPM Limit (30 req/min)"}
        Ledger[("SQLite Ledger<br/>/data/sentinel_ledger.sqlite")]
        UpstreamDispatcher["HTTP Dispatcher & SSE Streamer<br/>(urllib.request)"]
    end

    subgraph UpstreamProviders["Upstream AI Providers"]
        Azure["Azure OpenAI Sweden Central"]
        OpenAI["Standard OpenAI API"]
        HF["Hugging Face Router / Endpoints"]
    end

    Client -->|HTTP POST /v1/chat/completions| Server
    Server --> MockRouter
    MockRouter -->|Yes| MockHandler
    MockHandler -->|Instant Fixture JSON| Client
    MockRouter -->|No| BudgetEngine
    BudgetEngine <--> Ledger
    BudgetEngine -->|Limit Exceeded| Server
    Server -->|HTTP 429 Quota Exceeded| Client
    BudgetEngine -->|Allowed| UpstreamDispatcher
    KeyStore -->|Inject Auth Bearer / api-key| UpstreamDispatcher
    UpstreamDispatcher --> Azure & OpenAI & HF
    Azure & OpenAI & HF -->|Streamed / Buffered Chunks| UpstreamDispatcher
    UpstreamDispatcher -->|Count Tokens & Stream Response| Server
```

## Core Decisions & Trade-offs

### 1. Minimalist Standard Library vs. Heavy Frameworks
- **Decision:** Use Python 3.12 standard library (`http.server`, `urllib.request`, `sqlite3`, `json`) + `cryptography` for Fernet decryption. Avoid LiteLLM, FastAPI, or heavy ASGI servers.
- **Rationale:** Minimizes container image footprint (<100MB), boots in <200ms, and eliminates third-party CVE vulnerability exposure.

### 2. Fernet Key Decryption & Containment
- **Decision:** Mount the encrypted key file into the container at `/keys/oai_key.enc` (read-only). Container reads the file on startup, derives Fernet decryptor using the runtime-supplied `SENTINEL_FERNET_KEY` (hardened in `2026-12-12-harden-public-config-and-openwiki-graph`), and holds the decrypted upstream secret strictly in process memory.
- **Rationale:** Downstream clients never touch or see the real Azure/OpenAI credentials. If a client container is compromised, the upstream credentials are not leaked.

### 3. Fail-Closed Budget Ledger
- **Decision:** Persist transactions in SQLite with a WAL journal.
- **Budget Metrics:**
  - Token cost mapping (default: $0.15/1M input, $0.60/1M output for mini models).
  - Sliding session spend ceiling (default $0.10).
  - Rolling 24-hour ceiling (default $1.00).
- **Enforcement:** If a request would exceed the remaining budget, or if the rate limit is exceeded, return HTTP 429 with a clear JSON error payload detailing current usage and limit thresholds.

### 4. SSE Streaming Token Accounting
- **Decision:** Pass SSE chunks through immediately with low latency while parsing chunk deltas to track generated tokens. Record final token tallies asynchronously in the SQLite ledger upon stream completion.
