## Why

Operators currently launch `ai-sentinel` via a long manual `podman run ...` one-liner that lacks standard lifecycle subcommands (`start`, `stop`, `replace`, `build`, `status`, `logs`, `help`), detached vs. foreground (`--daemon` / `--foreground`) switching, or ergonomic overrides for budget/RPM/chat/embedding model env vars.

## What Changes

- Add an executable `start.sh` CLI wrapper at the repository root supporting `start`, `stop`, `replace` (`restart`), `build`, `status`, `logs`, and `help` (`-h` / `--help`).
- Support `--daemon` / `-d` (default detached), `--foreground` / `--no-daemon`, `--build`, `--mock`, `--dry-run`, `--host` (`127.0.0.1`), `--port` (`8088`), `--name` (`ai-sentinel`), `--key-file` (`$HOME/oai_key.enc`), `--session-budget` (`0.25`), `--daily-budget` (`2.00`), `--max-rpm` (`30`), `--model` (`gpt-6.1-sol`), `--embedding-model` (`text-embedding-3-large`), and `--runtime` (auto-detecting `podman` first, falling back to `docker`).
- Add unit + live rootless Podman E2E tests in `tests/test_start_script.py` and document `start.sh` in `README.md`.

## Capabilities

### Modified Capabilities
- `ai-sentinel-service`: Add standard `start.sh` container lifecycle CLI supporting `start`, `stop`, `replace`, `build`, `status`, `logs`, `help`, and daemon/foreground execution across Podman and Docker.

## Impact

- New files: `start.sh`, `tests/test_start_script.py`.
- Updated file: `README.md`.
- Zero new runtime dependencies (POSIX bash + existing Podman/Docker).
