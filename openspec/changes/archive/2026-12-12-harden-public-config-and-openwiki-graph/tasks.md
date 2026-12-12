# Tasks: Harden Public Credential Config & OpenWiki Knowledge Graph

- **Beads Epic:** `bd-1au`

## 1. Public Config & Credential Hardening
- [x] 1.1 (`bd-1au.1`) Remove hardcoded Fernet key and personal Azure endpoint from `src/ai_sentinel/crypto.py`, `start.sh`, and tests; support `SENTINEL_FERNET_KEY` (44-byte Fernet or 32-byte raw), `UPSTREAM_API_KEY` passthrough in `start.sh`, and portable OpenAI defaults (`gpt-4o-mini`, `https://api.openai.com`) via TDD.

## 2. OpenWiki Caveats, Knowledge Graph & Public README Polish
- [x] 2.1 (`bd-1au.2`) Add `openwiki/caveats/auth-and-proxy-gotchas.md`, bespoke Light-First editorial `openwiki/knowledge-graph.svg` (visually verified via headless Chrome), interactive knowledge graph in `static-pages/index.html`, updated `openwiki/index.md`, generalized `AGENTS.md`, and external-user-first `README.md`.
