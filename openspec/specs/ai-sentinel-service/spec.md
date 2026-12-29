# ai-sentinel-service Specification

## Purpose
Self-contained, low-overhead HTTP proxy providing in-memory Fernet key decryption, token and spend budget enforcement, rate limiting, and test mock replay.

## Requirements

### Requirement: In-Memory Fernet Key Decryption
The system SHALL never embed a hardcoded Fernet encryption key or personal upstream endpoint in source code or tests. When decrypting an encrypted key file on startup, the system SHALL obtain the Fernet key exclusively from an explicit constructor argument or the `SENTINEL_FERNET_KEY` environment variable (supporting both standard 44-byte URL-safe base64 keys and raw 32-byte keys normalized via `base64.urlsafe_b64encode`), decrypt the key file strictly in memory without writing plaintext secrets to disk, and default to portable `UPSTREAM_PROVIDER=openai` (`https://api.openai.com`) while requiring an explicit `UPSTREAM_ENDPOINT` for `azure`.

#### Scenario: Successful key decryption on startup
- **WHEN** the sentinel service starts up with `SENTINEL_FERNET_KEY` and a valid Fernet-encrypted key file at `/keys/oai_key.enc`
- **THEN** it SHALL decrypt the secret into memory and set the upstream client authentication headers

#### Scenario: Missing or unreadable key file or unset SENTINEL_FERNET_KEY
- **WHEN** the key file is missing or `SENTINEL_FERNET_KEY` is unset and no `UPSTREAM_API_KEY` is configured
- **THEN** `decrypt_bytes`/`decrypt_file` SHALL raise `ValueError` or `FileNotFoundError`, and startup SHALL log an explicit configuration notice and restrict operations strictly to mock mode (preserving multi-tenant `401` enforcement when `--multi-tenant` is active)

### Requirement: OpenAI and Azure Compatible Chat Completions Proxy
The system SHALL expose `/v1/chat/completions` and `/openai/deployments/{deployment_id}/chat/completions` endpoints that accept standard OpenAI JSON payloads and forward them to the configured upstream provider.

#### Scenario: Non-streaming completion forwarding
- **WHEN** a valid POST request with `stream: false` is received
- **THEN** the sentinel SHALL check budgets, dispatch upstream, record token usage in the ledger, and return the upstream response

#### Scenario: Streaming completion forwarding
- **WHEN** a valid POST request with `stream: true` is received
- **THEN** the sentinel SHALL stream Server-Sent Events (SSE) back to the client in real-time, monitor token counts, and record the final usage in the ledger

### Requirement: Fail-Closed Spend Budgeting & Rate Limiting
The system SHALL track cumulative token consumption and spending in a persistent SQLite ledger, enforcing session ceilings, daily limits, and rate limits.

#### Scenario: Request within budget
- **WHEN** a request arrives and total spend is below the session and daily limits
- **THEN** the request SHALL be permitted and forwarded upstream

#### Scenario: Budget ceiling exceeded
- **WHEN** a request arrives after cumulative spend has reached or exceeded the configured limit
- **THEN** the sentinel SHALL block upstream dispatch, return HTTP 429 Too Many Requests, and provide a JSON explanation detailing the budget limit

### Requirement: Zero-Cost Development Mock Mode
The system SHALL provide a mock replay mode that intercepts chat completion and embedding requests and returns realistic deterministic responses instantly without making outbound network calls or consuming live RPM quota.

#### Scenario: Mock header specified
- **WHEN** a request contains the header `X-Mock-Mode: true`
- **THEN** the sentinel SHALL return a mock completion or mock embedding immediately with $0.00 spend, zero network traffic, and zero consumption of the live RPM sliding window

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

### Requirement: Containerized Execution
The system SHALL run inside a rootless Podman/Docker container listening on port 8088.

#### Scenario: Container startup and health probe
- **WHEN** the container is launched via `podman run` with key and data volumes mounted
- **THEN** the container SHALL bind port 8088 and respond with HTTP 200 on `/health`

### Requirement: OpenAI and Azure Compatible Embeddings Proxy
The system SHALL expose `POST /v1/embeddings`, `POST /hf/v1/embeddings`, and `POST /openai/deployments/{deployment_id}/embeddings` accepting single-string or string-list `input` payloads and forwarding them upstream to Azure, OpenAI, or Hugging Face with fail-closed budget enforcement and SQLite ledger accounting.

#### Scenario: Live embedding upstream routing and ledger accounting
- **WHEN** a valid POST request arrives at `/v1/embeddings` or `/openai/deployments/{deployment_id}/embeddings` under an active budget
- **THEN** the sentinel SHALL dispatch to the provider-specific embeddings URL with decrypted credentials, record `usage.prompt_tokens` (falling back to `usage.total_tokens`) using embedding model pricing, and return the OpenAI-compatible JSON payload

#### Scenario: Budget ceiling blocks live embeddings with HTTP 429
- **WHEN** a live embedding request arrives after cumulative spend exceeds the configured session or daily ceiling
- **THEN** the sentinel SHALL block upstream dispatch and return HTTP 429 with `error.code == "budget_limit"`

#### Scenario: Deterministic mock embeddings with model dimensions
- **WHEN** an embedding request runs in mock mode (`X-Mock-Mode: true` or `default_mock=True`) with single or batch `input`
- **THEN** the sentinel SHALL return deterministic SHA-256-seeded unit-normalized vectors matching the requested `dimensions` or model default (`3072` for `text-embedding-3-large`, `1536` for `text-embedding-3-small`) at `$0.00` cost

### Requirement: URL-Safe Fernet Key Derivation Compatibility
`FernetKeyManager` SHALL encode raw 32-byte Fernet keys using `base64.urlsafe_b64encode` so identical encrypted key files decrypt reliably across both legacy and current `cryptography` releases inside fresh containers.

#### Scenario: Cross-version Fernet decryption compatibility
- **WHEN** a token encrypted with the established 32-byte key is decrypted by `FernetKeyManager` under current `cryptography`
- **THEN** decryption succeeds identically without raising `ValueError`

### Requirement: Container Lifecycle Start Script CLI
The repository SHALL provide an executable `start.sh` script supporting `start`, `stop`, `replace`, `build`, `status`, `logs`, `token`, and `help` subcommands with `--daemon`/`--foreground`, `--build`, `--mock`, `--dry-run`, `--multi-tenant`, `--max-daily-budget`, `--max-session-budget`, and runtime budget/model/key-file flags across Podman and Docker, defaulting `DEFAULT_MODEL` to `gpt-4o-mini` and forwarding `UPSTREAM_API_KEY`, `SENTINEL_FERNET_KEY`, and `SENTINEL_MODEL_PRICING_JSON` by variable name (never leaking values into argv).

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

### Requirement: Ordered First-Match Multi-Endpoint Upstream Routing
The proxy SHALL support optional named `upstreams` and ordered, top-to-bottom first-match-wins `routes` (`fnmatch` glob patterns including catch-all `*`) configured via `SENTINEL_ROUTES_FILE` or `SENTINEL_ROUTES_JSON`, with the existing `.env` upstream registered automatically as the built-in `default` upstream. `start.sh` SHALL auto-mount each referenced `.enc` `key_file` read-only into the container without mounting `$HOME`, and endpoints/keys SHALL never appear in `/health`, `/openapi.json`, `/docs`, or `--dry-run`.

#### Scenario: Evaluating first-match-wins rules with catch-all default and auto-mounted Fernet keys
- **WHEN** `routes` lists `{"match": "gpt-4o-mini-tts", "upstream": "azure-tts"}` before `{"match": "*", "upstream": "default"}`
- **THEN** `gpt-4o-mini-tts` dispatches to `azure-tts` with its own endpoint, `api_version`, and Fernet-decrypted key, `tts-hd` and chat models match `*` and dispatch to `default`, earlier rules always win over later rules, and `GET /health` exposes only `route_count` and pattern names without leaking URLs or keys

### Requirement: OpenAI and Azure Compatible Audio Speech Proxy with Budget Accounting
The proxy SHALL expose `POST /v1/audio/speech` and `POST /openai/deployments/{deployment}/audio/speech` under the existing multi-tenant auth, RPM limiter, and three-gate budget enforcement. Live requests SHALL forward `model`, `input`, `voice`, `instructions`, `response_format`, and `speed` to the resolved upstream target, return binary audio (`audio/mpeg` by default), and record spend in `CostLedger` using built-in TTS pricing (`gpt-4o-mini-tts`, `tts`/`tts-1`, `tts-hd`/`tts-1-hd`). Mock requests SHALL return valid silent MP3 audio at `$0.00` spend.

#### Scenario: Proxying live and mock audio speech requests with spend recording
- **WHEN** an authorized client sends `POST /v1/audio/speech` for `gpt-4o-mini-tts` or `tts-hd`
- **THEN** mock mode returns valid `audio/mpeg` bytes at `$0.00` spend, live mode forwards the payload to the routed upstream and returns binary audio while recording non-zero USD spend in `/budget`, and requests exceeding budget or missing valid tokens under multi-tenant mode fail closed with `429` or `401`
