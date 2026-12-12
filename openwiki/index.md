---
okf_version: "0.2"
---

# OpenWiki - AI Sentinel Encyclopedia & Institutional Memory

This directory is the Single Source of Truth (SSOT) for `ai-sentinel`'s architecture, architectural decisions (ADRs), and dated production caveats.

![AI Sentinel OpenWiki Knowledge Graph](knowledge-graph.svg)

## Map of Knowledge

### Architecture
- **[AI Sentinel Proxy Architecture](architecture/ai-sentinel.md):** System topology, SQLite WAL schema, three-gate budget engine, runtime entrypoints, and verification evidence.

### Architectural Decision Records (ADRs)
- **[ADR-0001: Zero-Dependency Containerized Cost Sentinel](adr/ADR-0001-zero-dependency-containerized-cost-sentinel.md):** Why stdlib HTTP + SQLite + RAM-only Fernet beats heavy third-party proxy stacks.
- **[ADR-0002: Opt-In Multi-Tenant Client Token Guarding](adr/ADR-0002-opt-in-multi-tenant-token-guarding.md):** Native `Bearer`/`api-key` auth, shared-vs-custom caps bounded by a global ceiling, and zero-HTTP-surface token CLI.

### Implementation Caveats
- **[Auth, Credential Isolation & Proxy Gotchas](caveats/auth-and-proxy-gotchas.md):** Fail-closed missing-key auth, header precedence, env-only Fernet handling, immutable historical `budget_scope`, and zero-RPM-cost mocking.

### Governance
- **[OpenWiki Charter (`INSTRUCTIONS.md`)](INSTRUCTIONS.md):** Taxonomy and sync rules across the Six-Pillar workflow.
