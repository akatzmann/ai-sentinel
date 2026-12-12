#!/usr/bin/env bash
# ==============================================================================
# start.sh - Container lifecycle CLI for AI Sentinel (Podman / Docker)
# ==============================================================================
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

# Defaults (override via CLI flags or environment variables)
COMMAND=""
RUNTIME="${CONTAINER_RUNTIME:-}"
IMAGE="${SENTINEL_IMAGE:-ai-sentinel:latest}"
CONTAINER_NAME="${SENTINEL_CONTAINER_NAME:-ai-sentinel}"
BIND_HOST="${SENTINEL_BIND_HOST:-127.0.0.1}"
PORT="${SENTINEL_PORT:-8088}"
KEY_FILE="${SENTINEL_KEY_FILE:-${HOME}/oai_key.enc}"
DATA_VOLUME="${SENTINEL_DATA_VOLUME:-ai_sentinel_data}"
SESSION_BUDGET="${SENTINEL_SESSION_BUDGET_USD:-0.25}"
DAILY_BUDGET="${SENTINEL_DAILY_BUDGET_USD:-2.00}"
MAX_DAILY_BUDGET="${SENTINEL_MAX_DAILY_BUDGET_USD:-}"
MAX_SESSION_BUDGET="${SENTINEL_MAX_SESSION_BUDGET_USD:-}"
MULTI_TENANT="${SENTINEL_MULTI_TENANT:-false}"
MAX_RPM="${SENTINEL_RATE_LIMIT_RPM:-30}"
DEFAULT_MODEL="${DEFAULT_MODEL:-gpt-4o-mini}"
DEFAULT_EMBEDDING_MODEL="${DEFAULT_EMBEDDING_MODEL:-text-embedding-3-large}"
UPSTREAM_PROVIDER="${UPSTREAM_PROVIDER:-}"
UPSTREAM_ENDPOINT="${UPSTREAM_ENDPOINT:-}"

DAEMON=1
DO_BUILD=0
MOCK_MODE=0
DRY_RUN=0
FOLLOW_LOGS=0
TOKEN_ARGS=()

usage() {
  cat <<'EOF'
Usage: ./start.sh [COMMAND] [OPTIONS]

Commands:
  start                 Start the AI Sentinel container (default if omitted)
  stop                  Stop and remove the running AI Sentinel container
  replace | restart     Stop any existing container and start a fresh one
  build                 Build the container image from Containerfile
  status                Show container state plus /health and /budget output
  logs                  Show container logs (pass -f / --follow to stream)
  token <action>        Manage persistent client tokens (create | list | set | revoke)
  help                  Show this help message

Options:
  -d, --daemon                 Run container detached in background (default)
      --foreground, --no-daemon Run container attached in foreground
      --build                  Build image before start/replace
      --mock                   Enable SENTINEL_DEFAULT_MOCK=true (no key file required)
      --multi-tenant           Enable SENTINEL_MULTI_TENANT=true (require registered client tokens)
      --dry-run                Print container commands without executing them
      --runtime <bin>          Container runtime: podman or docker (auto-detected)
      --image <tag>            Container image tag (default: ai-sentinel:latest)
      --name <name>            Container name (default: ai-sentinel)
      --host <ip>              Host bind address (default: 127.0.0.1)
      --port <port>            Host port mapped to 8088 (default: 8088)
      --key-file <path>        Host Fernet key path (default: $HOME/oai_key.enc)
      --volume <name>          Persistent /data volume (default: ai_sentinel_data)
      --session-budget <usd>   SENTINEL_SESSION_BUDGET_USD (default: 0.25)
      --daily-budget <usd>     SENTINEL_DAILY_BUDGET_USD (default: 2.00)
      --max-daily-budget <usd> SENTINEL_MAX_DAILY_BUDGET_USD (global hard ceiling across all tokens)
      --max-session-budget <usd> SENTINEL_MAX_SESSION_BUDGET_USD (optional global session ceiling)
      --max-rpm <n>            SENTINEL_RATE_LIMIT_RPM (default: 30)
      --model <id>             DEFAULT_MODEL (default: gpt-4o-mini)
      --embedding-model <id>   DEFAULT_EMBEDDING_MODEL (default: text-embedding-3-large)
      --provider <name>        UPSTREAM_PROVIDER (azure | openai | huggingface)
      --endpoint <url>         UPSTREAM_ENDPOINT override
  -f, --follow                 Follow log output (for logs command)
  -h, --help                   Show this help message

Examples:
  ./start.sh replace --build
  ./start.sh replace --multi-tenant --daily-budget 2.00 --max-daily-budget 5.00
  ./start.sh token create app-alpha
  ./start.sh token create heavy-app --daily 5.00
  ./start.sh token list
  ./start.sh token revoke app-alpha
  ./start.sh start --foreground --mock
  ./start.sh status
  ./start.sh stop
EOF
}

detect_runtime() {
  if [[ -n "$RUNTIME" ]]; then
    echo "$RUNTIME"
    return 0
  fi
  if command -v podman >/dev/null 2>&1; then
    echo "podman"
  elif command -v docker >/dev/null 2>&1; then
    echo "docker"
  else
    echo "Error: neither podman nor docker found in PATH." >&2
    exit 1
  fi
}

run_cmd() {
  if [[ "$DRY_RUN" -eq 1 ]]; then
    printf '%s\n' "$*"
  else
    "$@"
  fi
}

# Parse command and options in any order
while [[ $# -gt 0 ]]; do
  if [[ "$COMMAND" == "token" ]]; then
    case "$1" in
      --dry-run)
        DRY_RUN=1; shift ;;
      --runtime)
        RUNTIME="${2:?Missing value for --runtime}"; shift 2 ;;
      --image)
        IMAGE="${2:?Missing value for --image}"; shift 2 ;;
      --name)
        CONTAINER_NAME="${2:?Missing value for --name}"; shift 2 ;;
      --volume)
        DATA_VOLUME="${2:?Missing value for --volume}"; shift 2 ;;
      *)
        TOKEN_ARGS+=("$1"); shift ;;
    esac
    continue
  fi
  case "$1" in
    start|stop|replace|restart|build|status|logs|token|help)
      if [[ -z "$COMMAND" ]]; then
        COMMAND="$1"
      else
        echo "Error: unexpected extra command '$1'." >&2
        usage >&2
        exit 2
      fi
      shift
      ;;
    --replace|--restart)
      COMMAND="replace"; shift ;;
    --stop)
      COMMAND="stop"; shift ;;
    --start)
      COMMAND="start"; shift ;;
    --status)
      COMMAND="status"; shift ;;
    --logs)
      COMMAND="logs"; shift ;;
    -h|--help)
      usage; exit 0 ;;
    -d|--daemon|daemon)
      DAEMON=1; shift ;;
    --foreground|--no-daemon)
      DAEMON=0; shift ;;
    --build)
      DO_BUILD=1; shift ;;
    --mock)
      MOCK_MODE=1; shift ;;
    --multi-tenant)
      MULTI_TENANT="true"; shift ;;
    --dry-run)
      DRY_RUN=1; shift ;;
    -f|--follow)
      FOLLOW_LOGS=1; shift ;;
    --runtime)
      RUNTIME="${2:?Missing value for --runtime}"; shift 2 ;;
    --image)
      IMAGE="${2:?Missing value for --image}"; shift 2 ;;
    --name)
      CONTAINER_NAME="${2:?Missing value for --name}"; shift 2 ;;
    --host)
      BIND_HOST="${2:?Missing value for --host}"; shift 2 ;;
    --port)
      PORT="${2:?Missing value for --port}"; shift 2 ;;
    --key-file)
      KEY_FILE="${2:?Missing value for --key-file}"; shift 2 ;;
    --volume)
      DATA_VOLUME="${2:?Missing value for --volume}"; shift 2 ;;
    --session-budget)
      SESSION_BUDGET="${2:?Missing value for --session-budget}"; shift 2 ;;
    --daily-budget)
      DAILY_BUDGET="${2:?Missing value for --daily-budget}"; shift 2 ;;
    --max-daily-budget)
      MAX_DAILY_BUDGET="${2:?Missing value for --max-daily-budget}"; shift 2 ;;
    --max-session-budget)
      MAX_SESSION_BUDGET="${2:?Missing value for --max-session-budget}"; shift 2 ;;
    --max-rpm)
      MAX_RPM="${2:?Missing value for --max-rpm}"; shift 2 ;;
    --model)
      DEFAULT_MODEL="${2:?Missing value for --model}"; shift 2 ;;
    --embedding-model)
      DEFAULT_EMBEDDING_MODEL="${2:?Missing value for --embedding-model}"; shift 2 ;;
    --provider)
      UPSTREAM_PROVIDER="${2:?Missing value for --provider}"; shift 2 ;;
    --endpoint)
      UPSTREAM_ENDPOINT="${2:?Missing value for --endpoint}"; shift 2 ;;
    *)
      echo "Error: unknown argument '$1'." >&2
      usage >&2
      exit 2
      ;;
  esac
done

COMMAND="${COMMAND:-start}"
if [[ "$COMMAND" == "help" ]]; then
  usage
  exit 0
fi

RT="$(detect_runtime)"

do_build() {
  run_cmd "$RT" build -t "$IMAGE" "$SCRIPT_DIR"
}

do_stop() {
  if [[ "$DRY_RUN" -eq 1 ]]; then
    run_cmd "$RT" rm -f "$CONTAINER_NAME"
  else
    "$RT" rm -f "$CONTAINER_NAME" >/dev/null 2>&1 || true
    echo "[ai-sentinel] Stopped and removed container '${CONTAINER_NAME}' (if present)."
  fi
}

wait_healthy() {
  local probe_host="$BIND_HOST"
  if [[ "$probe_host" == "0.0.0.0" || "$probe_host" == "::" ]]; then
    probe_host="127.0.0.1"
  fi
  local url="http://${probe_host}:${PORT}/health"
  for _ in $(seq 1 25); do
    if python3 -c "import urllib.request, sys; r=urllib.request.urlopen('${url}', timeout=1); sys.exit(0 if r.status == 200 else 1)" >/dev/null 2>&1; then
      echo "[ai-sentinel] Healthy on ${url}"
      return 0
    fi
    sleep 0.2
  done
  echo "[ai-sentinel] Warning: container started but ${url} did not return HTTP 200 within 5s." >&2
  return 1
}

do_start() {
  local args=("$RT" run)
  if [[ "$DAEMON" -eq 1 ]]; then
    args+=(-d)
  fi
  args+=(--rm --name "$CONTAINER_NAME" -p "${BIND_HOST}:${PORT}:8088")

  if [[ "$MOCK_MODE" -eq 1 ]]; then
    args+=(-e "SENTINEL_DEFAULT_MOCK=true")
  elif [[ -n "${UPSTREAM_API_KEY:-}" ]]; then
    args+=(-e "UPSTREAM_API_KEY")
  else
    if [[ "$DRY_RUN" -eq 0 && ! -f "$KEY_FILE" ]]; then
      echo "Error: no UPSTREAM_API_KEY set and encrypted key file not found at '${KEY_FILE}'. Pass --mock, export UPSTREAM_API_KEY, or pass --key-file <path> with SENTINEL_FERNET_KEY." >&2
      exit 1
    fi
    args+=(-v "${KEY_FILE}:/keys/oai_key.enc:ro")
  fi

  if [[ -n "${SENTINEL_FERNET_KEY:-}" ]]; then
    args+=(-e "SENTINEL_FERNET_KEY")
  fi

  args+=(
    -v "${DATA_VOLUME}:/data"
    -e "SENTINEL_SESSION_BUDGET_USD=${SESSION_BUDGET}"
    -e "SENTINEL_DAILY_BUDGET_USD=${DAILY_BUDGET}"
    -e "SENTINEL_RATE_LIMIT_RPM=${MAX_RPM}"
    -e "DEFAULT_MODEL=${DEFAULT_MODEL}"
    -e "DEFAULT_EMBEDDING_MODEL=${DEFAULT_EMBEDDING_MODEL}"
  )

  if [[ -n "$UPSTREAM_PROVIDER" ]]; then
    args+=(-e "UPSTREAM_PROVIDER=${UPSTREAM_PROVIDER}")
  fi
  if [[ -n "$UPSTREAM_ENDPOINT" ]]; then
    args+=(-e "UPSTREAM_ENDPOINT=${UPSTREAM_ENDPOINT}")
  fi
  local mt_trimmed="${MULTI_TENANT#"${MULTI_TENANT%%[![:space:]]*}"}"
  mt_trimmed="${mt_trimmed%"${mt_trimmed##*[![:space:]]}"}"
  case "${mt_trimmed,,}" in
    1|true|yes)
      args+=(-e "SENTINEL_MULTI_TENANT=true")
      ;;
  esac
  if [[ -n "$MAX_DAILY_BUDGET" ]]; then
    args+=(-e "SENTINEL_MAX_DAILY_BUDGET_USD=${MAX_DAILY_BUDGET}")
  fi
  if [[ -n "$MAX_SESSION_BUDGET" ]]; then
    args+=(-e "SENTINEL_MAX_SESSION_BUDGET_USD=${MAX_SESSION_BUDGET}")
  fi

  args+=("$IMAGE")

  if [[ "$DRY_RUN" -eq 1 ]]; then
    printf '%s\n' "${args[*]}"
    return 0
  fi

  "${args[@]}"
  if [[ "$DAEMON" -eq 1 ]]; then
    wait_healthy
  fi
}

case "$COMMAND" in
  build)
    do_build
    ;;
  stop)
    do_stop
    ;;
  start)
    if [[ "$DO_BUILD" -eq 1 ]]; then
      do_build
    fi
    do_start
    ;;
  replace|restart)
    if [[ "$DO_BUILD" -eq 1 ]]; then
      do_build
    fi
    do_stop
    do_start
    ;;
  status)
    "$RT" ps -a --filter "name=^${CONTAINER_NAME}$" --format "table {{.Names}}\t{{.Status}}\t{{.Ports}}"
    probe_host="$BIND_HOST"
    [[ "$probe_host" == "0.0.0.0" || "$probe_host" == "::" ]] && probe_host="127.0.0.1"
    python3 -c "
import urllib.request
for path in ('/health', '/budget'):
    try:
        with urllib.request.urlopen('http://${probe_host}:${PORT}' + path, timeout=2) as r:
            print(path + ':', r.read().decode())
    except Exception as e:
        print(path + ': UNREACHABLE (' + str(e) + ')')
"
    ;;
  logs)
    if [[ "$FOLLOW_LOGS" -eq 1 ]]; then
      run_cmd "$RT" logs -f "$CONTAINER_NAME"
    else
      run_cmd "$RT" logs "$CONTAINER_NAME"
    fi
    ;;
  token)
    if [[ "${#TOKEN_ARGS[@]}" -eq 0 ]]; then
      TOKEN_ARGS=(--help)
    fi
    if "$RT" ps --filter "name=^${CONTAINER_NAME}$" --filter "status=running" --format '{{.Names}}' 2>/dev/null | grep -qxF "$CONTAINER_NAME"; then
      run_cmd "$RT" exec "$CONTAINER_NAME" python3 -m ai_sentinel token "${TOKEN_ARGS[@]}"
    else
      token_run_args=("$RT" run --rm -v "${DATA_VOLUME}:/data" -e "SENTINEL_DAILY_BUDGET_USD=${DAILY_BUDGET}")
      if [[ -n "$MAX_DAILY_BUDGET" ]]; then
        token_run_args+=(-e "SENTINEL_MAX_DAILY_BUDGET_USD=${MAX_DAILY_BUDGET}")
      fi
      token_run_args+=("$IMAGE" token "${TOKEN_ARGS[@]}")
      run_cmd "${token_run_args[@]}"
    fi
    ;;
esac
