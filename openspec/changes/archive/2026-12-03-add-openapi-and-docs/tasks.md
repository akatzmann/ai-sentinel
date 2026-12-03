# Tasks

> **Source of Truth:** Task state, dependencies, and blockers are tracked in **Beads (`bd`)**.
> - **Beads Epic ID:** `bd-z61`
> - **Query Ready Work:** `bd ready --parent bd-z61 --exclude-type=epic,feature`
> - **View Full Graph:** `bd children bd-z61`

## 1. [`bd-z61.1`] OpenAPI 3.1 schema, root index, and offline `/docs` UI *(deps: none)* *(commit: `b7ac073`)*

- [x] 1.1 [`bd-z61.1`] Create `src/ai_sentinel/openapi.py` single-source route catalog (`build_root_index`, `build_openapi_spec`, `render_docs_html`), wire `GET /`, `GET /openapi.json`, and `GET /docs` in `src/ai_sentinel/server.py`, add unit/parity/liveness + live Podman container E2E tests, and update `README.md` *(deps: none)*

## Workflow follow-up
- Run `opsx-verify` and `opsx-archive` after all unit + live Podman E2E tests pass, then push to origin.
