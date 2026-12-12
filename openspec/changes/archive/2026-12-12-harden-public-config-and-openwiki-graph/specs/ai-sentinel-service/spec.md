# Delta Specification: ai-sentinel-service

## MODIFIED Requirements

### Requirement: In-Memory Fernet Key Decryption
The system SHALL never embed a hardcoded Fernet encryption key or personal upstream endpoint in source code or tests. When decrypting an encrypted key file on startup, the system SHALL obtain the Fernet key exclusively from an explicit constructor argument or the `SENTINEL_FERNET_KEY` environment variable, decrypt the key file strictly in memory without writing plaintext secrets to disk, and support direct `UPSTREAM_API_KEY` configuration or safe fallback to mock mode when neither encrypted key material nor `UPSTREAM_API_KEY` is available.

#### Scenario: Successful key decryption using SENTINEL_FERNET_KEY
- **WHEN** the sentinel service starts up with `SENTINEL_FERNET_KEY` configured (either a standard 44-byte URL-safe base64 Fernet key or a raw 32-byte key) and a matching encrypted key file at `/keys/oai_key.enc`
- **THEN** it SHALL decrypt the secret into memory and configure upstream authentication headers

#### Scenario: Missing SENTINEL_FERNET_KEY fails closed safely
- **WHEN** an encrypted key file exists but `SENTINEL_FERNET_KEY` is unset and no `UPSTREAM_API_KEY` is provided
- **THEN** `decrypt_bytes` / `decrypt_file` SHALL raise `ValueError`, and startup SHALL log a clear configuration notice and fall back to mock mode (preserving multi-tenant `401` enforcement if `--multi-tenant` is active)

#### Scenario: Portable upstream defaults for external users
- **WHEN** `UPSTREAM_PROVIDER` and `UPSTREAM_ENDPOINT` are not explicitly set
- **THEN** `resolve_upstream_config` SHALL default to `provider="openai"` and `endpoint="https://api.openai.com"`, and when `provider="azure"` without `UPSTREAM_ENDPOINT`, it SHALL return an empty endpoint rather than a hardcoded personal Azure hostname

### Requirement: Container Lifecycle Start Script CLI
The repository SHALL provide an executable `start.sh` script supporting `start`, `stop`, `replace`, `build`, `status`, `logs`, `token`, and `help` subcommands across Podman and Docker, defaulting `DEFAULT_MODEL` to `gpt-4o-mini`, forwarding `UPSTREAM_API_KEY` and `SENTINEL_FERNET_KEY` when set, and permitting live startup via `UPSTREAM_API_KEY` without requiring an `.enc` file on disk.

#### Scenario: Dry-run supports UPSTREAM_API_KEY without requiring key file mount
- **WHEN** `UPSTREAM_API_KEY=sk-demo ./start.sh start --dry-run` is executed without `--mock`
- **THEN** it exits 0, forwards `UPSTREAM_API_KEY` via `-e UPSTREAM_API_KEY`, and does not fail on a missing `$HOME/oai_key.enc` file

#### Scenario: Dry-run forwards SENTINEL_FERNET_KEY when configured
- **WHEN** `SENTINEL_FERNET_KEY=test-key ./start.sh start --dry-run --mock` is executed
- **THEN** it exits 0 and forwards `-e SENTINEL_FERNET_KEY` to the container runtime
