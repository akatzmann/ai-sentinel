# Design: Add Embeddings Proxy (`add-embeddings-proxy`)

## Grounding & OpenWiki References
- **ADR-0001 (`openwiki/adr/ADR-0001-zero-dependency-containerized-cost-sentinel.md`):** Zero third-party proxy bloat; strictly Python stdlib + `cryptography`.
- **Architecture (`openwiki/architecture/ai-sentinel.md`):** Preserves upstream key isolation, fail-closed SQLite WAL spend protection, and zero-cost mock mode.

## Ponytail Decision Ladder
- **Rung 2 (Reuse existing dispatch & ledger):** Reuse `SentinelRequestHandler`'s budget check, `record_transaction`, and `urllib.request` upstream dispatch helper patterns rather than introducing a parallel HTTP framework.
- **Rung 3 (Stdlib deterministic mock vectors):** Generate deterministic unit-normalized mock embedding vectors via `hashlib.sha256` + `struct`/`math` (zero `numpy` dependency inside the lean container).
- **Protected Non-Negotiables:** Preserve `test_3_fail_closed_on_budget_exceeded` (live spend exhaustion still returns HTTP 429 even when `default_mock=True`), while keeping `is_mock=True` calls out of `self.request_timestamps` so fast mock CI loops never self-throttle on live RPM.

## Key Implementation Details
1. **`src/ai_sentinel/crypto.py`:**
   - Switch `base64.b64encode` -> `base64.urlsafe_b64encode` (mathematically identical 32-byte key material; fixes `cryptography` >= 44 container boot crash).
   - Add `default_embedding_model: str = "text-embedding-3-large"` to `UpstreamConfig` resolved from `DEFAULT_EMBEDDING_MODEL`.
2. **`src/ai_sentinel/ledger.py`:**
   - Add `"text-embedding-3-large": {"prompt": 0.13, "completion": 0.0}` and `"text-embedding-3-small": {"prompt": 0.02, "completion": 0.0}` to `MODEL_PRICING`.
   - In `record(..., is_mock=True)`, skip appending to `self.request_timestamps` so mock traffic does not exhaust live RPM.
3. **`src/ai_sentinel/server.py`:**
   - Route `POST /v1/embeddings`, `POST /hf/v1/embeddings`, and `POST /openai/deployments/{deployment}/embeddings`.
   - Validate `input` (`str` or non-empty `list[str]`), default model to `config.default_embedding_model` (or Azure path deployment).
   - Upstream URL mapping:
     - `azure`: `{endpoint}/openai/deployments/{model}/embeddings?api-version={api_version}` (`api-key`)
     - `huggingface`: `https://router.huggingface.co/v1/embeddings` (`Authorization: Bearer`)
     - `openai`: `{endpoint}/v1/embeddings` (`Authorization: Bearer`)
   - Deterministic mock vector helper `_deterministic_mock_embedding(text: str, dims: int) -> list[float]`: SHA-256 counter expansion mapped to `[-1, 1]` and L2-normalized to unit length (`norm == 1.0`, invariant-tested).
   - Record `usage.prompt_tokens` (fallback `usage.total_tokens`) with `completion_tokens=0`.
   - Expose `default_embedding_model` in `/health` and list embedding models in `/v1/models`.
