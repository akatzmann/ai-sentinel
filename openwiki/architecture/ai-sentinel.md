---
type: "Architecture Document"
title: "Architecture: AI Sentinel Proxy"
description: "System architecture, endpoints, and security invariants for the zero-dependency containerized AI Sentinel HTTP proxy."
tags:
  - architecture
  - ai-sentinel
  - proxy
  - embeddings
  - security
---

# Architecture: AI Sentinel Proxy

## Purpose
The AI Sentinel is a zero-dependency, containerized HTTP reverse proxy designed to eliminate upstream API key leakage and protect users from runaway development token costs across both chat completions and embeddings.

## System Components

```mermaid
flowchart TD
    Client["Client Applications<br/>(Language Trainer, Semantic Collapse Study, Pytest)"]
    Proxy["AI Sentinel Proxy (:8088)<br/>ThreadingHTTPServer"]
    Crypto["Fernet Key Manager<br/>(urlsafe_b64encode, /keys/oai_key.enc :ro)"]
    Budget["Budget Guard & Rate Limiter<br/>(Live RPM + Session/Daily Ceilings)"]
    Ledger[("SQLite Ledger<br/>/data/sentinel_ledger.sqlite")]
    Upstream["Upstream Providers<br/>(Azure OpenAI, OpenAI, HuggingFace)"]

    Client -->|"/v1/chat/completions & /v1/embeddings"| Proxy
    Proxy --> Crypto
    Proxy --> Budget
    Budget <--> Ledger
    Proxy -->|"Pass-Through SSE / JSON"| Upstream
```

## Security & Operational Invariants
1. **Upstream Key Isolation:** Decrypted key is held in RAM only (derived via RFC 4648 `base64.urlsafe_b64encode` for cross-version `cryptography` compatibility) and injected dynamically into upstream request headers. Clients only interact with `localhost:8088` using dummy keys.
2. **Fail-Closed Spend Protection:** Cumulative live spending (GPT-6.1 / GPT-5.4 / GPT-5 / GPT-4.1 / GPT-4o chat models + `text-embedding-3-large`/`small` embeddings, with `prompt_tokens_details.cached_tokens` discount support, longest boundary prefix resolution, conservative `$2.50/$15.00` per 1M fallback for unknown models, and optional `SENTINEL_MODEL_PRICING_JSON` overrides) is tracked in an SQLite WAL database. If session or daily ceilings are exceeded, upstream dispatch is blocked with HTTP 429 (`budget_limit`).
3. **Zero-Cost Deterministic Mock Mode:** Requests with `X-Mock-Mode: true` (or `default_mock`) return simulated chat completions or SHA-256-seeded unit-normalized mock embedding vectors (3072/1536/custom dimensions) at `$0.00` spend without consuming the live RPM sliding window.
4. **Single-Source Self-Documenting Discovery & Offline Docs:** `src/ai_sentinel/openapi.py` serves as the canonical route catalog powering `GET /` (compact JSON index), `GET /openapi.json` (OpenAPI 3.1.0 contract with live runtime defaults), and `GET /docs` (self-contained zero-CDN offline HTML UI with mock-by-default interactive execution), preserving the single-dependency (`cryptography`) container invariant.
