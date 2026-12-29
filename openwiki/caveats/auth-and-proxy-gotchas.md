---
type: "Implementation Caveat"
title: "Caveats: Auth, Credential Isolation, and Proxy Edge Cases"
description: "Dated production gotchas for fail-closed multi-tenant authentication, Fernet key handling, header precedence, budget scope immutability, and SSE streaming."
tags:
  - caveats
  - security
  - multi-tenant
  - fernet
  - streaming
status: "stable"
verified:
  by: "ai-agent"
  at: "2026-12-29T03:05:00Z"
sources:
  - resource: "src/ai_sentinel/crypto.py"
  - resource: "src/ai_sentinel/server.py"
  - resource: "src/ai_sentinel/ledger.py"
  - resource: "src/ai_sentinel/__main__.py"
---

# Caveats: Auth, Credential Isolation, and Proxy Edge Cases

## 1. Missing Key Fallback Must Never Disable Multi-Tenant Auth (`2026-12-10`)
- **Trap:** When neither `UPSTREAM_API_KEY` nor a decryptable `/keys/oai_key.enc` is present, `__main__.py` falls back to `default_mock=True`. If request authentication checked `if default_mock:` indiscriminately, a misconfigured key mount would silently turn off HTTP `401` enforcement under `--multi-tenant`.
- **Invariant:** `SentinelServer` tracks `allow_unauth_mock` separately from `default_mock`. Only an **explicit** `--mock` / `SENTINEL_DEFAULT_MOCK=true` relaxes multi-tenant auth; missing-key fallbacks remain strictly fail-closed (`HTTP 401`).

## 2. Header Precedence: `Authorization: Bearer` Before `api-key` (`2026-12-10`)
- **Trap:** SDKs targeting Azure endpoints sometimes send both `Authorization` and `api-key` headers.
- **Invariant:** `extract_client_token()` checks `Authorization: Bearer <token>` first and falls back to `api-key: <token>`. Invalid or revoked tokens sent on `GET /budget` intentionally return `HTTP 401` rather than silently downgrading to the unauthenticated aggregate view.

## 3. Never Commit Fernet Keys or Cloud Endpoints (`2026-12-12`)
- **Trap:** Hardcoding a default symmetric Fernet key or personal Azure endpoint breaks key isolation and turns `.enc` files into obfuscation rather than encryption.
- **Invariant:** `FernetKeyManager` has zero built-in default key and reads strictly from `SENTINEL_FERNET_KEY` (supporting both standard 44-byte `Fernet.generate_key()` keys and legacy raw 32-byte keys normalized via `base64.urlsafe_b64encode` for cross-version `cryptography` compatibility). `start.sh` loads gitignored `.env` via pure-bash `load_dotenv()` (zero `eval`/`source`) and passes `-e SENTINEL_FERNET_KEY` and `-e UPSTREAM_API_KEY` by variable name only so secret values never appear in process `argv` or `--dry-run` output.

## 4. Historical `budget_scope` Must Stay Immutable (`2026-12-10`)
- **Trap:** Moving a high-spend custom-capped token back to `"shared"` must not retroactively reclassify its earlier transactions into the shared pool, or shared-pool callers would instantly hit `HTTP 429`.
- **Invariant:** Every `transactions` row snapshots `budget_scope` (`"shared"` or `"custom"`) at write time; live budget checks sum by recorded row scope rather than joining current token caps.

## 5. `X-Mock-Mode: true` Must Not Consume Live RPM Quota (`2026-11-07`)
- **Trap:** Running test suites against a shared proxy instance can exhaust the live leaky-bucket RPM ceiling if mock calls share the same sliding window.
- **Invariant:** Mock completions and deterministic SHA-256 mock embeddings bypass both upstream dispatch and live RPM window consumption while still logging `$0.00` mock transactions for observability.
