---
type: "ADR"
title: "ADR-0002: Opt-In Multi-Tenant Client Token Guarding and Three-Gate USD Budgeting"
description: "Architecture decision to add backward-compatible multi-tenant client token auth over native OpenAI/Azure headers, shared-vs-custom per-token caps bounded by a global hard ceiling, and a zero-HTTP-surface SQLite token CLI."
tags:
  - "adr"
  - "ai-sentinel"
  - "multi-tenant"
  - "security"
  - "budgeting"
status: "stable"
verified:
  by: "ai-agent"
  at: "2026-12-10T21:55:00Z"
---

# ADR-0002: Opt-In Multi-Tenant Client Token Guarding and Three-Gate USD Budgeting

## Status
Accepted (2026-12-10) — extends [ADR-0001](ADR-0001-zero-dependency-containerized-cost-sentinel.md)

## Context
In single-tenant mode, AI Sentinel intentionally accepts any dummy client API key (`sentinel-local`) or no key at all. On shared host networks or multi-app setups, this allows unattributed containers or local apps to consume upstream LLM credits without per-client limits or revocation controls.

## Decision
1. **100% Backward-Compatible Opt-In Toggle:** Gate multi-tenant enforcement behind `--multi-tenant` / `SENTINEL_MULTI_TENANT=true` (default `false`). When disabled, existing unauthenticated/dummy-key clients remain completely unaffected.
2. **Native Standard-API Authentication (Zero New Client APIs):** Authenticate client tokens directly from standard `Authorization: Bearer <token>` (OpenAI/HF SDKs) and `api-key: <token>` (Azure SDKs) headers using constant-time SHA-256 hash comparison (`hmac.compare_digest`). Generate tokens with `sk-snt-` prefix via Python stdlib `secrets.token_urlsafe(24)` and persist only SHA-256 hashes + safe prefixes in `/data/sentinel_ledger.sqlite`.
3. **Fail-Closed Auth Semantics:** When `--multi-tenant` is enabled without explicit `--mock`, missing, unknown, or revoked tokens fail closed with HTTP `401` (`invalid_api_key`) across all chat, embedding, and `X-Mock-Mode: true` requests—including if the upstream key file is missing or unreadable. `GET /budget` remains readable without auth for `./start.sh status`, returns a caller-scoped `token` summary when authenticated, and returns HTTP `401` when given an invalid or revoked token.
4. **Simplified Shared-vs-Custom Rule + Three-Gate Budget Model:** Eliminate any redundant mode flag:
   - Tokens with no custom cap (`daily_budget_usd` and `session_budget_usd` unset) draw from the shared `--daily-budget` / `--session-budget` pool.
   - Tokens with a per-token cap configured are automatically exempt from the shared pool and enforced against their own cap(s).
   - A global absolute ceiling (`--max-daily-budget`, defaulting fail-closed to `--daily-budget`, plus optional `--max-session-budget`) caps combined live spend across all tokens (`shared` + `custom`).
   - Record immutable `budget_scope` (`"shared"` | `"custom"`) on every transaction row so later cap edits never retroactively corrupt shared-pool accounting.
5. **Zero-HTTP-Surface Live Token Management:** Manage tokens strictly via `python3 -m ai_sentinel token <create|list|set|revoke>` and `./start.sh token ...` (using `podman/docker exec` on running containers or ephemeral `--rm` volume mounts when stopped). SQLite WAL mediates immediate live updates with zero container restarts and zero HTTP admin attack surface.

## Consequences
- **Positive:** Preserves ADR-0001's zero-dependency (`stdlib + cryptography`) invariant, requires zero SDK/API changes in client apps, supports live token provisioning/cap edits/revocation without restarts, and enforces fail-closed global spend safety.
- **Negative:** Per-token RPM limits are intentionally excluded (global `SENTINEL_RATE_LIMIT_RPM` protects upstream quotas); operators managing custom-capped tokens above the default pool must explicitly raise `--max-daily-budget`.
