# Tasks

> **Source of Truth:** Task state, dependencies, and blockers are tracked in **Beads (`bd`)**.
> - **Beads Epic ID:** `bd-aem`
> - **Query Ready Work:** `bd ready --parent bd-aem --exclude-type=epic,feature`
> - **View Full Graph:** `bd children bd-aem`

## 1. [`bd-aem.1`] Multi-endpoint UpstreamRouter, Fernet route keys & start.sh wiring *(deps: none)*

- [x] 1.1 [`bd-aem.1.1`] Implement `UpstreamRouter` in `crypto.py` and secret-safe route forwarding in `start.sh` & `.env.template` *(deps: none)* *(commit: `8937335`)*

## 2. [`bd-aem.2`] Audio speech proxy endpoints, TTS CostLedger pricing & OpenAPI docs *(deps: blocked-by `bd-aem.1`)*

- [x] 2.1 [`bd-aem.2.1`] Add TTS pricing to `CostLedger` and wire `UpstreamRouter` + `/v1/audio/speech` proxy in `server.py` *(deps: none)* *(commit: `ec07ac6`)*
- [x] 2.2 [`bd-aem.2.2`] Document `/v1/audio/speech` and Azure audio deployment routes in `openapi.py` *(deps: blocked-by `bd-aem.2.1`)* *(commit: `35deebe`)*

## Workflow follow-up
- Verify with `opsx-verify` (full unit, integration, and `start.sh --dry-run` test suite).
- Sync OpenWiki (`openwiki/architecture/ai-sentinel.md`), archive change via `opsx-archive`, and provide clear `.env` / `routes.json` configuration snippet so the operator can plug in the secondary Azure TTS endpoint and key privately before rebuilding/restarting `ai-sentinel`.
