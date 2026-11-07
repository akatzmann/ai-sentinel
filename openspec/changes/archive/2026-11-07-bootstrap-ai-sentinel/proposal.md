# Proposal: Bootstrap AI Sentinel Service & Podman Container

## Why
AI application development and automated test suites carry high risks of accidental token exhaustion, runaway billing loops, and credential exposure. Existing proxy solutions like LiteLLM introduce complex supply-chain attack surfaces and excessive dependency weight. 

To eliminate credential leakage and enforce strict spend ceilings, we need a lightweight, self-contained AI Sentinel proxy packaged as a Podman container. It decrypts Fernet-encrypted keys in-memory, proxies OpenAI/Azure/HuggingFace requests, monitors token budgets in a persistent SQLite ledger, and provides instant zero-cost mock replaying for development test suites.

## What Changes
1. **Fernet Key Decryption Module:** Secure in-memory decryption of `oai_key.enc` using the proven Fernet mechanism from `libs/gpt4o.py`. Raw keys are never written to disk or exposed to downstream clients.
2. **Minimalist Reverse Proxy Server:** A zero-dependency Python proxy using `http.server` supporting both non-streaming and Server-Sent Event (SSE) streaming chat completions for standard OpenAI, Azure OpenAI, and Hugging Face router endpoints.
3. **Spend & Token Ledger Engine:** SQLite-backed tracking of prompt and completion tokens, session limits, daily spending ceilings, and leaky-bucket rate limiting with fail-closed cutoffs.
4. **Mock / Development Air-Gap Mode:** Built-in fixture response generation for test runs (`X-Mock-Mode: true`) ensuring zero API cost and deterministic outputs during development testing.
5. **Containerization & Deployment:** Multi-stage `Containerfile` optimized for rootless Podman execution with read-only key volume mounting, health probes, and metrics endpoints (`/health`, `/budget`, `/metrics`).
6. **Showcase Documentation & Static Pages Showcase:** Complete `README.md` with usage instructions, Docker/Podman run commands, and static showcase documentation.

## Capabilities

### New Capabilities
- `ai-sentinel-service`: Self-contained HTTP proxy with in-memory Fernet decryption, fail-closed spend limits, streaming pass-through, and SQLite audit ledger.

## Impact
- **Security:** Zero risk of downstream key leakage; clients authenticate to the local Sentinel proxy while upstream keys remain isolated inside the container.
- **Cost:** Guarantees hard spend limits ($0.10/session, $1.00/day) with instant fallback to zero-cost mock mode during automated testing.
- **Portability:** Fully containerized for Podman/Docker, deployable locally or on external servers.
