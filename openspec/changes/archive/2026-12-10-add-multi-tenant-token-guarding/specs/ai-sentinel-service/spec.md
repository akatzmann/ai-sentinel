# Spec Delta

## ADDED Requirements

### Requirement: Opt-In Multi-Tenant Client Token Authentication
The system SHALL support a `SENTINEL_MULTI_TENANT` environment variable and `--multi-tenant` CLI flag (default `false`) that gates inference endpoints behind persistent client tokens presented through standard OpenAI/HuggingFace (`Authorization: Bearer <token>`) or Azure (`api-key: <token>`) HTTP headers without introducing new client APIs.

#### Scenario: Legacy single-tenant mode remains backward compatible by default
- **WHEN** the service runs with `--multi-tenant` omitted or `SENTINEL_MULTI_TENANT=false`
- **THEN** chat completion and embedding requests with missing or arbitrary dummy `Authorization` / `api-key` headers SHALL continue to succeed using the shared session and daily budgets identically to prior behavior

#### Scenario: Multi-tenant mode rejects missing, unknown, or revoked tokens with HTTP 401
- **WHEN** `--multi-tenant` is enabled on a live server (`default_mock=false`) and a POST request arrives at `/v1/chat/completions`, `/hf/v1/chat/completions`, `/openai/deployments/{deployment}/chat/completions`, `/v1/embeddings`, `/hf/v1/embeddings`, or `/openai/deployments/{deployment}/embeddings` with a missing, unrecognized, or revoked token
- **THEN** the sentinel SHALL reject the request before upstream dispatch with HTTP `401 Unauthorized` and an OpenAI-compatible JSON error (`error.type == "authentication_error"`, `error.code == "invalid_api_key"`)

#### Scenario: Valid token authenticates natively via Bearer or Azure api-key header
- **WHEN** `--multi-tenant` is enabled and a POST inference request carries an active registered token in either `Authorization: Bearer <token>` or `api-key: <token>`
- **THEN** the sentinel SHALL authenticate the token using constant-time SHA-256 hash matching, attribute recorded ledger transactions to that `token_id`, and never expose raw token values or hashes in HTTP responses or logs

#### Scenario: Per-request mock header still requires authentication under multi-tenant mode
- **WHEN** `--multi-tenant` is enabled on a server started without explicit `--mock` and a request sends `X-Mock-Mode: true` without a valid active token
- **THEN** the sentinel SHALL return HTTP `401 Unauthorized`; when a valid active token within active budget limits is supplied with `X-Mock-Mode: true`, the sentinel SHALL return the deterministic `$0.00` mock response attributed to that token

#### Scenario: Missing key fallback preserves fail-closed multi-tenant auth
- **WHEN** `--multi-tenant` is enabled without explicit `--mock` and `/keys/oai_key.enc` is missing or unreadable
- **THEN** the sentinel SHALL still enforce HTTP `401 Unauthorized` on unauthenticated inference requests rather than silently disabling multi-tenant authentication

#### Scenario: Explicit server-level mock mode stays open for zero-setup testing
- **WHEN** the server itself is explicitly started with `--mock` (`SENTINEL_DEFAULT_MOCK=true`), even with `--multi-tenant` enabled
- **THEN** requests without a client token SHALL still be permitted in mock mode

### Requirement: Three-Gate Multi-Tenant Budget Enforcement
When multi-tenant guarding is enabled, the system SHALL enforce USD spend limits across three gates: per-token caps for custom-capped tokens, the shared daily/session pool for tokens without custom caps, and a fail-closed global absolute ceiling (`--max-daily-budget`, defaulting to `--daily-budget`, plus optional `--max-session-budget`) across all tokens combined.

#### Scenario: Tokens without custom caps share the default pool
- **WHEN** tokens T1, T2, and T3 are created without custom daily or session caps under `--daily-budget 2.00 --session-budget 2.00 --max-daily-budget 5.00`
- **THEN** their combined live spend SHALL be counted against the shared `$2.00` daily and session pool, and once their combined spend reaches `$2.00`, subsequent requests from any of T1, T2, or T3 SHALL be blocked with HTTP `429` (`error.code == "budget_limit"`)

#### Scenario: Token with a custom cap is exempt from the shared pool
- **WHEN** token T4 is configured with a custom cap (`--daily 5.00`) under `--daily-budget 2.00 --max-daily-budget 5.00` and shared tokens T1-T3 have spent `$2.00` (exhausting the shared pool)
- **THEN** T4 SHALL still be permitted to spend up to the remaining `$3.00` of the `$5.00` global ceiling without being blocked by the exhausted `$2.00` shared pool

#### Scenario: Global absolute ceiling cuts off both shared and custom-capped tokens
- **WHEN** token T4 (`--daily 5.00`) spends `$4.00` under `--daily-budget 2.00 --max-daily-budget 5.00`
- **THEN** shared tokens T1-T3 SHALL only be permitted to spend `$1.00` more before the `$5.00` global hard ceiling blocks all further live requests across T1, T2, T3, and T4 with HTTP `429` (`error.code == "budget_limit"`)

#### Scenario: Global ceiling defaults fail-closed to daily budget when unset
- **WHEN** `--max-daily-budget` (`SENTINEL_MAX_DAILY_BUDGET_USD`) is not explicitly set and a custom-capped token has `--daily 5.00` under `--daily-budget 2.00`
- **THEN** the global absolute ceiling SHALL default to `$2.00`, blocking combined spend beyond `$2.00` fail-closed

#### Scenario: Historical budget scope remains immutable after token budget changes
- **WHEN** a custom-capped token records live spend and is later switched back to the shared pool (clearing its custom caps)
- **THEN** its prior `budget_scope == "custom"` transactions SHALL continue counting toward the global ceiling without retroactively consuming the shared pool quota

### Requirement: Persistent Token Management CLI
The system SHALL provide a zero-HTTP-surface token management CLI (`python3 -m ai_sentinel token` and `./start.sh token`) operating directly on the persistent SQLite database so tokens can be created, listed, updated, and revoked with immediate live effect and zero container restarts.

#### Scenario: Create persistent token with hashed storage and one-time plaintext output
- **WHEN** `token create <label> [--daily <usd>] [--session <usd>]` is executed
- **THEN** the CLI SHALL generate a cryptographically random `sk-snt-...` token, persist only its SHA-256 hash, prefix, label, and optional USD caps in SQLite, print the raw token once to stdout, and exit 0

#### Scenario: List and update token budgets live without restart
- **WHEN** `token list` or `token set <label> --daily <usd|shared> --session <usd|shared>` is executed against an active SQLite ledger
- **THEN** `token list` SHALL display token labels, prefixes, scopes (`shared` or `custom`), caps, enabled states, and rolling 24h spend without exposing raw tokens or hashes, and `token set` SHALL take effect immediately on the next request to the running proxy

#### Scenario: Revoke token preserves historical audit records
- **WHEN** `token revoke <label>` is executed
- **THEN** the token SHALL be marked `enabled = 0` so subsequent requests immediately fail with HTTP `401` while existing rows in `transactions` retain their `token_id` attribution

## MODIFIED Requirements

### Requirement: Health and Metrics Observability Endpoints
The system SHALL expose `GET /health`, `GET /budget`, `GET /metrics`, and `GET /v1/models` endpoints reporting health (including `multi_tenant` status), default chat and embedding models, spend budgets (including global ceilings, shared-pool spend, and caller-scoped token budget when a valid client token is presented), and model/token usage breakdowns without exposing token secrets.

#### Scenario: Query budget status
- **WHEN** a GET request is sent to `/budget`
- **THEN** the service SHALL return a JSON payload preserving `session_spend_usd`, `session_budget_usd`, `session_remaining_usd`, `daily_spend_usd`, `daily_budget_usd`, `daily_remaining_usd`, `max_rpm`, and transaction counts, plus `multi_tenant`, `max_daily_budget_usd`, `max_session_budget_usd`, `shared_daily_spend_usd`, and `shared_session_spend_usd`

#### Scenario: Authenticated caller queries own token budget
- **WHEN** `--multi-tenant` is enabled and a GET request to `/budget` includes a valid client token in `Authorization: Bearer <token>` or `api-key: <token>`
- **THEN** the response SHALL include a `token` object reporting that caller's `label`, `scope` (`"shared"` or `"custom"`), `daily_spend_usd`, `daily_budget_usd`, `daily_remaining_usd`, `session_spend_usd`, `session_budget_usd`, and `session_remaining_usd` without exposing other tokens' secrets; if an explicit invalid or revoked token header is sent, `/budget` SHALL return HTTP `401 Unauthorized`

#### Scenario: Query health and model catalog with embeddings
- **WHEN** GET requests are sent to `/health` and `/v1/models`
- **THEN** `/health` SHALL include `default_embedding_model` and `multi_tenant`, and `/v1/models` SHALL include `text-embedding-3-large` and `text-embedding-3-small`

### Requirement: Container Lifecycle Start Script CLI
The repository SHALL provide an executable `start.sh` script supporting `start`, `stop`, `replace`, `build`, `status`, `logs`, `token`, and `help` subcommands with `--daemon`/`--foreground`, `--build`, `--mock`, `--dry-run`, `--multi-tenant`, `--max-daily-budget`, `--max-session-budget`, and runtime budget/model/key-file flags across Podman and Docker.

#### Scenario: Help output documents subcommands and flags
- **WHEN** `./start.sh help` or `./start.sh --help` is invoked
- **THEN** it exits 0 and prints usage covering `start`, `stop`, `replace`, `build`, `status`, `logs`, `token`, `--daemon`, `--foreground`, `--multi-tenant`, `--max-daily-budget`, `--max-session-budget`, and budget/model flags

#### Scenario: Replace recreates running container cleanly
- **WHEN** `./start.sh replace --mock --name <test-name> --port <test-port>` is executed while a prior container with that name exists or does not exist
- **THEN** the script stops any existing container, starts a fresh `--rm` container on the requested port, and subsequent `status` reports healthy while `stop` removes it cleanly

#### Scenario: Dry-run emits exact container invocation without executing
- **WHEN** `./start.sh start --dry-run --foreground --model gpt-6.1-sol --session-budget 5.00 --max-rpm 300 --mock` is executed
- **THEN** it exits 0 and prints the exact container run command with `--rm`, `DEFAULT_MODEL=gpt-6.1-sol`, `SENTINEL_SESSION_BUDGET_USD=5.00`, `SENTINEL_RATE_LIMIT_RPM=300`, and no `-d` flag

#### Scenario: Dry-run emits exact container invocation including multi-tenant flags
- **WHEN** `./start.sh start --dry-run --foreground --multi-tenant --daily-budget 2.00 --max-daily-budget 5.00 --max-session-budget 5.00 --mock` is executed
- **THEN** it exits 0 and prints the exact container run command with `SENTINEL_MULTI_TENANT=true`, `SENTINEL_DAILY_BUDGET_USD=2.00`, `SENTINEL_MAX_DAILY_BUDGET_USD=5.00`, `SENTINEL_MAX_SESSION_BUDGET_USD=5.00`, and no `-d` flag

#### Scenario: Token subcommand routes to running container or ephemeral volume run
- **WHEN** `./start.sh token <create|list|set|revoke> ...` is executed
- **THEN** it SHALL dispatch to `exec` on the running `$CONTAINER_NAME` container if active, or run an ephemeral `--rm` container mounting `$DATA_VOLUME:/data` if stopped, with `--dry-run` printing the exact runtime command without executing it

### Requirement: Self-Documenting OpenAPI Specification, Root Index, and Offline Docs UI
The system SHALL expose `GET /`, `GET /openapi.json`, and `GET /docs` (including `/docs/`) generated from a single stdlib route catalog with zero external runtime or CDN dependencies, documenting optional multi-tenant Bearer/Azure API-key authentication and `401` error responses.

#### Scenario: Root endpoint returns compact discovery index
- **WHEN** a GET request is sent to `/`
- **THEN** the sentinel SHALL return HTTP 200 JSON containing `service`, `version`, `provider`, `default_model`, `default_embedding_model`, `multi_tenant`, `docs` (`"/docs"`), `openapi` (`"/openapi.json"`), and an `endpoints` list matching every route documented in `/openapi.json`

#### Scenario: OpenAPI endpoint returns valid OpenAPI 3.1 schema
- **WHEN** a GET request is sent to `/openapi.json`
- **THEN** the sentinel SHALL return HTTP 200 JSON with `openapi: "3.1.0"`, `info`, `tags`, `components` (including `securitySchemes` for `BearerAuth` and `ApiKeyAuth`), and `paths` covering all discovery, observability, chat completion, and embedding routes including `X-Mock-Mode`, `401` responses, and active runtime default models

#### Scenario: Docs endpoint serves offline interactive HTML reference
- **WHEN** a GET request is sent to `/docs` or `/docs/`
- **THEN** the sentinel SHALL return HTTP 200 `text/html; charset=utf-8` containing a self-contained browser UI that fetches `/openapi.json`, makes zero external CDN script/stylesheet references, and defaults `X-Mock-Mode: true` on interactive `POST` requests
