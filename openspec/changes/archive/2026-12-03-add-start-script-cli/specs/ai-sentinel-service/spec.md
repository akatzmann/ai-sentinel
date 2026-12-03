# Spec Delta

## ADDED Requirements

### Requirement: Container Lifecycle Start Script CLI
The repository SHALL provide an executable `start.sh` script supporting `start`, `stop`, `replace`, `build`, `status`, `logs`, and `help` subcommands with `--daemon`/`--foreground`, `--build`, `--mock`, `--dry-run`, and runtime budget/model/key-file flags across Podman and Docker.

#### Scenario: Help output documents subcommands and flags
- **WHEN** `./start.sh help` or `./start.sh --help` is invoked
- **THEN** it exits 0 and prints usage covering `start`, `stop`, `replace`, `build`, `status`, `logs`, `--daemon`, `--foreground`, and budget/model flags

#### Scenario: Replace recreates running container cleanly
- **WHEN** `./start.sh replace --mock --name <test-name> --port <test-port>` is executed while a prior container with that name exists or does not exist
- **THEN** the script stops any existing container, starts a fresh `--rm` container on the requested port, and subsequent `status` reports healthy while `stop` removes it cleanly

#### Scenario: Dry-run emits exact container invocation without executing
- **WHEN** `./start.sh start --dry-run --foreground --model gpt-6.1-sol --session-budget 5.00 --max-rpm 300 --mock` is executed
- **THEN** it exits 0 and prints the exact container run command with `--rm`, `DEFAULT_MODEL=gpt-6.1-sol`, `SENTINEL_SESSION_BUDGET_USD=5.00`, `SENTINEL_RATE_LIMIT_RPM=300`, and no `-d` flag
