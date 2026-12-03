# Tasks

> **Source of Truth:** Task state, dependencies, and blockers are tracked in **Beads (`bd`)**.
> - **Beads Epic ID:** `bd-xbf`
> - **Query Ready Work:** `bd ready --parent bd-xbf --exclude-type=epic,feature`
> - **View Full Graph:** `bd children bd-xbf`

## 1. [`bd-xbf.1`] Config urlsafe Fernet fix and embedding ledger pricing *(deps: none)*

- [ ] 1.1 [`bd-xbf.1.1`] Fix Fernet `urlsafe_b64encode` and add `default_embedding_model` config (`src/ai_sentinel/crypto.py` + `tests/test_crypto.py`) *(deps: none)*
- [ ] 1.2 [`bd-xbf.1.2`] Add embedding pricing and exclude mock calls from live RPM window (`src/ai_sentinel/ledger.py` + `tests/test_ledger.py`) *(deps: blocked-by `bd-xbf.1.1`)*

## 2. [`bd-xbf.2`] Embeddings proxy routes, deterministic mock vectors, and container E2E *(deps: blocked-by `bd-xbf.1`)*

- [ ] 2.1 [`bd-xbf.2.1`] Implement embeddings HTTP routes, upstream dispatch, and deterministic mock vectors (`src/ai_sentinel/server.py` + `tests/test_server.py` + `tests/test_server_ledger_integration.py`) *(deps: none)*
- [ ] 2.2 [`bd-xbf.2.2`] Add container E2E embedding tests and update README documentation (`tests/test_container.py` + `README.md`) *(deps: blocked-by `bd-xbf.2.1`)*

## Workflow follow-up
- Run `opsx-verify` across all unit + live Podman container E2E tests.
- Run `opsx-archive` to sync delta specs, update `openwiki/architecture/ai-sentinel.md`, and push to origin.
