# Tasks

> **Source of Truth:** Task state, dependencies, and blockers are tracked in **Beads (`bd`)**.
> - **Beads Epic ID:** `bd-kxy`
> - **Query Ready Work:** `bd ready --parent bd-kxy --exclude-type=epic,feature`
> - **View Full Graph:** `bd children bd-kxy`

## 1. [`bd-kxy.1`] Container lifecycle `start.sh` CLI *(deps: none)* *(commit: `c3dcfc7`)*

- [x] 1.1 [`bd-kxy.1`] Implement `start.sh` container lifecycle CLI (`start`, `stop`, `replace`, `build`, `status`, `logs`, `help`, `--daemon`/`--foreground`, budget/model/embedding/mock flags), `tests/test_start_script.py` (dry-run + live Podman E2E), and `README.md` docs *(deps: none)*

## Workflow follow-up
- Run `opsx-verify` and `opsx-archive` after all unit + live Podman E2E tests pass, then push to origin.
