# Tasks

> **Source of Truth:** Task state, dependencies, and blockers are tracked in **Beads (`bd`)**.
> - **Beads Epic ID:** `bd-xgn`
> - **Query Ready Work:** `bd ready --parent bd-xgn --exclude-type=epic,feature`
> - **View Full Graph:** `bd children bd-xgn`

## 1. [`bd-xgn.1`] Persistent Token Store and Three-Gate Multi-Tenant Ledger *(deps: none)*

- [x] 1.1 [`bd-xgn.1.1`] Add `tokens` table, additive `transactions` migration (`token_id`, `budget_scope`), and hashed token CRUD in `ledger.py` with unit tests *(deps: none)* *(commit: `e31c3fa`)*
- [x] 1.2 [`bd-xgn.1.2`] Implement three-gate multi-tenant budget enforcement (per-token cap, shared pool, global ceiling) and token-aware `/budget` & `/metrics` summaries in `ledger.py` with unit tests *(deps: blocked-by `bd-xgn.1.1`)* *(commit: `34b4ab9`)*

## 2. [`bd-xgn.2`] Standard-API Token Auth and OpenAPI Contract in HTTP Proxy *(deps: blocked-by `bd-xgn.1`)*

- [x] 2.1 [`bd-xgn.2.1`] Enforce opt-in `--multi-tenant` Bearer/`api-key` auth across chat, embeddings, `X-Mock-Mode`, and caller-scoped `/budget` routes in `server.py` and `__main__.py` with integration tests *(deps: none)* *(commit: `765a6a9`)*
- [x] 2.2 [`bd-xgn.2.2`] Document `BearerAuth`/`ApiKeyAuth` security schemes, `401` responses, and `/health` + `/` `multi_tenant` metadata in `openapi.py` with tests *(deps: blocked-by `bd-xgn.2.1`)* *(commit: `2923401`)*

## 3. [`bd-xgn.3`] Token Management CLI and Container Lifecycle Integration *(deps: blocked-by `bd-xgn.2`)*

- [x] 3.1 [`bd-xgn.3.1`] Implement `python3 -m ai_sentinel token` CLI (`create`, `list`, `set`, `revoke`) against SQLite with unit tests *(deps: none)* *(commit: `70f2065`)*
- [x] 3.2 [`bd-xgn.3.2`] Wire `--multi-tenant`, `--max-daily-budget`, `--max-session-budget`, and `token` passthrough into `start.sh` with dry-run tests, README docs, and live rootless Podman container E2E tests *(deps: blocked-by `bd-xgn.3.1`)* *(commit: `1e8b4ab`)*

## 4. [`bd-xgn.4`] Verify Hardening and Warning Remediation *(deps: none)*

- [x] 4.1 [`bd-xgn.4.1`] Harden fail-closed auth on missing key fallback, constructor vs env precedence, `/budget` 401 on explicit bad token, and single-connection ledger snapshots *(deps: none)* *(commit: `79fa03e`)*
- [x] 4.2 [`bd-xgn.4.2`] Add `/docs` multi-tenant token auth UI, complete `BudgetResponse` OpenAPI schema, and harden `start.sh` token routing & running-container E2E tests *(deps: blocked-by `bd-xgn.4.1`)* *(commit: `5b819d6`)*

## Workflow follow-up

- Run `opsx-verify` to validate all delta specs, Beads completion, and Ponytail compliance.
- Run `opsx-archive` to merge delta specs into `openspec/specs/ai-sentinel-service/spec.md`, close epic `bd-xgn`, and sync `openwiki/architecture/ai-sentinel.md`.
