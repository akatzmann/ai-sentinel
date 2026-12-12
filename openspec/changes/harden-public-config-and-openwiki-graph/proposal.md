# Proposal: Harden Public Credential Configuration & Add OpenWiki Knowledge Graph

## Why
Before mirroring `ai-sentinel` publicly as a clean standalone project and Six-Pillar reference repository, two operator-specific defaults must be removed from source and tests:
1. `src/ai_sentinel/crypto.py` currently embeds a hardcoded default Fernet key and a personal Azure OpenAI endpoint URL. Neither belongs in application source or version control.
2. First-time external users expect standard OpenAI defaults (`UPSTREAM_PROVIDER=openai`, `https://api.openai.com`, `gpt-4o-mini`), direct `UPSTREAM_API_KEY` or zero-setup `--mock` onboarding, and an explicit `SENTINEL_FERNET_KEY` environment contract when using encrypted `.enc` key files.
3. Adding `openwiki/caveats/` and a Light-First editorial OpenWiki Knowledge Graph (static SVG + interactive web view) completes all three OpenWiki documentation tiers (architecture, ADRs, caveats) and gives external visitors an immediate map across specs, ADRs, caveats, and code.

## What Changes
- Remove hardcoded default Fernet key and personal Azure endpoint from `src/ai_sentinel/crypto.py` and `tests/test_crypto.py`.
- Load Fernet decryption key strictly from explicit argument or `SENTINEL_FERNET_KEY` environment variable (supporting both standard 44-byte Fernet base64 keys and raw 32-byte keys encoded via `urlsafe_b64encode`), failing closed to mock mode with an explicit message when encrypted decryption is attempted without a key.
- Default `UPSTREAM_PROVIDER` to `openai`, default `UPSTREAM_ENDPOINT` to `https://api.openai.com` for OpenAI (or `https://router.huggingface.co` for HuggingFace), and require an explicit `UPSTREAM_ENDPOINT` for `azure`. Update `start.sh` to forward `SENTINEL_FERNET_KEY` and `UPSTREAM_API_KEY` when set, allow starting with `UPSTREAM_API_KEY` without requiring a local `.enc` file, and default `DEFAULT_MODEL` to `gpt-4o-mini`.
- Add `openwiki/caveats/auth-and-proxy-gotchas.md`, `openwiki/knowledge-graph.svg`, an interactive Knowledge Graph explorer in `static-pages/index.html`, and an external-user-first Quick Start in `README.md` (with zero local host paths or environment-specific strings).

## Impact
- **Security:** Zero symmetric keys or personal cloud endpoints in source or tests.
- **Usability:** Works out of the box for any developer via `--mock`, `UPSTREAM_API_KEY`, or user-supplied `SENTINEL_FERNET_KEY` + `.enc` file.
- **Existing Operator Compatibility:** Existing Azure + Fernet deployments continue working cleanly by supplying `SENTINEL_FERNET_KEY`, `UPSTREAM_PROVIDER=azure`, and `UPSTREAM_ENDPOINT` in the host container environment.
