# Spec Delta

## ADDED Requirements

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

## MODIFIED Requirements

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
