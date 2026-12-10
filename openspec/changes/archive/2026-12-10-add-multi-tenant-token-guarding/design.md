# Design

## Context

See `proposal.md` for motivation and scope. Grounded in OpenWiki [`openwiki/adr/ADR-0001-zero-dependency-containerized-cost-sentinel.md`](../../../openwiki/adr/ADR-0001-zero-dependency-containerized-cost-sentinel.md) and [`openwiki/architecture/ai-sentinel.md`](../../../openwiki/architecture/ai-sentinel.md):

- **Strict Single-Dependency Invariant (ADR-0001):** Runtime dependencies remain strictly Python 3.12 stdlib + `cryptography` (for upstream Fernet decryption). No auth middleware frameworks, no external token stores, and no third-party CLI packages.
- **Persistent SQLite WAL Store:** `/data/sentinel_ledger.sqlite` on the `ai_sentinel_data` volume is already shared across container restarts and accessed with `PRAGMA journal_mode=WAL;` and `timeout=10.0`.
- **Existing Standard CORS Headers:** `server.py` already permits `Authorization` and `api-key` headers, which OpenAI, Hugging Face, and Azure SDKs send natively.

## Goals / Non-Goals

**Goals:**
- Preserve 100% backward compatibility when `--multi-tenant` (`SENTINEL_MULTI_TENANT`) is unset/false.
- Enforce fail-closed HTTP `401` authentication on inference endpoints when `--multi-tenant` is enabled, using only standard `Authorization: Bearer` / `api-key` headers.
- Provide a zero-ambiguity shared-vs-custom budget model with a hard global ceiling across all tokens.
- Keep token management strictly local/CLI-driven (`python3 -m ai_sentinel token` + `./start.sh token`) with immediate live effect via SQLite WAL and zero HTTP admin surface.

**Non-Goals:**
- Per-token RPM limits (global `SENTINEL_RATE_LIMIT_RPM` remains sufficient to protect upstream rate quotas; avoids premature complexity per Ponytail Rung 1).
- HTTP admin endpoints or web UI for minting/revoking tokens (would introduce admin-secret bootstrap and web attack surface).
- Multi-currency conversion (all pricing and caps stay in USD matching `MODEL_PRICING`).
- Changing streaming token estimation (`server.py` SSE estimator stays out of scope for this change).

## Ponytail Decision Ladder Verification

- **Rung 1 (YAGNI):** Dropped a redundant `mode` (`shared|dedicated`) enum; presence of any per-token cap (`daily_budget_usd IS NOT NULL OR session_budget_usd IS NOT NULL`) directly defines exemption from the shared pool. Dropped HTTP admin APIs in favor of direct CLI access to SQLite.
- **Rung 2 (Reuse Existing Codebase):** Reuses existing SQLite WAL ledger (`ledger.py`), existing CORS headers (`Authorization`, `api-key` in `server.py`), and existing container wrapper (`start.sh`).
- **Rung 3 (Standard Library):** Uses `secrets.token_urlsafe(24)`, `hashlib.sha256`, `hmac.compare_digest`, `sqlite3`, and `argparse`. Zero new packages.
- **Rung 4 (Native Platform):** Uses `podman exec` / `docker exec` (with fallback to ephemeral `run --rm -v <volume>:/data`) in `start.sh` so SQLite WAL mediates live concurrent access between CLI and running container safely.

## Decisions

### 1. Schema & Zero-Downtime SQLite Migration (`ledger.py`)
- Add a `tokens` table in `_init_db()`:
  - `id INTEGER PRIMARY KEY AUTOINCREMENT`
  - `label TEXT NOT NULL UNIQUE`
  - `token_hash TEXT NOT NULL UNIQUE` (hex SHA-256 of raw token)
  - `token_prefix TEXT NOT NULL` (first 12 chars, e.g. `sk-snt-9f2a1`, for human identification)
  - `daily_budget_usd REAL` (`NULL` = no custom daily cap)
  - `session_budget_usd REAL` (`NULL` = no custom session cap)
  - `enabled INTEGER NOT NULL DEFAULT 1`
  - `created_at REAL NOT NULL`, `updated_at REAL NOT NULL`
- Idempotently migrate existing `transactions` tables via `PRAGMA table_info(transactions)`:
  - `ALTER TABLE transactions ADD COLUMN token_id INTEGER;`
  - `ALTER TABLE transactions ADD COLUMN budget_scope TEXT NOT NULL DEFAULT 'shared';`
  - Indexes: `idx_trans_token_time ON transactions(token_id, timestamp)` and `idx_trans_scope_time ON transactions(budget_scope, timestamp)`.
- **Alternative considered:** Storing tokens in a separate JSON/YAML file mounted into the container. Rejected because it requires host-path sync, file-watch reload logic, and split state away from transaction attribution.

### 2. Shared-vs-Custom Rule & Immutable Transaction `budget_scope`
- A token is **custom-capped** iff `daily_budget_usd IS NOT NULL OR session_budget_usd IS NOT NULL`; otherwise it belongs to the **shared pool**.
- Each recorded transaction stores `budget_scope = "custom"` or `"shared"` at write time.
- **Rationale:** If a token's cap is later edited (e.g., moved from custom back to shared), historical spend does not retroactively shift between buckets and corrupt the shared pool calculation; queries also stay fast without `JOIN`s.

### 3. Three-Gate Budget Check Order (`ledger.check_allowance`)
Under `multi_tenant=True` (with resolved `token_record`), `check_allowance` checks in order under `self.lock`:
1. **Global RPM:** existing 60-second sliding window (`max_rpm`).
2. **Global Hard Ceiling (all live spend, shared + custom combined):**
   - `all_daily_spend + est > max_daily_budget_usd` (where `max_daily_budget_usd` defaults to `daily_budget_usd` if unset -> fail-closed).
   - If `max_session_budget_usd is not None`: `all_session_spend + est > max_session_budget_usd`.
3. **Bucket Gate:**
   - **If custom-capped token:** check `token_daily_spend + est <= token.daily_budget_usd` (when set) and `token_session_spend + est <= token.session_budget_usd` (when set). Shared pool caps are bypassed.
   - **If shared-pool token:** check `shared_session_spend + est <= session_budget_usd` and `shared_daily_spend + est <= daily_budget_usd` (summing only `budget_scope = 'shared'` live rows).

### 4. Native Token Extraction & Mock Interaction (`server.py`)
- Extract candidate token via helper `_extract_client_token(headers)`:
  1. `Authorization` header starting with `Bearer ` (case-insensitive) -> stripped value.
  2. Fallback to `api-key` header -> stripped value.
- Generated token format: `sk-snt-{secrets.token_urlsafe(24)}` (32+ chars of entropy; `sk-` prefix ensures compatibility with OpenAI client wrappers that validate key prefixes).
- When `multi_tenant=True` and `default_mock=False`:
  - All POST inference endpoints validate token **before** budget or mock handling (so `X-Mock-Mode: true` requires a valid token and records mock attribution at `$0.00`).
  - `GET /budget` remains readable without auth for `./start.sh status` (returning aggregate totals only, zero token secrets), and appends a `"token": {...}` caller-scoped breakdown when a valid client token is supplied.
- When `default_mock=True` (server started with `--mock`): auth check is skipped when no token is provided so zero-setup mock runs remain frictionless; if a valid token IS provided, attribution still works.

### 5. CLI Architecture (`__main__.py` & `start.sh`)
- Detect `sys.argv[1] == "token"` in `ai_sentinel/__main__.py` and dispatch to a dedicated stdlib subcommand handler (`token create|list|set|revoke`) using `--data-dir` / `SENTINEL_DATA_DIR` (default `/data`) without starting the HTTP server or decrypting upstream keys.
- In `start.sh`:
  - Add `--multi-tenant`, `--max-daily-budget <usd>`, `--max-session-budget <usd>` flags wired to `SENTINEL_MULTI_TENANT`, `SENTINEL_MAX_DAILY_BUDGET_USD`, `SENTINEL_MAX_SESSION_BUDGET_USD`.
  - Add `token` subcommand forwarding remaining arguments to `$RT exec "$CONTAINER_NAME" python3 -m ai_sentinel token ...` when the container is running, or `$RT run --rm -v "${DATA_VOLUME}:/data" "$IMAGE" token ...` when stopped.

## Risks / Trade-offs

- **[SQLite concurrent write contention between `start.sh token` CLI and running proxy]** → Both use WAL mode + `timeout=10.0` + short transactions, making lock collisions practically nonexistent at local proxy scale.
- **[Operator creates a custom-capped token larger than default global ceiling without setting `--max-daily-budget`]** → System fails closed at `max_daily_budget_usd` (safe default), and `token create`/`token set` prints a clear stderr notice reminding the operator to ensure `--max-daily-budget` covers custom-capped totals.
- **[Existing deployments enabling `--multi-tenant` break apps still sending `sentinel-local`]** → Expected and desired security behavior; flag defaults to `false` so opt-in is explicit and reversible with a single restart.

## Migration Plan

1. Rebuild container image (`./start.sh build`).
2. Keep running in legacy mode (`./start.sh replace`) or provision tokens first via `./start.sh token create <app-label> [--daily ...]`.
3. Enable guarding via `./start.sh replace --multi-tenant --daily-budget 2.00 --max-daily-budget 5.00`.
4. Rollback: restart without `--multi-tenant` (existing SQLite schema additions are strictly additive and harmless in single-tenant mode).
