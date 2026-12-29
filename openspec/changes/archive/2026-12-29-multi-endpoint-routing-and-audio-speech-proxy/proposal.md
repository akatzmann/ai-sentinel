# Proposal: Multi-Endpoint Model Routing and Audio Speech Proxy

## Why
Azure OpenAI deployments frequently span multiple regional resources (for example, chat/reasoning plus `tts`/`tts-hd` on the primary Azure endpoint, and `gpt-4o-mini-tts` on a second Azure endpoint with a newer `api-version`). Today `ai-sentinel` only supports one static `UpstreamConfig` and only proxies chat completions and embeddings, forcing client applications to either bypass `ai-sentinel` (leaking Azure credentials into app containers) or forgo Azure TTS.

Adding backward-compatible model/prefix upstream routing and an OpenAI/Azure-compatible `/v1/audio/speech` proxy preserves `ai-sentinel`'s zero-secret-in-clients invariant and brings TTS spend under the same SQLite three-gate budget ledger.

## What Changes
1. **Model/Prefix Dynamic Upstream Routing (`src/ai_sentinel/crypto.py`, `src/ai_sentinel/__main__.py`, `start.sh`, `.env.template`):**
   - Extend `UpstreamConfig` / `FernetKeyManager` with an optional `UpstreamRouter` configured via `SENTINEL_ROUTES_JSON` (inline JSON, forwarded by env var name only so `--dry-run` never prints secrets) or `SENTINEL_ROUTES_FILE` (read-only host JSON file mounted at `/keys/routes.json:ro`, plus optional `SENTINEL_KEYS_DIR` mounted at `/keys/extra:ro` for additional Fernet `.enc` key files).
   - Each route maps a model name or wildcard/prefix pattern (e.g. `"gpt-4o-mini-tts"`, `"tts*"`) to optional overrides: `provider`, `endpoint`, `api_version`, `deployment`, and key source (`key_file` via Fernet, `api_key_env`, inline `api_key`, or inherited default key). Unmatched models fall back seamlessly to the default `UpstreamConfig` (100% backward-compatible when unconfigured).
   - Never expose route endpoints or API keys in `/health`, `/openapi.json`, `/docs`, or `--dry-run` output (only sanitized `route_count` / pattern names).
2. **Audio Speech Proxy & TTS Spend Accounting (`src/ai_sentinel/server.py`, `src/ai_sentinel/ledger.py`, `src/ai_sentinel/openapi.py`):**
   - Add `POST /v1/audio/speech` and `POST /openai/deployments/{deployment}/audio/speech` behind the existing multi-tenant auth, RPM limiter, and three-gate budget enforcement.
   - Forward `model`, `input`, `voice`, `instructions`, `response_format`, and `speed` to the resolved upstream target (supporting Azure `/openai/deployments/{deployment}/audio/speech?api-version=...` and OpenAI `/v1/audio/speech`), returning binary audio (`audio/mpeg`, `audio/wav`, `audio/opus`, `audio/flac`, `audio/aac`) cleanly.
   - Add zero-cost deterministic mock audio (valid silent MP3 frames) in `--mock` / `X-Mock-Mode: true` mode.
   - Add built-in TTS pricing (`gpt-4o-mini-tts`, `tts`, `tts-1`, `tts-hd`, `tts-1-hd`) to `MODEL_PRICING` and record spend in the existing SQLite `transactions` table with zero schema migrations.
   - Document the new routes in `openapi.py` (`GET /`, `GET /openapi.json`, `GET /docs`).

## Capabilities
### Modified Capabilities
- `ai-sentinel-service`: Adds backward-compatible model/prefix multi-endpoint routing, `/v1/audio/speech` (and Azure deployment) binary audio proxying with mock mode, and TTS pricing/budget tracking.

## Impact
- Source: `src/ai_sentinel/crypto.py`, `src/ai_sentinel/ledger.py`, `src/ai_sentinel/server.py`, `src/ai_sentinel/__main__.py`, `src/ai_sentinel/openapi.py`, `start.sh`, `.env.template`.
- Tests: `tests/test_crypto.py` / `tests/test_server.py`, `tests/test_ledger.py`, `tests/test_start_script.py`.
- OpenWiki: `openwiki/architecture/ai-sentinel.md`, `openwiki/caveats/auth-and-proxy-gotchas.md`.
- Zero new third-party dependencies (100% stdlib + existing `cryptography`).
