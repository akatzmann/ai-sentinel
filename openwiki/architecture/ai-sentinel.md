---
type: "Architecture Document"
title: "Architecture: AI Sentinel Proxy"
description: "System architecture, multi-tenant token guarding, three-gate budget enforcement, endpoints, and security invariants for the zero-dependency containerized AI Sentinel HTTP proxy."
tags:
  - "architecture"
  - "ai-sentinel"
  - "proxy"
  - "embeddings"
  - "multi-tenant"
  - "security"
status: "stable"
verified:
  by: "ai-agent"
  at: "2026-12-29T03:05:00Z"
sources:
  - resource: "src/ai_sentinel/crypto.py"
  - resource: "src/ai_sentinel/ledger.py"
  - resource: "src/ai_sentinel/server.py"
  - resource: "src/ai_sentinel/__main__.py"
  - resource: "src/ai_sentinel/openapi.py"
  - resource: "start.sh"
---

# Architecture: AI Sentinel Proxy

## Purpose
The AI Sentinel is a zero-dependency, containerized HTTP reverse proxy designed to eliminate upstream API key leakage and protect users from runaway development token costs across both chat completions and embeddings, with optional multi-tenant client token guarding ([ADR-0001](../adr/ADR-0001-zero-dependency-containerized-cost-sentinel.md), [ADR-0002](../adr/ADR-0002-opt-in-multi-tenant-token-guarding.md), [Caveats](../caveats/auth-and-proxy-gotchas.md)).

![OpenWiki Knowledge Graph](../knowledge-graph.svg)

## System Components

```mermaid
flowchart TD
    Client["Client Applications<br/>(Standard Authorization: Bearer / api-key)"]
    CLI["Operator CLI<br/>(./start.sh token via exec / volume run)"]
    Proxy["AI Sentinel Proxy (:8088)<br/>ThreadingHTTPServer + Optional Multi-Tenant Auth"]
    Crypto["Fernet Key Manager<br/>(urlsafe_b64encode, /keys/oai_key.enc :ro)"]
    Budget["Three-Gate Budget Guard & RPM Limiter<br/>(Per-Token Cap | Shared Pool | Global Hard Ceiling)"]
    Ledger[("SQLite WAL Ledger<br/>/data/sentinel_ledger.sqlite<br/>(transactions + hashed tokens)")]
    Upstream["Upstream Providers<br/>(Azure OpenAI, OpenAI, HuggingFace)"]

    Client -->|"/v1/chat/completions, /v1/embeddings, /budget"| Proxy
    CLI -->|"Live SQLite WAL CRUD (zero restart)"| Ledger
    Proxy --> Crypto
    Proxy --> Budget
    Budget <--> Ledger
    Proxy -->|"Pass-Through SSE / JSON"| Upstream
```

## Runtime Entrypoints & State
- **Proxy Server (`src/ai_sentinel/__main__.py`, `src/ai_sentinel/server.py`, `src/ai_sentinel/crypto.py`):** Binds `:8088`, decrypts upstream keys in RAM, resolves ordered first-match-wins model routes (`UpstreamRouter`, `fnmatch` glob patterns with built-in `"default"` upstream and `SENTINEL_ROUTES_FILE` / `SENTINEL_ROUTES_JSON`), and serves discovery (`/`, `/openapi.json`, `/docs`), observability (`/health` with sanitized `route_count`/`routes`, `/budget`, `/metrics`, `/v1/models`), and OpenAI/Azure/HuggingFace chat, embedding, and binary text-to-speech (`POST /v1/audio/speech`, `POST /openai/deployments/{deployment}/audio/speech`) proxy routes.
- **Launcher & `.env` Auto-Loading (`start.sh`, `.env.template`):** Pure-bash `load_dotenv()` (zero `eval`/`source`) auto-loads gitignored `./.env` (or `--env-file`) with strict precedence (`CLI flags > shell env > .env > defaults`), expands `~/` on `SENTINEL_KEY_FILE` and `SENTINEL_ROUTES_FILE`, auto-mounts each per-route `.enc` `key_file` individually read-only to `/keys/routes/<basename>:ro` (never mounting `$HOME`), and forwards secret env vars (`SENTINEL_FERNET_KEY`, `UPSTREAM_API_KEY`, `SENTINEL_ROUTES_JSON`, route `api_key_env` vars) by name only.
- **Token Management CLI (`python3 -m ai_sentinel token` & `./start.sh token`):** Supports `create`, `list`, `set`, and `revoke` directly against `/data/sentinel_ledger.sqlite` via `podman/docker exec` on running containers or ephemeral `--rm` volume mounts when stopped.
- **SQLite WAL Schema (`src/ai_sentinel/ledger.py`):**
  - `tokens`: `id`, unique `label`, unique SHA-256 `token_hash`, safe 13-char `token_prefix`, nullable `daily_budget_usd` & `session_budget_usd`, `enabled`, `created_at`, `updated_at`.
  - `transactions`: includes additive `token_id` and immutable `budget_scope` (`"shared"` | `"custom"`) columns migrated idempotently on pre-existing databases.

## Security & Operational Invariants
1. **Upstream Key Isolation:** Decrypted upstream keys are held in RAM only (with zero hardcoded symmetric keys or personal endpoints in source; `SENTINEL_FERNET_KEY` supplies the Fernet key at runtime, supporting both 44-byte URL-safe base64 keys and legacy 32-byte raw keys via `base64.urlsafe_b64encode`) and injected solely into outbound provider headers. Default upstream provider is `openai` (`https://api.openai.com`), while `azure` requires an explicit `UPSTREAM_ENDPOINT`.
2. **Opt-In Multi-Tenant Auth (`--multi-tenant` / `SENTINEL_MULTI_TENANT=true`, default `false`):**
   - Disabled by default for 100% backward compatibility.
   - When enabled (without explicit `--mock`), all chat/embedding routes (including `X-Mock-Mode: true` and missing-key fallback states) require an active `sk-snt-...` token via `Authorization: Bearer` or `api-key` and fail closed with HTTP `401` (`invalid_api_key`).
   - `GET /budget` returns aggregate totals unauthenticated, adds a caller-scoped `token` breakdown when authenticated, and returns HTTP `401` if an explicit invalid/revoked token is supplied.
3. **Fail-Closed Three-Gate Spend Protection:** Executed over a single SQLite snapshot under `CostLedger.lock`:
   - **Global Hard Ceiling:** `--max-daily-budget` (defaults fail-closed to `--daily-budget`) and optional `--max-session-budget` cap combined live spend across all tokens (`shared` + `custom`).
   - **Custom-Capped vs. Shared Pool:** Tokens with any per-token cap configured are automatically exempt from the shared pool and governed by their own cap(s) + global ceiling; tokens without custom caps share the `--daily-budget` / `--session-budget` pool.
   - **Pricing:** Built-in 2026 OpenAI/Azure Global Standard rates (GPT-6.x / GPT-5.6 post-promo / GPT-5.4 / GPT-5 / GPT-4.1 / GPT-4o + embeddings + TTS `gpt-4o-mini-tts` / `tts` / `tts-hd`), longest boundary prefix matching, `cached_tokens` discounts, conservative `$5.00/$30.00` unknown-model fallback, and optional `SENTINEL_MODEL_PRICING_JSON` overrides (forwarded by `start.sh`).
4. **Zero-Cost Deterministic Mock Mode:** `X-Mock-Mode: true` (or explicit `--mock`) returns deterministic mock completions, SHA-256 unit-normalized mock embeddings, or valid silent MP3 mock audio at `$0.00` spend without consuming the live RPM sliding window.
5. **Single-Source Self-Documenting Discovery & Offline Docs:** `src/ai_sentinel/openapi.py` powers `GET /`, `GET /openapi.json` (OpenAPI 3.1.0 with `BearerAuth`/`ApiKeyAuth` security schemes, `401` responses, and typed `BudgetResponse`/`TokenBudgetSummary`), and offline zero-CDN `GET /docs` (with optional client-token header input and `multi_tenant` status display).

## Verification Evidence
- Unit, integration, CLI, and live rootless Podman E2E suites (`PYTHONPATH=src python3 -m unittest discover -s tests -v`): `tests/test_crypto.py`, `tests/test_ledger.py`, `tests/test_server.py`, `tests/test_server_ledger_integration.py`, `tests/test_token_cli.py`, `tests/test_start_script.py`, `tests/test_container.py` (75 tests passing, including ordered multi-endpoint routing, `/v1/audio/speech` live/mock proxying, auto-mounted per-route Fernet keys, and live multi-tenant `401` -> `200` -> `429` -> `401` without restart).
