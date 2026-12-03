# Proposal: `add-openapi-and-docs`

## Problem
`ai-sentinel` exposes chat completions, embeddings, model listing, health, budget, and metrics endpoints on Python's stdlib `ThreadingHTTPServer`, but has no route-discovery endpoint (`GET /` returns `404`), no OpenAPI specification, and no human-readable browser reference. Users and tools must read `README.md` or `server.py` to discover available routes and payloads.

## Goals
1. Provide a machine-readable **OpenAPI 3.1.0** specification at `GET /openapi.json` covering every live HTTP route, header parameter (`X-Mock-Mode`), request/response schema, and active runtime defaults (`provider`, `default_model`, `default_embedding_model`).
2. Provide a compact CLI-friendly JSON index at `GET /` listing all endpoints and linking to `/docs` and `/openapi.json`.
3. Provide a clean, self-contained, **zero-CDN offline HTML UI** at `GET /docs` (and `/docs/`) that dynamically renders `/openapi.json`, displays schemas and `curl` snippets, and includes a safe interactive "Try it" runner (defaulting `X-Mock-Mode: true` on `POST` calls so users do not accidentally consume live API budget).
4. Derive all three outputs from a single route catalog module (`src/ai_sentinel/openapi.py`) with zero new runtime dependencies (`Containerfile` keeps only `cryptography`).

## Non-Goals
- Adopting FastAPI, Starlette, Uvicorn, or external Swagger UI CDN bundles.
- Changing any existing chat completion, embeddings, budget, or key decryption behavior.
