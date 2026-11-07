# Architecture: AI Sentinel Proxy

## Purpose
The AI Sentinel is a zero-dependency, containerized HTTP reverse proxy designed to eliminate upstream API key leakage and protect users from runaway development token costs.

## System Components

```mermaid
flowchart TD
    Client["Client Applications<br/>(Language Trainer, Pytest, Scripts)"]
    Proxy["AI Sentinel Proxy (:8088)<br/>ThreadingHTTPServer"]
    Crypto["Fernet Key Manager<br/>(Reads /keys/oai_key.enc :ro)"]
    Budget["Budget Guard & Rate Limiter<br/>(30 RPM, $0.10/session)"]
    Ledger[("SQLite Ledger<br/>/data/sentinel_ledger.sqlite")]
    Upstream["Upstream Providers<br/>(Azure OpenAI, OpenAI, HuggingFace)"]

    Client -->|HTTP /v1/chat/completions| Proxy
    Proxy --> Crypto
    Proxy --> Budget
    Budget <--> Ledger
    Proxy -->|Pass-Through SSE Stream| Upstream
```

## Security Invariants
1. **Upstream Key Isolation:** Decrypted key is held in RAM only and injected dynamically into upstream request headers. Clients only interact with localhost:8088 using mock/sentinel keys.
2. **Fail-Closed Spend Protection:** Cumulative spending is tracked in SQLite WAL database. If session ceiling ($0.10) or daily ceiling ($1.00) is exceeded, upstream dispatch is blocked with HTTP 429.
3. **Zero-Cost Mock Mode:** Requests with `X-Mock-Mode: true` are intercepted and answered with simulated completions with $0.00 spend.
