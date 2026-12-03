# Design: `add-openapi-and-docs`

## Ponytail Decision Ladder Evaluation
- **Rung 1 (YAGNI):** Needed for self-documenting proxy discovery by humans, scripts, and agents.
- **Rung 2 (Existing codebase):** `server.py` uses stdlib `BaseHTTPRequestHandler` and already handles JSON serialization and CORS.
- **Rung 3-5 (Stdlib / Native / Installed deps):** Python's stdlib (`json`, `http.server`) suffices completely. Adding FastAPI/Swagger UI would bloat the container and violate ADR-0001 (zero web framework dependencies) while introducing CDN dependencies.
- **Rung 7 (Minimum clean implementation):** One cohesive stdlib module `src/ai_sentinel/openapi.py` acting as the Single Source of Truth for route metadata, OpenAPI 3.1 JSON generation, root index generation, and offline HTML docs rendering, wired into three concise branches in `SentinelRequestHandler.do_GET`.

## Architecture
1. **`src/ai_sentinel/openapi.py`**:
   - `ROUTE_CATALOG`: Canonical ordered list of route specifications (`method`, `path`, `tag`, `summary`, `description`, `operation_id`, `parameters`, `request_example`, `request_schema_ref`, `response_schema_ref`, `error_codes`).
   - `build_openapi_spec(version, provider, default_model, default_embedding_model) -> dict`: Builds an OpenAPI `3.1.0` JSON document (`openapi`, `info`, `tags`, `paths`, `components`) using `ROUTE_CATALOG` and injecting live runtime defaults into descriptions/examples.
   - `build_root_index(version, provider, default_model, default_embedding_model) -> dict`: Returns compact JSON (`service`, `version`, `provider`, `default_model`, `default_embedding_model`, `docs`, `openapi`, `endpoints`) directly derived from `ROUTE_CATALOG`.
   - `render_docs_html(version) -> str`: Returns a self-contained HTML5 page with inline CSS/JS (zero external URLs, zero `<script src>` or `<link href>` to CDNs). Client JS fetches `/openapi.json`, builds DOM nodes safely via `document.createElement` / `textContent` (avoiding raw `innerHTML` XSS), groups endpoints by tag, generates ready-to-copy `curl` commands, and offers an interactive "Try it" panel with `X-Mock-Mode: true` enabled by default for `POST` requests.
2. **`src/ai_sentinel/server.py`**:
   - Adds `send_html_response(status_code, html_body)` with `Content-Type: text/html; charset=utf-8` and `X-Content-Type-Options: nosniff`.
   - Routes `GET /`, `GET /openapi.json`, and `GET /docs` (and `/docs/`) in `do_GET`.
3. **Verification Strategy**:
   - Unit tests verifying `GET /`, `GET /openapi.json`, and `GET /docs` payloads, headers, exact `(method, path)` parity between `GET /` and `GET /openapi.json`, liveness check confirming every documented `GET` path returns HTTP 200, and zero external CDN URLs in `/docs` HTML.
   - Live rootless Podman container E2E assertions in `tests/test_container.py`.
