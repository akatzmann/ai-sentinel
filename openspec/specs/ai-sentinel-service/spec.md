# ai-sentinel-service Specification

## Purpose
Self-contained, low-overhead HTTP proxy providing in-memory Fernet key decryption, token and spend budget enforcement, rate limiting, and test mock replay.

## Requirements

### Requirement: In-Memory Fernet Key Decryption
The system SHALL read an encrypted key file on startup, decrypt it in-memory using the established Fernet key derivation, and inject upstream credentials without writing plain secrets to disk or returning them to clients.

#### Scenario: Successful key decryption on startup
- **WHEN** the sentinel service starts up with a valid Fernet-encrypted key file at `/keys/oai_key.enc`
- **THEN** it SHALL decrypt the secret into memory and set the upstream client authentication headers

#### Scenario: Missing or unreadable key file
- **WHEN** the key file is missing and no fallback plaintext key is configured
- **THEN** the service SHALL log an explicit configuration error and restrict operations strictly to mock mode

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
The system SHALL expose `GET /health`, `GET /budget`, `GET /metrics`, and `GET /v1/models` endpoints reporting health, default chat and embedding models, spend budgets, and model usage breakdowns.

#### Scenario: Query budget status
- **WHEN** a GET request is sent to `/budget`
- **THEN** the service SHALL return a JSON payload with total spend, prompt tokens, completion tokens, request count, and remaining session allowance

#### Scenario: Query health and model catalog with embeddings
- **WHEN** GET requests are sent to `/health` and `/v1/models`
- **THEN** `/health` SHALL include `default_embedding_model` and `/v1/models` SHALL include `text-embedding-3-large` and `text-embedding-3-small`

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
The repository SHALL provide an executable `start.sh` script supporting `start`, `stop`, `replace`, `build`, `status`, `logs`, and `help` subcommands with `--daemon`/`--foreground`, `--build`, `--mock`, `--dry-run`, and runtime budget/model/key-file flags across Podman and Docker.

#### Scenario: Help output documents subcommands and flags
- **WHEN** `./start.sh help` or `./start.sh --help` is invoked
- **THEN** it exits 0 and prints usage covering `start`, `stop`, `replace`, `build`, `status`, `logs`, `--daemon`, `--foreground`, and budget/model flags

#### Scenario: Replace recreates running container cleanly
- **WHEN** `./start.sh replace --mock --name <test-name> --port <test-port>` is executed while a prior container with that name exists or does not exist
- **THEN** the script stops any existing container, starts a fresh `--rm` container on the requested port, and subsequent `status` reports healthy while `stop` removes it cleanly

#### Scenario: Dry-run emits exact container invocation without executing
- **WHEN** `./start.sh start --dry-run --foreground --model gpt-6.1-sol --session-budget 5.00 --max-rpm 300 --mock` is executed
- **THEN** it exits 0 and prints the exact container run command with `--rm`, `DEFAULT_MODEL=gpt-6.1-sol`, `SENTINEL_SESSION_BUDGET_USD=5.00`, `SENTINEL_RATE_LIMIT_RPM=300`, and no `-d` flag

### Requirement: Self-Documenting OpenAPI Specification, Root Index, and Offline Docs UI
The system SHALL expose `GET /`, `GET /openapi.json`, and `GET /docs` (including `/docs/`) generated from a single stdlib route catalog with zero external runtime or CDN dependencies.

#### Scenario: Root endpoint returns compact discovery index
- **WHEN** a GET request is sent to `/`
- **THEN** the sentinel SHALL return HTTP 200 JSON containing `service`, `version`, `provider`, `default_model`, `default_embedding_model`, `docs` (`"/docs"`), `openapi` (`"/openapi.json"`), and an `endpoints` list matching every route documented in `/openapi.json`

#### Scenario: OpenAPI endpoint returns valid OpenAPI 3.1 schema
- **WHEN** a GET request is sent to `/openapi.json`
- **THEN** the sentinel SHALL return HTTP 200 JSON with `openapi: "3.1.0"`, `info`, `tags`, `components`, and `paths` covering all discovery, observability, chat completion, and embedding routes including `X-Mock-Mode` and active runtime default models

#### Scenario: Docs endpoint serves offline interactive HTML reference
- **WHEN** a GET request is sent to `/docs` or `/docs/`
- **THEN** the sentinel SHALL return HTTP 200 `text/html; charset=utf-8` containing a self-contained browser UI that fetches `/openapi.json`, makes zero external CDN script/stylesheet references, and defaults `X-Mock-Mode: true` on interactive `POST` requests
