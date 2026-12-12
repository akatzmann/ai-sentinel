# Design: Public Credential Hardening & OpenWiki Knowledge Graph

## Ponytail Decision Ladder Review
- **Rung 1 (YAGNI):** No new CLI subcommand for key encryption is needed; a 3-line stdlib+`cryptography` snippet in `README.md` lets users generate and encrypt their own key without adding CLI maintenance surface.
- **Rung 2 (Reuse):** Reuse existing `FernetKeyManager`, `start.sh` runtime pass-through, and `openwiki/` structure.
- **Rung 3-4 (Stdlib/Native):** Keep `crypto.py` strictly on Python stdlib + `cryptography.fernet.Fernet`, and render `openwiki/knowledge-graph.svg` + interactive `static-pages/index.html` with zero external libraries or CDN scripts.

## Key Technical Decisions
1. **Strict Environment-Provided Fernet Key (`SENTINEL_FERNET_KEY`):**
   - `FernetKeyManager(fernet_key: Optional[bytes | str] = None)` reads from the explicit argument or `os.getenv("SENTINEL_FERNET_KEY")`.
   - Key normalization supports both:
     - Standard 44-byte URL-safe base64 Fernet keys (`Fernet.generate_key()` output), validated by `Fernet(...)` directly.
     - Raw 32-byte keys (legacy compatibility), encoded via `base64.urlsafe_b64encode(...)`.
   - When `fernet_key` is omitted and `SENTINEL_FERNET_KEY` is unset, `FernetKeyManager` initializes with `self.cipher = None` so `resolve_upstream_config` can still succeed with `UPSTREAM_API_KEY` or fall back cleanly to mock mode, while calling `decrypt_bytes` / `decrypt_file` raises a clear `ValueError("SENTINEL_FERNET_KEY is not configured")`.
2. **Portable Upstream Defaults:**
   - Default `UPSTREAM_PROVIDER`: `"openai"`.
   - Default `UPSTREAM_ENDPOINT`: `"https://api.openai.com"` when provider is `"openai"`, `"https://router.huggingface.co"` when `"huggingface"`, and `""` when `"azure"` (requiring explicit `UPSTREAM_ENDPOINT` for Azure deployments).
   - `start.sh` defaults `DEFAULT_MODEL` to `gpt-4o-mini`, forwards `UPSTREAM_API_KEY` and `SENTINEL_FERNET_KEY` into the container when set in the caller environment, and allows starting live containers with `UPSTREAM_API_KEY` without requiring `--key-file` to exist on disk.
3. **OpenWiki Knowledge Graph & Caveats:**
   - Add `openwiki/caveats/auth-and-proxy-gotchas.md` documenting real runtime invariants (fail-closed multi-tenant startup, `Bearer` vs `api-key` header precedence, Fernet key env isolation, SSE usage accounting).
   - Author a clean Light-First 60-30-10 editorial SVG (`openwiki/knowledge-graph.svg`, `960x560` viewBox, cobalt focal hue, amber caveat floor, `data-node-id` regions) visually verified at 2x Retina PNG via headless Chrome, and embed it in `openwiki/index.md`, `README.md`, and as an interactive clickable map in `static-pages/index.html`.
