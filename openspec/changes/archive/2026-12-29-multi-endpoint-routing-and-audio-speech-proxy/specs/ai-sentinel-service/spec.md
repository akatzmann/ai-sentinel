## ADDED Requirements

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
