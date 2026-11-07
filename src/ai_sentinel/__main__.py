import os
import sys
import signal
import argparse
from ai_sentinel.crypto import FernetKeyManager
from ai_sentinel.ledger import CostLedger
from ai_sentinel.server import create_server

def main():
    parser = argparse.ArgumentParser(description="AI Cost Sentinel & Token Proxy")
    parser.add_argument("--host", default=os.getenv("SENTINEL_HOST", "0.0.0.0"), help="Host to bind")
    parser.add_argument("--port", type=int, default=int(os.getenv("SENTINEL_PORT", "8088")), help="Port to bind")
    parser.add_argument("--key-file", default=os.getenv("SENTINEL_KEY_FILE", "/keys/oai_key.enc"), help="Path to Fernet encrypted key file")
    parser.add_argument("--data-dir", default=os.getenv("SENTINEL_DATA_DIR", "/data"), help="Directory for SQLite ledger")
    parser.add_argument("--mock", action="store_true", default=os.getenv("SENTINEL_DEFAULT_MOCK", "").lower() == "true", help="Run in mock mode")
    parser.add_argument("--session-budget", type=float, default=float(os.getenv("SENTINEL_SESSION_BUDGET_USD", "0.10")), help="Session spend limit USD")
    parser.add_argument("--daily-budget", type=float, default=float(os.getenv("SENTINEL_DAILY_BUDGET_USD", "1.00")), help="Daily spend limit USD")
    parser.add_argument("--max-rpm", type=int, default=int(os.getenv("SENTINEL_RATE_LIMIT_RPM", "30")), help="Rate limit in requests per minute")

    args = parser.parse_args()

    print(f"============================================================")
    print(f"  AI Sentinel Proxy v0.1.0")
    print(f"  Binding: {args.host}:{args.port}")
    print(f"  Session Budget: ${args.session_budget:.2f} | Daily: ${args.daily_budget:.2f} | Max RPM: {args.max_rpm}")
    print(f"============================================================")

    # Initialize Key Decryptor & Upstream
    key_manager = FernetKeyManager()
    try:
        upstream_config = key_manager.resolve_upstream_config(key_file_path=args.key_file)
        if upstream_config.api_key:
            print(f"[crypto] Upstream credentials decrypted successfully (provider: {upstream_config.provider})")
        else:
            print(f"[crypto] No upstream key found at {args.key_file}; fallback to mock mode.")
            args.mock = True
    except Exception as e:
        print(f"[crypto] Warning during key decryption: {e}; defaulting to mock mode.")
        upstream_config = key_manager.resolve_upstream_config(api_key="")
        args.mock = True

    # Initialize Spend Ledger
    ledger_db = os.path.join(args.data_dir, "sentinel_ledger.sqlite")
    ledger = CostLedger(
        db_path=ledger_db,
        session_budget_usd=args.session_budget,
        daily_budget_usd=args.daily_budget,
        max_rpm=args.max_rpm
    )
    print(f"[ledger] SQLite audit ledger active at: {ledger_db}")

    # Launch HTTP Server
    server = create_server(
        host=args.host,
        port=args.port,
        upstream_config=upstream_config,
        ledger=ledger,
        default_mock=args.mock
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
