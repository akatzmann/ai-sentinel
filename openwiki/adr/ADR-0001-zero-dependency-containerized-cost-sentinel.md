---
type: "ADR"
title: "ADR-0001: Zero-Dependency Containerized Cost Sentinel & Fernet In-Memory Key Containment"
description: "Architecture decision to build a stdlib-only containerized HTTP reverse proxy with RAM-only Fernet key decryption and a fail-closed SQLite spend ledger."
tags:
  - "adr"
  - "ai-sentinel"
  - "security"
  - "fernet"
  - "sqlite"
status: "stable"
verified:
  by: "ai-agent"
  at: "2026-12-19T20:40:00Z"
sources:
  - resource: "src/ai_sentinel/crypto.py"
  - resource: "src/ai_sentinel/ledger.py"
  - resource: "src/ai_sentinel/server.py"
---

# ADR-0001: Zero-Dependency Containerized Cost Sentinel & Fernet In-Memory Key Containment

## Status
Accepted (2026-11-07)

## Context
Third-party proxy frameworks like LiteLLM introduce severe supply-chain risks (e.g. remote code execution vulnerabilities) and heavy dependency bloat. At the same time, automated test suites and live development runs risk credential leakage and runaway API billing loops if upstream credentials are distributed across multiple projects.

## Decision
1. Implement a standalone, self-contained Python HTTP reverse proxy using strictly standard library modules (`http.server`, `urllib.request`, `sqlite3`, `json`) and `cryptography`.
2. Encapsulate the proxy in a rootless Podman/Docker container with the encrypted key file mounted read-only at `/keys/oai_key.enc`.
3. Decrypt the key in memory on container boot using Fernet derivation; downstream clients connect without credentials.
4. Enforce fail-closed budget limits via an embedded SQLite ledger.

## Consequences
- **Positive:** Zero third-party proxy attack surface, <100MB container footprint, absolute key containment, deterministic $0.00 mock replay for CI.
- **Negative:** Limited to OpenAI-compatible and Azure endpoints; complex multi-provider routing requires code additions.
