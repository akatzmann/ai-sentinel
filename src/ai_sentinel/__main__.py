import argparse
import json
import os
import signal
import sys
from typing import List, Optional, Tuple
from ai_sentinel import __version__
from ai_sentinel.crypto import FernetKeyManager
from ai_sentinel.ledger import CostLedger
from ai_sentinel.server import create_server


def _env_float(name: str, default: Optional[float]) -> Optional[float]:
    raw = (os.getenv(name) or "").strip()
    if not raw:
        return default
    return float(raw)


def _env_int(name: str, default: int) -> int:
    raw = (os.getenv(name) or "").strip()
    if not raw:
        return default
    return int(raw)


def _parse_budget_or_shared(raw: Optional[str]) -> Tuple[Optional[float], bool]:
    """Parses a USD float string or 'shared'/'none' reset keyword."""
    if raw is None:
        return None, False
    cleaned = raw.strip().lower()
    if cleaned in ("shared", "none", "default"):
        return None, True
    try:
        return float(cleaned), False
    except ValueError as exc:
        raise ValueError(f"Invalid budget value '{raw}': expected a non-negative USD number or 'shared'") from exc


def _warn_if_above_global_cap(daily_cap: Optional[float]) -> None:
    """Emits an advisory warning on stderr if a custom token cap exceeds the active global ceiling."""
    if daily_cap is None:
        return
    raw_cap = os.getenv("SENTINEL_MAX_DAILY_BUDGET_USD") or os.getenv("SENTINEL_DAILY_BUDGET_USD")
    if not raw_cap:
        return
    try:
        global_cap = float(raw_cap)
    except ValueError:
        return
    if daily_cap > global_cap:
        print(
            f"[ai-sentinel] Notice: token daily cap (${daily_cap:.2f}) exceeds current global daily ceiling "
            f"(${global_cap:.2f}); ensure the proxy runs with --max-daily-budget >= {daily_cap:.2f}.",
            file=sys.stderr,
        )


def _format_cap(val: Optional[float]) -> str:
    return f"${val:.2f}" if val is not None else "shared"


def run_token_cli(argv: List[str]) -> int:
    """Executes `python3 -m ai_sentinel token <create|list|set|revoke>` directly against SQLite."""
    default_data_dir = os.getenv("SENTINEL_DATA_DIR", "/data")
    parser = argparse.ArgumentParser(
        prog="ai-sentinel token",
        description="Manage persistent multi-tenant client tokens in the SQLite ledger.",
    )
    parser.add_argument("--data-dir", default=default_data_dir, help="Directory for SQLite ledger")
    subparsers = parser.add_subparsers(dest="action", required=True)

    p_create = subparsers.add_parser("create", help="Generate and store a new client token")
    p_create.add_argument("label", help="Unique human-readable token label (e.g. app-alpha)")
    p_create.add_argument("--daily", type=float, default=None, help="Custom rolling 24h USD cap (exempts token from shared pool)")
    p_create.add_argument("--session", type=float, default=None, help="Custom session USD cap (exempts token from shared pool)")
    p_create.add_argument("--data-dir", default=argparse.SUPPRESS, help="Directory for SQLite ledger")
    p_create.add_argument("--json", action="store_true", help="Emit machine-readable JSON")

    p_list = subparsers.add_parser("list", help="List registered tokens and 24h spend (no secrets)")
    p_list.add_argument("--data-dir", default=argparse.SUPPRESS, help="Directory for SQLite ledger")
    p_list.add_argument("--json", action="store_true", help="Emit machine-readable JSON")

    p_set = subparsers.add_parser("set", help="Update token budget caps or enabled state live")
    p_set.add_argument("label", help="Existing token label")
    p_set.add_argument("--daily", default=None, help="Rolling 24h USD cap, or 'shared' to clear")
    p_set.add_argument("--session", default=None, help="Session USD cap, or 'shared' to clear")
    p_set.add_argument("--clear-budgets", action="store_true", help="Clear custom caps so token uses shared pool")
    state_group = p_set.add_mutually_exclusive_group()
    state_group.add_argument("--enable", action="store_true", help="Enable token")
    state_group.add_argument("--disable", action="store_true", help="Disable token")
    p_set.add_argument("--data-dir", default=argparse.SUPPRESS, help="Directory for SQLite ledger")
    p_set.add_argument("--json", action="store_true", help="Emit machine-readable JSON")

    p_revoke = subparsers.add_parser("revoke", help="Disable a token while preserving audit history")
    p_revoke.add_argument("label", help="Existing token label")
    p_revoke.add_argument("--data-dir", default=argparse.SUPPRESS, help="Directory for SQLite ledger")
    p_revoke.add_argument("--json", action="store_true", help="Emit machine-readable JSON")

    args = parser.parse_args(argv)
    data_dir = args.data_dir or default_data_dir
    ledger: Optional[CostLedger] = None

    try:
        ledger = CostLedger(db_path=os.path.join(data_dir, "sentinel_ledger.sqlite"))
        if args.action == "create":
            created = ledger.create_token(
                label=args.label,
                daily_budget_usd=args.daily,
                session_budget_usd=args.session,
            )
            _warn_if_above_global_cap(created["daily_budget_usd"])
            if args.json:
                print(json.dumps(created, indent=2))
            else:
                print(f"Created token '{created['label']}' (scope: {created['scope']}, daily: {_format_cap(created['daily_budget_usd'])}, session: {_format_cap(created['session_budget_usd'])})")
                print(f"Token (save now; shown once): {created['token']}")
            return 0

        if args.action == "list":
            tokens = ledger.list_tokens()
            if args.json:
                print(json.dumps(tokens, indent=2))
            elif not tokens:
                print("No tokens registered.")
            else:
                print(f"{'LABEL':<20} {'PREFIX':<15} {'SCOPE':<8} {'DAILY':<10} {'SESSION':<10} {'24H_SPEND':<10} {'STATUS'}")
                for t in tokens:
                    status = "active" if t["enabled"] else "revoked"
                    print(
                        f"{t['label']:<20} {t['prefix']:<15} {t['scope']:<8} "
                        f"{_format_cap(t['daily_budget_usd']):<10} {_format_cap(t['session_budget_usd']):<10} "
                        f"${t.get('daily_spend_usd', 0.0):<9.4f} {status}"
                    )
            return 0

        if args.action == "set":
            daily_val, clear_daily = _parse_budget_or_shared(args.daily)
            session_val, clear_session = _parse_budget_or_shared(args.session)
            if args.clear_budgets:
                clear_daily = True
                clear_session = True
                daily_val = None
                session_val = None
            enabled_opt: Optional[bool] = None
            if args.enable:
                enabled_opt = True
            elif args.disable:
                enabled_opt = False

            updated = ledger.update_token(
                label=args.label,
                daily_budget_usd=daily_val,
                session_budget_usd=session_val,
                clear_daily=clear_daily,
                clear_session=clear_session,
                enabled=enabled_opt,
            )
            _warn_if_above_global_cap(updated["daily_budget_usd"])
            if args.json:
                print(json.dumps(updated, indent=2))
            else:
                status = "active" if updated["enabled"] else "revoked"
                print(
                    f"Updated token '{updated['label']}' (scope: {updated['scope']}, "
                    f"daily: {_format_cap(updated['daily_budget_usd'])}, "
                    f"session: {_format_cap(updated['session_budget_usd'])}, status: {status})"
                )
            return 0

        if args.action == "revoke":
            revoked = ledger.revoke_token(args.label)
            if args.json:
                print(json.dumps(revoked, indent=2))
            else:
                print(f"Revoked token '{revoked['label']}' ({revoked['prefix']}...)")
            return 0
    except (ValueError, KeyError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1
    finally:
        if ledger is not None:
            ledger.close()

    return 1


def main():
    if len(sys.argv) > 1 and sys.argv[1] == "token":
        sys.exit(run_token_cli(sys.argv[2:]))

    parser = argparse.ArgumentParser(description="AI Cost Sentinel & Token Proxy")
    parser.add_argument("--host", default=os.getenv("SENTINEL_HOST", "0.0.0.0"), help="Host to bind")
    parser.add_argument("--port", type=int, default=int(os.getenv("SENTINEL_PORT", "8088")), help="Port to bind")
    parser.add_argument("--key-file", default=os.getenv("SENTINEL_KEY_FILE", "/keys/oai_key.enc"), help="Path to Fernet encrypted key file")
    parser.add_argument("--routes-file", default=os.getenv("SENTINEL_ROUTES_FILE", ""), help="Optional path to multi-endpoint routes JSON file")
    parser.add_argument("--data-dir", default=os.getenv("SENTINEL_DATA_DIR", "/data"), help="Directory for SQLite ledger")
    parser.add_argument("--mock", action="store_true", default=os.getenv("SENTINEL_DEFAULT_MOCK", "").strip().lower() == "true", help="Run in mock mode")
    parser.add_argument("--session-budget", type=float, default=_env_float("SENTINEL_SESSION_BUDGET_USD", 0.10), help="Session spend limit USD")
    parser.add_argument("--daily-budget", type=float, default=_env_float("SENTINEL_DAILY_BUDGET_USD", 1.00), help="Daily spend limit USD")
    parser.add_argument("--max-daily-budget", type=float, default=_env_float("SENTINEL_MAX_DAILY_BUDGET_USD", None), help="Global absolute daily spend limit USD across all tokens (defaults to daily budget)")
    parser.add_argument("--max-session-budget", type=float, default=_env_float("SENTINEL_MAX_SESSION_BUDGET_USD", None), help="Optional global absolute session spend limit USD across all tokens")
    parser.add_argument("--multi-tenant", action="store_true", default=os.getenv("SENTINEL_MULTI_TENANT", "").strip().lower() in ("1", "true", "yes"), help="Require persistent client tokens for inference requests")
    parser.add_argument("--max-rpm", type=int, default=_env_int("SENTINEL_RATE_LIMIT_RPM", 30), help="Rate limit in requests per minute")

    args = parser.parse_args()
    explicit_mock = bool(args.mock)

    effective_max_daily = args.max_daily_budget if args.max_daily_budget is not None else args.daily_budget
    print(f"============================================================")
    print(f"  AI Sentinel Proxy v{__version__}")
    print(f"  Binding: {args.host}:{args.port}")
    print(f"  Multi-Tenant: {args.multi_tenant} | Session: ${args.session_budget:.2f} | Daily: ${args.daily_budget:.2f} | Max Daily: ${effective_max_daily:.2f} | Max RPM: {args.max_rpm}")
    print(f"============================================================")

    # Initialize Key Decryptor & Upstream Router
    key_manager = FernetKeyManager()
    try:
        upstream_config = key_manager.resolve_upstream_config(key_file_path=args.key_file)
        upstream_router = key_manager.resolve_upstream_router(
            upstream_config,
            routes_file=args.routes_file or None,
        )
        if upstream_router.has_any_live_key():
            route_info = f", routes: {len(upstream_router.rules)}" if upstream_router.rules else ""
            print(f"[crypto] Upstream credentials resolved (default provider: {upstream_config.provider}{route_info})")
        elif upstream_config.api_key and upstream_config.provider == "azure" and not upstream_config.endpoint:
            print("[crypto] UPSTREAM_PROVIDER=azure requires UPSTREAM_ENDPOINT; fallback to mock mode.")
            args.mock = True
        else:
            print(
                f"[crypto] No upstream key resolved (set UPSTREAM_API_KEY, SENTINEL_ROUTES_FILE, or SENTINEL_FERNET_KEY + {args.key_file}); "
                "fallback to mock mode."
            )
            args.mock = True
    except Exception as e:
        print(f"[crypto] Warning during key/route resolution: {e}; defaulting to mock mode.")
        upstream_config = key_manager.resolve_upstream_config(api_key="")
        upstream_router = key_manager.resolve_upstream_router(upstream_config, routes_json="")
        args.mock = True

    # Initialize Spend Ledger
    ledger_db = os.path.join(args.data_dir, "sentinel_ledger.sqlite")
    ledger = CostLedger(
        db_path=ledger_db,
        session_budget_usd=args.session_budget,
        daily_budget_usd=args.daily_budget,
        max_rpm=args.max_rpm,
        max_daily_budget_usd=args.max_daily_budget,
        max_session_budget_usd=args.max_session_budget,
        multi_tenant=args.multi_tenant,
    )
    print(f"[ledger] SQLite audit ledger active at: {ledger_db}")

    # Launch HTTP Server (only explicit --mock relaxes multi-tenant 401 enforcement)
    server = create_server(
        host=args.host,
        port=args.port,
        upstream_config=upstream_config,
        upstream_router=upstream_router,
        ledger=ledger,
        default_mock=args.mock,
        multi_tenant=args.multi_tenant,
        allow_unauth_mock=explicit_mock,
    )

    def handle_signal(sig, frame):
        print("\n[system] Shutting down AI Sentinel...")
        server.shutdown()
        server.server_close()
        ledger.close()
        sys.exit(0)

    signal.signal(signal.SIGINT, handle_signal)
    signal.signal(signal.SIGTERM, handle_signal)

    print(f"[system] AI Sentinel listening on http://{args.host}:{args.port}")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
        ledger.close()

if __name__ == "__main__":
    main()
