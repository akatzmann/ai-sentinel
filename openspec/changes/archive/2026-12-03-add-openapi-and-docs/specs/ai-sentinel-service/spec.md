# Spec Delta

## ADDED Requirements

### Requirement: Self-Documenting OpenAPI Specification, Root Index, and Offline Docs UI
The system SHALL expose `GET /`, `GET /openapi.json`, and `GET /docs` (including `/docs/`) generated from a single stdlib route catalog with zero external runtime or CDN dependencies.

#### Scenario: Root endpoint returns compact discovery index
- **WHEN** a GET request is sent to `/`
- **THEN** the sentinel SHALL return HTTP 200 JSON containing `service`, `version`, `provider`, `default_model`, `default_embedding_model`, `docs` (`"/docs"`), `openapi` (`"/openapi.json"`), and an `endpoints` list matching every route documented in `/openapi.json`

#### Scenario: OpenAPI endpoint returns valid OpenAPI 3.1 schema
- **WHEN** a GET request is sent to `/openapi.json`
- **THEN** the sentinel SHALL return HTTP 200 JSON with `openapi: "3.1.0"`, `info`, `tags`, `components`, and `paths` covering all discovery, observability, chat completion, and embedding routes including `X-Mock-Mode` and active runtime default models

#### Scenario: Docs endpoint serves offline interactive HTML reference
- **WHEN** a GET request is sent to `/docs` or `/docs/`
- **THEN** the sentinel SHALL return HTTP 200 `text/html; charset=utf-8` containing a self-contained browser UI that fetches `/openapi.json`, makes zero external CDN script/stylesheet references, and defaults `X-Mock-Mode: true` on interactive `POST` requests
