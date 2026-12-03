## Why

Downstream research workloads (such as the Semantic Collapse Counter-Study replicating Kong et al., 2026) require OpenAI- and Azure-compatible `/v1/embeddings` calls (specifically `text-embedding-3-large` and `text-embedding-3-small`) alongside chat completions through `ai-sentinel` for zero-key-leakage credential isolation and unified spend tracking. Additionally, fresh Python 3.12 container builds with current `cryptography` fail at startup because `FernetKeyManager` passes standard `base64.b64encode` (containing `+`) instead of RFC 4648 `base64.urlsafe_b64encode`.

## What Changes

- Fix `FernetKeyManager` in `src/ai_sentinel/crypto.py` to use `base64.urlsafe_b64encode` (identical 32-byte key material, compatible with current `cryptography`) and add `DEFAULT_EMBEDDING_MODEL` (`default_embedding_model`, default `text-embedding-3-large`).
- Add `text-embedding-3-large` (`$0.13 / 1M` prompt tokens) and `text-embedding-3-small` (`$0.02 / 1M` prompt tokens) to `MODEL_PRICING` in `src/ai_sentinel/ledger.py`, and exclude `is_mock=True` transactions from the live RPM window so fast CI mock suites do not self-throttle while live spend ceilings remain strictly fail-closed.
- Implement `POST /v1/embeddings`, `POST /hf/v1/embeddings`, and `POST /openai/deployments/{deployment}/embeddings` in `src/ai_sentinel/server.py` supporting single-string and batch list inputs, Azure/OpenAI/HuggingFace upstream URL routing, deterministic SHA-256 unit-normalized mock vectors respecting model dimension and optional `dimensions`, ledger token/cost recording, and exposure in `/health` and `/v1/models`.
- Extend unit, integration, and live rootless Podman container E2E tests plus `README.md`.

## Capabilities

### Modified Capabilities
- `ai-sentinel-service`: Add OpenAI/Azure/HuggingFace `/v1/embeddings` proxying, deterministic mock embeddings, embedding cost pricing, mock RPM isolation, and `urlsafe_b64encode` Fernet compatibility.

## Impact

- Modified files: `src/ai_sentinel/crypto.py`, `src/ai_sentinel/ledger.py`, `src/ai_sentinel/server.py`, `tests/test_crypto.py`, `tests/test_ledger.py`, `tests/test_server.py`, `tests/test_server_ledger_integration.py`, `tests/test_container.py`, `README.md`.
- Zero new third-party dependencies (strictly Python stdlib + existing `cryptography`, preserving ADR-0001).
