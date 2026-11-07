# Capability: AI Sentinel Service

## Purpose
Self-contained, low-overhead HTTP proxy providing in-memory Fernet key decryption, token and spend budget enforcement, rate limiting, and test mock replay.

## ADDED Requirements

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
The system SHALL provide a mock replay mode that intercepts requests and returns realistic chat completions instantly without making outbound network calls.

#### Scenario: Mock header specified
- **WHEN** a request contains the header `X-Mock-Mode: true`
- **THEN** the sentinel SHALL return a mock completion immediately with $0.00 spend and zero network traffic

### Requirement: Health and Metrics Observability Endpoints
The system SHALL expose `GET /health`, `GET /budget`, and `GET /metrics` endpoints for health checks and usage auditing.

#### Scenario: Query budget status
- **WHEN** a GET request is sent to `/budget`
- **THEN** the service SHALL return a JSON payload with total spend, prompt tokens, completion tokens, request count, and remaining session allowance

### Requirement: Containerized Execution
The system SHALL run inside a rootless Podman/Docker container listening on port 8088.

#### Scenario: Container startup and health probe
- **WHEN** the container is launched via `podman run` with key and data volumes mounted
- **THEN** the container SHALL bind port 8088 and respond with HTTP 200 on `/health`
