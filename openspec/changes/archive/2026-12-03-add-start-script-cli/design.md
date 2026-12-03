# Design: Container Lifecycle Start Script (`add-start-script-cli`)

## Grounding & OpenWiki References
- **ADR-0001 (`openwiki/adr/ADR-0001-zero-dependency-containerized-cost-sentinel.md`):** Zero third-party dependencies; rootless Podman primary with dual Docker support.
- **Operator Baseline:** Matches operator's established container defaults (`127.0.0.1:8088:8088`, `--rm`, persistent `ai_sentinel_data:/data`, read-only `$HOME/oai_key.enc:/keys/oai_key.enc:ro`, `SENTINEL_SESSION_BUDGET_USD=0.25`, `SENTINEL_DAILY_BUDGET_USD=2.00`, `SENTINEL_RATE_LIMIT_RPM=30`, `DEFAULT_MODEL=gpt-6.1-sol`, `DEFAULT_EMBEDDING_MODEL=text-embedding-3-large`).

## Ponytail Decision Ladder
- **Rung 4 (Native OS shell):** Single self-contained `bash` script (`start.sh`) with `set -euo pipefail`, zero external CLI parsers or Python wrappers.
- **Safety & Portability:** Never hardcode user-specific absolute paths (`/home/<user>/...`); resolve `${SENTINEL_KEY_FILE:-$HOME/oai_key.enc}` dynamically, fail fast with a clear message if key file is missing in non-mock mode, and auto-detect `podman` then `docker`.
- **Testability:** Support `--dry-run` for fast deterministic flag-parsing tests plus live rootless Podman `replace --mock` -> `status` -> `stop` E2E verification on an ephemeral port (`28089`).
