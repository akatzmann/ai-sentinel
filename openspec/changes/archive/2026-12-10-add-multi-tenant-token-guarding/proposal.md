# Proposal

## Why

AI Sentinel currently accepts any dummy client token (or no token at all) on `/v1/chat/completions` and `/v1/embeddings`, allowing any local container or application on the host network to consume upstream LLM credits unattributed and without per-client guardrails. Adding opt-in multi-tenant client tokens with shared-pool vs. custom per-token caps and a global absolute ceiling prevents unauthorized or runaway apps from exhausting shared budgets while remaining 100% backward compatible for existing single-tenant deployments.

## What Changes

- **Opt-In Multi-Tenant Guarding Toggle:** Introduce `--multi-tenant` / `SENTINEL_MULTI_TENANT` (default `false`). When disabled, existing unauthenticated/dummy-key behavior is unchanged. When enabled, inference requests require a valid registered client token via standard `Authorization: Bearer <token>` or `api-key: <token>` headers (zero new client APIs); missing, unknown, or revoked tokens fail closed with HTTP `401 Unauthorized` (including `X-Mock-Mode: true` on non-mock servers, while server-level `--mock` mode stays open).
- **Persistent Hashed Client Tokens in SQLite:** Extend the existing `/data/sentinel_ledger.sqlite` database with a `tokens` table (storing SHA-256 token hashes, human labels, safe prefixes, and optional per-token daily/session USD caps) and non-breaking `transactions` columns (`token_id`, `budget_scope`) for per-token attribution and live zero-restart updates.
- **Simplified Shared-vs-Custom Three-Gate Budgeting:**
  - Tokens with no custom cap (`daily_budget_usd` and `session_budget_usd` unset) draw from the shared `--daily-budget` / `--session-budget` pool.
  - Tokens with a per-token cap configured are automatically exempt from the shared pool and enforced against their own cap(s).
  - A global absolute hard ceiling (`--max-daily-budget` / `SENTINEL_MAX_DAILY_BUDGET_USD`, defaulting fail-closed to `--daily-budget`, plus optional `--max-session-budget` / `SENTINEL_MAX_SESSION_BUDGET_USD`) caps combined live spend across all tokens so any token can be cut off if total usage hits the absolute ceiling.
- **Native Token Management CLI (`start.sh` & `python3 -m ai_sentinel token`):** Add `token create`, `token list`, `token set`, and `token revoke` commands operating directly on the persistent SQLite ledger (via `exec` on running containers or ephemeral volume mount when stopped) with zero HTTP admin attack surface.
- **Observability & OpenAPI Updates:** Expose `multi_tenant` and global cap metadata in `/health`, `/budget` (with caller-scoped token breakdown when authenticated), `/metrics`, and `/openapi.json` / `/docs`.

## Capabilities

### New Capabilities

*(None - extends the existing `ai-sentinel-service` capability.)*

### Modified Capabilities

- `ai-sentinel-service`: Adds opt-in multi-tenant client token authentication over standard OpenAI/Azure headers, three-gate budget enforcement (shared pool, per-token custom caps, global hard ceiling), caller-scoped budget observability, OpenAPI security documentation, and persistent token management CLI commands in `start.sh`.

## Impact

- **Modified Source Files:** `src/ai_sentinel/ledger.py`, `src/ai_sentinel/server.py`, `src/ai_sentinel/__main__.py`, `src/ai_sentinel/openapi.py`, `start.sh`, `README.md`.
- **Database Schema:** Additive, idempotent migration on existing `/data/sentinel_ledger.sqlite` (`tokens` table + nullable `token_id` and defaulted `budget_scope` columns on `transactions`). Existing ledger files remain compatible without manual migration.
- **Dependencies:** Zero new third-party dependencies (strictly Python standard library `secrets`, `hashlib`, `hmac`, `sqlite3`, `argparse`).
- **Backward Compatibility:** 100% backward compatible by default (`SENTINEL_MULTI_TENANT=false`). No client API changes; existing apps only replace their dummy `api_key` value when multi-tenancy is turned on.
