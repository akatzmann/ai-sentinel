# Tasks

> **Source of Truth:** Task state, dependencies, and blockers are tracked in **Beads (`bd`)**.
> - **Beads Epic ID:** `bd-xbf`
> - **Query Ready Work:** `bd ready --parent bd-xbf --exclude-type=epic,feature`
> - **View Full Graph:** `bd children bd-xbf`

## 1. [`bd-xbf.1`] Config urlsafe Fernet fix and embedding ledger pricing *(deps: none)*

- [x] 1.1 [`bd-xbf.1.1`] Fix Fernet `urlsafe_b64encode` and add `default_embedding_model` config (`src/ai_sentinel/crypto.py` + `tests/test_crypto.py`) *(deps: none)* *(commit: `4daa38b`)*
- [x] 1.2 [`bd-xbf.1.2`] Add embedding pricing and exclude mock calls from live RPM window (`src/ai_sentinel/ledger.py` + `tests/test_ledger.py`) *(deps: blocked-by `bd-xbf.1.1`)* *(commit: `88a7337`)*

## 2. [`bd-xbf.2`] Embeddings proxy routes, deterministic mock vectors, and container E2E *(deps: blocked-by `bd-xbf.1`)*

- [x] 2.1 [`bd-xbf.2.1`] Implement embeddings HTTP routes, upstream dispatch, and deterministic mock vectors (`src/ai_sentinel/server.py` + `tests/test_server.py` + `tests/test_server_ledger_integration.py`) *(deps: none)* *(commit: `e30dcfd`)*
- [x] 2.2 [`bd-xbf.2.2`] Add container E2E embedding tests and update README documentation (`tests/test_container.py` + `README.md`) *(deps: blocked-by `bd-xbf.2.1`)* *(commit: `8ecc917`)*

## Workflow follow-up
- Verified 30/30 tests (26 unit/integration + 4 live rootless Podman container E2E tests) on `master`.
- Archived change and synced `openspec/specs/ai-sentinel-service/spec.md` and `openwiki/architecture/ai-sentinel.md`.
