# Design: Multi-Endpoint Model Routing and Audio Speech Proxy

## Architectural Grounding (OpenWiki & ADRs)
- **[ADR-0001](../../../openwiki/adr/ADR-0001-zero-dependency-containerized-cost-sentinel.md):** Zero new external dependencies (pure Python stdlib + existing `cryptography.fernet`), secret keys decrypted strictly in RAM, fail-closed budget enforcement.
- **[ADR-0002](../../../openwiki/adr/ADR-0002-opt-in-multi-tenant-token-guarding.md):** Audio speech routes inherit the exact same opt-in multi-tenant `sk-snt-...` authentication and three-gate budget check as chat and embeddings.
- **[Architecture](../../../openwiki/architecture/ai-sentinel.md):** Preserves single-command `./start.sh` ergonomics, `.env` auto-loading without `eval`, and secret-safe `--dry-run` output.

## Ponytail 7-Step Decision Ladder
- **Rung 1 (YAGNI):** No regex DSL, no load-balancing weights, no dynamic runtime route mutation API. A flat model/prefix dictionary (`UpstreamRouter`) covers multi-region Azure deployments cleanly in ~80 lines.
- **Rung 2 (Reuse):** Reuse `FernetKeyManager.decrypt_file()` for per-route `.enc` keys, reuse `build_upstream_target()` for `audio/speech`, and reuse `CostLedger`'s existing `prompt` + `completion` rate formula (zero SQLite migration!).
- **Rung 3-4 (Stdlib):** Pure `json`, `urllib.request`, `re`, and `os.getenv` — zero added packages.

## Multi-Endpoint Route Resolution (`src/ai_sentinel/crypto.py`)
1. **Configuration Sources (all optional; 100% backward-compatible when omitted):**
   - `SENTINEL_ROUTES_FILE`: path to a `chmod 600` JSON file (mounted read-only at `/keys/routes.json:ro` by `start.sh`).
   - `SENTINEL_ROUTES_JSON`: inline JSON string in `.env` / environment (forwarded by name only via `-e SENTINEL_ROUTES_JSON` in `start.sh` so `--dry-run` never prints endpoints or keys).
   - **Auto-mount of route `.enc` key files in `start.sh`:** `start.sh` inspects `key_file` entries inside `SENTINEL_ROUTES_FILE` / `SENTINEL_ROUTES_JSON`, expands `~/`, and mounts each referenced `.enc` file individually read-only to `/keys/routes/<basename>:ro` (never mounting `$HOME`, with basename collision protection). When `SENTINEL_ROUTES_FILE` / `SENTINEL_ROUTES_JSON` supplies keys, `SENTINEL_KEY_FILE` becomes optional.
2. **Routes File Schema (`upstreams` + ordered first-match-wins `routes`):**
   ```json
   {
     "upstreams": {
       "azure-tts": {
         "provider": "azure",
         "endpoint": "https://tts-resource.openai.azure.com/",
         "api_version": "2025-03-01-preview",
         "key_file": "~/oai_key_tts.enc"
       }
     },
     "routes": [
       { "match": "gpt-4o-mini-tts", "upstream": "azure-tts" },
       { "match": "*", "upstream": "default" }
     ]
   }
   ```
   - The existing `.env` configuration (`UPSTREAM_PROVIDER`, `UPSTREAM_ENDPOINT`, `SENTINEL_KEY_FILE`, `AZURE_API_VERSION`) is automatically registered as the built-in `"default"` upstream (can also be overridden explicitly under `"upstreams": {"default": ...}` or replaced by defining all upstreams in `upstreams` and routing `"*"` to e.g. `"azure-main"`).
   - Each route rule supports optional per-rule `api_version` and `deployment` overrides on top of the referenced upstream.
   - Each upstream supports `key_file` (Fernet `.enc` decrypted via `FernetKeyManager`, resolved against `/keys/routes/<basename>` inside the container if the host path is not present), `api_key_env`, inline `api_key`, or inherited default key.
   - Backward-compatible shorthand: a flat dict `{"gpt-4o-mini-tts": {...}}` is also normalized into ordered rules automatically.
3. **Deterministic First-Match-Wins Matching (`UpstreamRouter.resolve(model)`):**
   - Evaluates ordered `routes` strictly **top-to-bottom** using stdlib `fnmatch.fnmatchcase(model.lower(), pattern.lower())` (so earlier rules always override later rules, supporting exact names like `"gpt-4o-mini-tts"`, wildcards like `"gpt-5*"` / `"*tts*"`, and catch-all `"*"`).
   - If no rule matches (e.g. when `"*"` is omitted), falls back safely to the `"default"` upstream.
   - Returns `(effective_config, effective_deployment_name)` where `deployment` defaults to the requested `model`.

## Audio Speech Proxy (`src/ai_sentinel/server.py`) & Pricing (`src/ai_sentinel/ledger.py`)
1. **Routes:**
   - `POST /v1/audio/speech`
   - `POST /openai/deployments/{deployment}/audio/speech` (injects `body["model"] = deployment` if absent)
2. **Validation & Auth:**
   - Identical multi-tenant token auth (`401`), JSON parsing (`400`), non-empty `input` validation (`400`), and `check_budget_allowance(model, token_record)` (`429`).
3. **Mock Mode (`--mock` or `X-Mock-Mode: true` or missing resolved route key):**
   - Returns valid silent MPEG-1 Layer 3 audio (`audio/mpeg`) at `$0.00` (`is_mock=True`) without consuming live RPM.
4. **Upstream Dispatch:**
   - Resolves `(route_cfg, deployment_model)` via `server.resolve_upstream(model)`.
   - Builds URL with `build_upstream_target(route_cfg, deployment_model, endpoint_kind="audio/speech")`.
   - Reads binary response bytes, preserves response `Content-Type` (defaulting by `response_format`: `mp3 -> audio/mpeg`, `wav -> audio/wav`, `opus -> audio/opus`, `flac -> audio/flac`, `aac -> audio/aac`, `pcm -> audio/pcm`), and records spend in `CostLedger`.
5. **TTS Pricing in `MODEL_PRICING` (zero DB migration):**
   - `"tts"` / `"tts-1"`: `{"prompt": 15.00, "cached_prompt": 15.00, "completion": 0.0}` — recorded with `prompt_tokens = len(input_text)` (`$15 / 1M chars`).
   - `"tts-hd"` / `"tts-1-hd"`: `{"prompt": 30.00, "cached_prompt": 30.00, "completion": 0.0}` — recorded with `prompt_tokens = len(input_text)` (`$30 / 1M chars`).
   - `"gpt-4o-mini-tts"`: `{"prompt": 0.60, "cached_prompt": 0.60, "completion": 12.00}` — recorded with `prompt_tokens = max(1, (len(input_text) + len(instructions)) // 4)` and conservative `completion_tokens = max(25, int(len(audio_bytes) / 16000.0 * 25.0))` (at `128 kbps` = `16 KB/s` and `~25` audio tokens/s, matching ~$0.015/min fail-closed).

## Secret Hygiene
- `/health` adds only `route_count` (integer) and `routes` (list of configured pattern strings like `["gpt-4o-mini-tts"]`) — NEVER endpoints, key paths, or keys.
- `start.sh` forwards `SENTINEL_ROUTES_JSON` (and any `SENTINEL_ROUTE_*_KEY` vars or `AZURE_TTS_API_KEY`) strictly by variable name (`-e VAR`), never printing values in `--dry-run`.

## Sizing Check
2 vertical topics, 3 leaf subtasks total (`<=3` topics and `<=7` subtasks).
