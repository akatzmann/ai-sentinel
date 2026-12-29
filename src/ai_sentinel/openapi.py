"""Single-source route catalog, OpenAPI 3.1.0 generator, and offline HTML docs UI."""

from typing import Any, Dict, List


def _route_catalog(default_model: str, default_embedding_model: str) -> List[Dict[str, Any]]:
    """Canonical route catalog powering GET /, GET /openapi.json, and GET /docs."""
    chat_example = {
        "model": default_model,
        "messages": [{"role": "user", "content": "Hello AI Sentinel!"}],
        "stream": False,
    }
    embed_example = {
        "model": default_embedding_model,
        "input": ["semantic collapse", "scarcity constraint"],
    }
    audio_example = {
        "model": "gpt-4o-mini-tts",
        "voice": "ash",
        "input": "Willkommen zur Live-Analyse!",
        "instructions": "Speak like an enthusiastic German sports commentator.",
        "response_format": "mp3",
    }
    return [
        {
            "method": "GET",
            "path": "/",
            "tag": "Discovery",
            "operation_id": "getRootIndex",
            "summary": "Compact JSON endpoint index",
            "description": "Returns service metadata, active defaults, links to /docs and /openapi.json, and all available endpoints.",
            "response_schema": "RootIndexResponse",
            "content_type": "application/json",
        },
        {
            "method": "GET",
            "path": "/openapi.json",
            "tag": "Discovery",
            "operation_id": "getOpenApiSpec",
            "summary": "OpenAPI 3.1.0 JSON schema",
            "description": "Machine-readable OpenAPI 3.1.0 contract describing all routes, headers, and request/response schemas.",
            "response_schema": "OpenApiDocument",
            "content_type": "application/json",
        },
        {
            "method": "GET",
            "path": "/docs",
            "tag": "Discovery",
            "operation_id": "getDocsHtml",
            "summary": "Offline interactive HTML API reference",
            "description": "Self-contained zero-CDN browser documentation UI rendered from /openapi.json with safe mock-by-default Try It execution.",
            "response_schema": None,
            "content_type": "text/html",
        },
        {
            "method": "GET",
            "path": "/health",
            "tag": "Observability",
            "operation_id": "getHealth",
            "summary": "Service health and active defaults",
            "description": "Reports proxy liveness, upstream provider, default chat/embedding models, key load state, and UNIX timestamp.",
            "response_schema": "HealthResponse",
            "content_type": "application/json",
        },
        {
            "method": "GET",
            "path": "/budget",
            "tag": "Observability",
            "operation_id": "getBudget",
            "summary": "Session and daily spend budget status",
            "description": "Returns cumulative spend, remaining session/daily allowances, rate limit configuration, and transaction counts.",
            "response_schema": "BudgetResponse",
            "content_type": "application/json",
        },
        {
            "method": "GET",
            "path": "/metrics",
            "tag": "Observability",
            "operation_id": "getMetrics",
            "summary": "Token and request metrics by model",
            "description": "Returns aggregated prompt/completion token usage, spend, and call counts grouped by model.",
            "response_schema": "MetricsResponse",
            "content_type": "application/json",
        },
        {
            "method": "GET",
            "path": "/v1/models",
            "tag": "Observability",
            "operation_id": "listModels",
            "summary": "OpenAI-compatible model catalog",
            "description": "Lists configured default and built-in chat and embedding model identifiers.",
            "response_schema": "ModelListResponse",
            "content_type": "application/json",
        },
        {
            "method": "POST",
            "path": "/v1/chat/completions",
            "tag": "Inference",
            "operation_id": "createChatCompletion",
            "summary": "OpenAI-compatible chat completions proxy",
            "description": "Forwards streaming or non-streaming chat completion requests with fail-closed budget enforcement, or returns a $0.00 deterministic mock when X-Mock-Mode: true.",
            "request_schema": "ChatCompletionRequest",
            "response_schema": "ChatCompletionResponse",
            "request_example": chat_example,
            "supports_mock": True,
            "content_type": "application/json",
        },
        {
            "method": "POST",
            "path": "/hf/v1/chat/completions",
            "tag": "Inference",
            "operation_id": "createHfChatCompletion",
            "summary": "Hugging Face router chat completions proxy",
            "description": "Alias for chat completions compatible with Hugging Face OpenAI-style router clients.",
            "request_schema": "ChatCompletionRequest",
            "response_schema": "ChatCompletionResponse",
            "request_example": chat_example,
            "supports_mock": True,
            "content_type": "application/json",
        },
        {
            "method": "POST",
            "path": "/openai/deployments/{deployment}/chat/completions",
            "tag": "Inference",
            "operation_id": "createAzureChatCompletion",
            "summary": "Azure OpenAI deployment chat completions proxy",
            "description": "Extracts the target model from {deployment} when omitted in the JSON body and proxies with budget enforcement.",
            "path_params": [
                {
                    "name": "deployment",
                    "in": "path",
                    "required": True,
                    "description": "Azure OpenAI deployment / model name.",
                    "schema": {"type": "string", "example": default_model},
                }
            ],
            "request_schema": "ChatCompletionRequest",
            "response_schema": "ChatCompletionResponse",
            "request_example": {"messages": [{"role": "user", "content": "Hello Azure Sentinel!"}], "stream": False},
            "supports_mock": True,
            "content_type": "application/json",
        },
        {
            "method": "POST",
            "path": "/v1/embeddings",
            "tag": "Inference",
            "operation_id": "createEmbeddings",
            "summary": "OpenAI-compatible embeddings proxy",
            "description": "Accepts a string or non-empty list of strings in input and returns live upstream or deterministic SHA-256 unit-normalized mock embeddings.",
            "request_schema": "EmbeddingRequest",
            "response_schema": "EmbeddingResponse",
            "request_example": embed_example,
            "supports_mock": True,
            "content_type": "application/json",
        },
        {
            "method": "POST",
            "path": "/hf/v1/embeddings",
            "tag": "Inference",
            "operation_id": "createHfEmbeddings",
            "summary": "Hugging Face router embeddings proxy",
            "description": "Alias for embeddings compatible with Hugging Face OpenAI-style router clients.",
            "request_schema": "EmbeddingRequest",
            "response_schema": "EmbeddingResponse",
            "request_example": embed_example,
            "supports_mock": True,
            "content_type": "application/json",
        },
        {
            "method": "POST",
            "path": "/openai/deployments/{deployment}/embeddings",
            "tag": "Inference",
            "operation_id": "createAzureEmbeddings",
            "summary": "Azure OpenAI deployment embeddings proxy",
            "description": "Extracts the embedding model from {deployment} when omitted in the JSON body and proxies with budget enforcement.",
            "path_params": [
                {
                    "name": "deployment",
                    "in": "path",
                    "required": True,
                    "description": "Azure OpenAI embedding deployment / model name.",
                    "schema": {"type": "string", "example": default_embedding_model},
                }
            ],
            "request_schema": "EmbeddingRequest",
            "response_schema": "EmbeddingResponse",
            "request_example": {"input": ["azure semantic check"]},
            "supports_mock": True,
            "content_type": "application/json",
        },
        {
            "method": "POST",
            "path": "/v1/audio/speech",
            "tag": "Inference",
            "operation_id": "createAudioSpeech",
            "summary": "OpenAI-compatible text-to-speech audio proxy",
            "description": "Forwards text-to-speech requests (including gpt-4o-mini-tts instructions, tts, and tts-hd) to the matched upstream route, returning binary audio with fail-closed budget enforcement or a $0.00 silent MP3 mock.",
            "request_schema": "AudioSpeechRequest",
            "response_schema": None,
            "request_example": audio_example,
            "supports_mock": True,
            "content_type": "audio/mpeg",
        },
        {
            "method": "POST",
            "path": "/openai/deployments/{deployment}/audio/speech",
            "tag": "Inference",
            "operation_id": "createAzureAudioSpeech",
            "summary": "Azure OpenAI deployment text-to-speech proxy",
            "description": "Extracts the TTS model/deployment from {deployment} when omitted in the JSON body and proxies binary audio with fail-closed budget enforcement.",
            "path_params": [
                {
                    "name": "deployment",
                    "in": "path",
                    "required": True,
                    "description": "Azure OpenAI TTS deployment / model name (e.g. gpt-4o-mini-tts, tts-hd).",
                    "schema": {"type": "string", "example": "gpt-4o-mini-tts"},
                }
            ],
            "request_schema": "AudioSpeechRequest",
            "response_schema": None,
            "request_example": {"voice": "ash", "input": "Azure speech check"},
            "supports_mock": True,
            "content_type": "audio/mpeg",
        },
    ]


def build_root_index(
    version: str,
    provider: str,
    default_model: str,
    default_embedding_model: str,
    multi_tenant: bool = False,
) -> Dict[str, Any]:
    """Builds the compact JSON discovery payload served at GET /."""
    routes = _route_catalog(default_model, default_embedding_model)
    return {
        "service": "ai-sentinel",
        "version": version,
        "provider": provider,
        "default_model": default_model,
        "default_embedding_model": default_embedding_model,
        "multi_tenant": bool(multi_tenant),
        "docs": "/docs",
        "openapi": "/openapi.json",
        "endpoints": [
            {
                "method": r["method"],
                "path": r["path"],
                "tag": r["tag"],
                "summary": r["summary"],
            }
            for r in routes
        ],
    }


def build_openapi_spec(
    version: str,
    provider: str,
    default_model: str,
    default_embedding_model: str,
    multi_tenant: bool = False,
) -> Dict[str, Any]:
    """Builds a valid OpenAPI 3.1.0 specification derived from the canonical route catalog."""
    routes = _route_catalog(default_model, default_embedding_model)
    paths: Dict[str, Dict[str, Any]] = {}

    for r in routes:
        method_key = r["method"].lower()
        op: Dict[str, Any] = {
            "operationId": r["operation_id"],
            "tags": [r["tag"]],
            "summary": r["summary"],
            "description": r["description"],
        }

        params: List[Dict[str, Any]] = list(r.get("path_params", []))
        if r.get("supports_mock"):
            params.append({"$ref": "#/components/parameters/XMockMode"})
        if params:
            op["parameters"] = params

        if "request_schema" in r:
            op["requestBody"] = {
                "required": True,
                "content": {
                    "application/json": {
                        "schema": {"$ref": f"#/components/schemas/{r['request_schema']}"},
                        "example": r.get("request_example", {}),
                    }
                },
            }

        ok_content_type = r["content_type"]
        if r.get("response_schema"):
            ok_content = {
                ok_content_type: {
                    "schema": {"$ref": f"#/components/schemas/{r['response_schema']}"}
                }
            }
        else:
            schema = {"type": "string", "format": "binary"} if ok_content_type.startswith("audio/") else {"type": "string"}
            ok_content = {ok_content_type: {"schema": schema}}

        responses: Dict[str, Any] = {
            "200": {
                "description": "Successful response.",
                "content": ok_content,
            }
        }
        if r["method"] == "POST":
            op["security"] = (
                [{"BearerAuth": []}, {"ApiKeyAuth": []}]
                if multi_tenant
                else [{}, {"BearerAuth": []}, {"ApiKeyAuth": []}]
            )
            responses["400"] = {
                "description": "Malformed JSON or invalid request fields.",
                "content": {"application/json": {"schema": {"$ref": "#/components/schemas/ErrorResponse"}}},
            }
            responses["401"] = {
                "description": "Missing, invalid, or revoked client token when --multi-tenant is enabled.",
                "content": {"application/json": {"schema": {"$ref": "#/components/schemas/ErrorResponse"}}},
            }
            responses["429"] = {
                "description": "Fail-closed session/daily/global budget or RPM ceiling exceeded.",
                "content": {"application/json": {"schema": {"$ref": "#/components/schemas/ErrorResponse"}}},
            }
            responses["502"] = {
                "description": "Upstream provider transport failure.",
                "content": {"application/json": {"schema": {"$ref": "#/components/schemas/ErrorResponse"}}},
            }
        elif r["path"] == "/budget":
            op["security"] = [{}, {"BearerAuth": []}, {"ApiKeyAuth": []}]
            responses["401"] = {
                "description": "Invalid or revoked client token supplied when --multi-tenant is enabled.",
                "content": {"application/json": {"schema": {"$ref": "#/components/schemas/ErrorResponse"}}},
            }
        op["responses"] = responses

        paths.setdefault(r["path"], {})[method_key] = op

    return {
        "openapi": "3.1.0",
        "info": {
            "title": "AI Sentinel Proxy API",
            "version": version,
            "description": (
                "Zero-dependency containerized AI credential proxy with in-memory Fernet decryption, "
                "fail-closed spend/rate budgeting, and deterministic $0.00 mock mode."
            ),
        },
        "x-sentinel-runtime": {
            "provider": provider,
            "default_model": default_model,
            "default_embedding_model": default_embedding_model,
            "multi_tenant": bool(multi_tenant),
        },
        "tags": [
            {"name": "Discovery", "description": "Endpoint catalog, OpenAPI schema, and interactive docs."},
            {"name": "Observability", "description": "Health, budget ceilings, token metrics, and model inventory."},
            {"name": "Inference", "description": "OpenAI, Azure OpenAI, and Hugging Face compatible proxy routes."},
        ],
        "paths": paths,
        "components": {
            "securitySchemes": {
                "BearerAuth": {
                    "type": "http",
                    "scheme": "bearer",
                    "description": "Standard OpenAI/HuggingFace client token (Authorization: Bearer sk-snt-...) required when --multi-tenant is enabled.",
                },
                "ApiKeyAuth": {
                    "type": "apiKey",
                    "in": "header",
                    "name": "api-key",
                    "description": "Standard Azure OpenAI client token header (api-key: sk-snt-...) required when --multi-tenant is enabled.",
                },
            },
            "parameters": {
                "XMockMode": {
                    "name": "X-Mock-Mode",
                    "in": "header",
                    "required": False,
                    "description": "Set to 'true' to bypass upstream calls and return deterministic $0.00 mock responses without consuming live RPM quota.",
                    "schema": {"type": "string", "enum": ["true", "false"], "default": "false"},
                }
            },
            "schemas": {
                "EndpointSummary": {
                    "type": "object",
                    "properties": {
                        "method": {"type": "string"},
                        "path": {"type": "string"},
                        "tag": {"type": "string"},
                        "summary": {"type": "string"},
                    },
                    "required": ["method", "path", "tag", "summary"],
                },
                "RootIndexResponse": {
                    "type": "object",
                    "properties": {
                        "service": {"type": "string", "example": "ai-sentinel"},
                        "version": {"type": "string", "example": version},
                        "provider": {"type": "string", "example": provider},
                        "default_model": {"type": "string", "example": default_model},
                        "default_embedding_model": {"type": "string", "example": default_embedding_model},
                        "multi_tenant": {"type": "boolean", "example": bool(multi_tenant)},
                        "docs": {"type": "string", "example": "/docs"},
                        "openapi": {"type": "string", "example": "/openapi.json"},
                        "endpoints": {
                            "type": "array",
                            "items": {"$ref": "#/components/schemas/EndpointSummary"},
                        },
                    },
                },
                "OpenApiDocument": {
                    "type": "object",
                    "description": "OpenAPI 3.1.0 specification object.",
                },
                "HealthResponse": {
                    "type": "object",
                    "properties": {
                        "status": {"type": "string", "example": "healthy"},
                        "provider": {"type": "string", "example": provider},
                        "default_model": {"type": "string", "example": default_model},
                        "default_embedding_model": {"type": "string", "example": default_embedding_model},
                        "multi_tenant": {"type": "boolean", "example": bool(multi_tenant)},
                        "default_mock": {"type": "boolean"},
                        "has_key": {"type": "boolean"},
                        "timestamp": {"type": "integer"},
                    },
                },
                "TokenBudgetSummary": {
                    "type": "object",
                    "properties": {
                        "label": {"type": "string"},
                        "prefix": {"type": "string"},
                        "scope": {"type": "string", "enum": ["shared", "custom"]},
                        "daily_spend_usd": {"type": "number"},
                        "daily_budget_usd": {"type": ["number", "null"]},
                        "daily_remaining_usd": {"type": ["number", "null"]},
                        "session_spend_usd": {"type": "number"},
                        "session_budget_usd": {"type": ["number", "null"]},
                        "session_remaining_usd": {"type": ["number", "null"]},
                    },
                },
                "BudgetResponse": {
                    "type": "object",
                    "properties": {
                        "session_spend_usd": {"type": "number"},
                        "session_budget_usd": {"type": "number"},
                        "session_remaining_usd": {"type": "number"},
                        "daily_spend_usd": {"type": "number"},
                        "daily_budget_usd": {"type": "number"},
                        "daily_remaining_usd": {"type": "number"},
                        "max_rpm": {"type": "integer"},
                        "total_transactions": {"type": "integer"},
                        "mock_transactions": {"type": "integer"},
                        "live_transactions": {"type": "integer"},
                        "multi_tenant": {"type": "boolean"},
                        "max_daily_budget_usd": {"type": "number"},
                        "max_session_budget_usd": {"type": ["number", "null"]},
                        "global_daily_remaining_usd": {"type": "number"},
                        "shared_session_spend_usd": {"type": "number"},
                        "shared_daily_spend_usd": {"type": "number"},
                        "token": {"$ref": "#/components/schemas/TokenBudgetSummary"},
                    },
                },
                "MetricsResponse": {
                    "type": "object",
                    "additionalProperties": True,
                },
                "ModelListResponse": {
                    "type": "object",
                    "properties": {
                        "object": {"type": "string", "example": "list"},
                        "data": {
                            "type": "array",
                            "items": {
                                "type": "object",
                                "properties": {
                                    "id": {"type": "string"},
                                    "object": {"type": "string", "example": "model"},
                                    "owned_by": {"type": "string"},
                                },
                            },
                        },
                    },
                },
                "ChatMessage": {
                    "type": "object",
                    "properties": {
                        "role": {"type": "string", "example": "user"},
                        "content": {"type": "string", "example": "Hello AI Sentinel!"},
                    },
                    "required": ["role", "content"],
                },
                "ChatCompletionRequest": {
                    "type": "object",
                    "properties": {
                        "model": {"type": "string", "example": default_model},
                        "messages": {
                            "type": "array",
                            "items": {"$ref": "#/components/schemas/ChatMessage"},
                        },
                        "stream": {"type": "boolean", "default": False},
                        "temperature": {"type": "number"},
                        "max_tokens": {"type": "integer"},
                    },
                    "required": ["messages"],
                },
                "ChatCompletionResponse": {
                    "type": "object",
                    "properties": {
                        "id": {"type": "string"},
                        "object": {"type": "string", "example": "chat.completion"},
                        "created": {"type": "integer"},
                        "model": {"type": "string"},
                        "choices": {"type": "array", "items": {"type": "object"}},
                        "usage": {"type": "object"},
                    },
                },
                "EmbeddingRequest": {
                    "type": "object",
                    "properties": {
                        "model": {"type": "string", "example": default_embedding_model},
                        "input": {
                            "oneOf": [
                                {"type": "string"},
                                {"type": "array", "items": {"type": "string"}},
                            ]
                        },
                        "dimensions": {"type": "integer", "minimum": 1},
                    },
                    "required": ["input"],
                },
                "EmbeddingResponse": {
                    "type": "object",
                    "properties": {
                        "object": {"type": "string", "example": "list"},
                        "model": {"type": "string"},
                        "data": {
                            "type": "array",
                            "items": {
                                "type": "object",
                                "properties": {
                                    "object": {"type": "string", "example": "embedding"},
                                    "index": {"type": "integer"},
                                    "embedding": {"type": "array", "items": {"type": "number"}},
                                },
                            },
                        },
                        "usage": {"type": "object"},
                    },
                },
                "AudioSpeechRequest": {
                    "type": "object",
                    "properties": {
                        "model": {"type": "string", "example": "gpt-4o-mini-tts"},
                        "input": {"type": "string", "example": "Hello AI Sentinel!"},
                        "voice": {"type": "string", "example": "ash", "default": "alloy"},
                        "instructions": {"type": "string"},
                        "response_format": {
                            "type": "string",
                            "enum": ["mp3", "opus", "aac", "flac", "wav", "pcm"],
                            "default": "mp3",
                        },
                        "speed": {"type": "number", "minimum": 0.25, "maximum": 4.0},
                    },
                    "required": ["input"],
                },
                "ErrorResponse": {
                    "type": "object",
                    "properties": {
                        "error": {
                            "type": "object",
                            "properties": {
                                "message": {"type": "string"},
                                "type": {"type": "string"},
                                "code": {"type": "string"},
                            },
                        }
                    },
                },
            },
        },
    }


_DOCS_HTML_TEMPLATE = """<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>AI Sentinel API Docs (v__VERSION__)</title>
<style>
  :root {
    --bg: #f8fafc;
    --surface: #ffffff;
    --surface-alt: #f1f5f9;
    --border: #e2e8f0;
    --ink: #0f172a;
    --muted: #475569;
    --get-bg: #e0f2fe;
    --get-ink: #0369a1;
    --post-bg: #d1fae5;
    --post-ink: #047857;
    --warn-bg: #fef3c7;
    --warn-ink: #92400e;
    --err-bg: #fee2e2;
    --err-ink: #991b1b;
    --radius: 10px;
    --mono: ui-monospace, SFMono-Regular, Menlo, Monaco, Consolas, monospace;
    --sans: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif;
  }
  * { box-sizing: border-box; }
  body {
    margin: 0;
    background: var(--bg);
    color: var(--ink);
    font-family: var(--sans);
    line-height: 1.5;
  }
  .wrap {
    max-width: 980px;
    margin: 0 auto;
    padding: 28px 20px 64px;
  }
  header {
    background: var(--surface);
    border: 1px solid var(--border);
    border-radius: var(--radius);
    padding: 20px 24px;
    margin-bottom: 24px;
  }
  .title-row {
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    justify-content: space-between;
    gap: 12px;
  }
  h1 { margin: 0; font-size: 1.45rem; letter-spacing: -0.02em; }
  .subtitle { margin: 8px 0 0; color: var(--muted); font-size: 0.94rem; }
  .links { display: flex; gap: 10px; flex-wrap: wrap; }
  .chip-link {
    display: inline-block;
    padding: 5px 11px;
    border-radius: 999px;
    border: 1px solid var(--border);
    background: var(--surface-alt);
    color: var(--ink);
    text-decoration: none;
    font-size: 0.82rem;
    font-family: var(--mono);
  }
  .chip-link:hover { border-color: #94a3b8; }
  .meta-bar {
    display: flex;
    flex-wrap: wrap;
    gap: 10px;
    margin-top: 14px;
    padding-top: 14px;
    border-top: 1px solid var(--border);
    font-size: 0.84rem;
    color: var(--muted);
  }
  .meta-item code {
    background: var(--surface-alt);
    color: var(--ink);
    padding: 2px 6px;
    border-radius: 5px;
    font-family: var(--mono);
    font-size: 0.82rem;
  }
  .group { margin-bottom: 24px; }
  .group-head {
    display: flex;
    align-items: baseline;
    gap: 10px;
    margin: 0 0 10px;
  }
  .group-head h2 { margin: 0; font-size: 1.05rem; }
  .group-head span { color: var(--muted); font-size: 0.86rem; }
  details.endpoint {
    background: var(--surface);
    border: 1px solid var(--border);
    border-radius: var(--radius);
    margin-bottom: 10px;
    overflow: hidden;
  }
  details.endpoint[open] { border-color: #cbd5e1; }
  summary {
    list-style: none;
    cursor: pointer;
    padding: 12px 16px;
    display: flex;
    align-items: center;
    gap: 12px;
    flex-wrap: wrap;
  }
  summary::-webkit-details-marker { display: none; }
  .method {
    font-family: var(--mono);
    font-weight: 700;
    font-size: 0.76rem;
    padding: 3px 8px;
    border-radius: 6px;
    min-width: 52px;
    text-align: center;
  }
  .method.GET { background: var(--get-bg); color: var(--get-ink); }
  .method.POST { background: var(--post-bg); color: var(--post-ink); }
  .path { font-family: var(--mono); font-weight: 600; font-size: 0.92rem; }
  .ep-summary { color: var(--muted); font-size: 0.88rem; margin-left: auto; }
  .ep-body {
    border-top: 1px solid var(--border);
    padding: 14px 16px 16px;
    background: #fcfdff;
  }
  .ep-desc { margin: 0 0 12px; font-size: 0.9rem; color: var(--muted); }
  .field-row {
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    gap: 10px;
    margin-bottom: 10px;
    font-size: 0.85rem;
  }
  .field-row input[type="text"] {
    font-family: var(--mono);
    font-size: 0.84rem;
    padding: 5px 8px;
    border: 1px solid var(--border);
    border-radius: 6px;
    min-width: 220px;
  }
  label.mock-toggle {
    display: inline-flex;
    align-items: center;
    gap: 6px;
    background: var(--warn-bg);
    color: var(--warn-ink);
    padding: 4px 10px;
    border-radius: 6px;
    font-size: 0.82rem;
    font-weight: 600;
  }
  textarea.payload {
    width: 100%;
    min-height: 112px;
    font-family: var(--mono);
    font-size: 0.82rem;
    padding: 10px;
    border: 1px solid var(--border);
    border-radius: 8px;
    background: var(--surface);
    color: var(--ink);
    margin-bottom: 10px;
    resize: vertical;
  }
  .actions {
    display: flex;
    align-items: center;
    gap: 10px;
    flex-wrap: wrap;
    margin-bottom: 10px;
  }
  button.run-btn {
    background: #0f172a;
    color: #ffffff;
    border: none;
    border-radius: 7px;
    padding: 7px 14px;
    font-size: 0.84rem;
    font-weight: 600;
    cursor: pointer;
  }
  button.run-btn:hover { background: #1e293b; }
  pre.code {
    margin: 8px 0 0;
    padding: 10px 12px;
    border-radius: 8px;
    background: var(--surface-alt);
    border: 1px solid var(--border);
    font-family: var(--mono);
    font-size: 0.78rem;
    overflow-x: auto;
    white-space: pre-wrap;
    word-break: break-word;
  }
  .status-pill {
    display: inline-block;
    font-family: var(--mono);
    font-size: 0.78rem;
    font-weight: 700;
    padding: 2px 8px;
    border-radius: 6px;
  }
  .status-ok { background: var(--post-bg); color: var(--post-ink); }
  .status-err { background: var(--err-bg); color: var(--err-ink); }
  .resp-codes {
    margin-top: 10px;
    font-size: 0.8rem;
    color: var(--muted);
  }
</style>
</head>
<body>
<div class="wrap">
  <header>
    <div class="title-row">
      <h1 id="api-title">AI Sentinel Proxy API</h1>
      <div class="links">
        <a class="chip-link" href="/openapi.json">GET /openapi.json</a>
        <a class="chip-link" href="/">GET /</a>
        <a class="chip-link" href="/health">GET /health</a>
        <a class="chip-link" href="/budget">GET /budget</a>
      </div>
    </div>
    <p id="api-desc" class="subtitle">Loading OpenAPI 3.1.0 specification...</p>
    <div id="meta-bar" class="meta-bar"></div>
    <div class="meta-bar" style="align-items:center;">
      <label for="sentinel-token-input"><strong>Client Token:</strong></label>
      <select id="sentinel-auth-mode" style="padding:4px 8px;border:1px solid var(--border);border-radius:6px;font-family:var(--mono);font-size:0.82rem;">
        <option value="bearer">Authorization: Bearer</option>
        <option value="api-key">api-key (Azure)</option>
      </select>
      <input id="sentinel-token-input" type="password" placeholder="Optional sk-snt-... token (for --multi-tenant)" style="flex:1;min-width:220px;padding:5px 9px;border:1px solid var(--border);border-radius:6px;font-family:var(--mono);font-size:0.82rem;">
    </div>
  </header>
  <main id="routes-root"></main>
</div>
<script>
(async function () {
  const root = document.getElementById("routes-root");
  const metaBar = document.getElementById("meta-bar");
  const tokenInput = document.getElementById("sentinel-token-input");
  const authMode = document.getElementById("sentinel-auth-mode");
  const curlRefreshers = [];

  function triggerCurlRefresh() {
    curlRefreshers.forEach((fn) => fn());
  }
  tokenInput.addEventListener("input", triggerCurlRefresh);
  authMode.addEventListener("change", triggerCurlRefresh);

  function el(tag, className, text) {
    const node = document.createElement(tag);
    if (className) node.className = className;
    if (text !== undefined && text !== null) node.textContent = String(text);
    return node;
  }

  let spec;
  try {
    const res = await fetch("/openapi.json");
    if (!res.ok) throw new Error("HTTP " + res.status);
    spec = await res.json();
  } catch (err) {
    root.appendChild(el("pre", "code", "Failed to load /openapi.json: " + err.message));
    return;
  }

  document.getElementById("api-title").textContent =
    (spec.info && spec.info.title ? spec.info.title : "AI Sentinel API") +
    " v" + (spec.info && spec.info.version ? spec.info.version : "__VERSION__");
  document.getElementById("api-desc").textContent =
    (spec.info && spec.info.description) || "";

  const rt = spec["x-sentinel-runtime"] || {};
  [
    ["OpenAPI", spec.openapi || "3.1.0"],
    ["Provider", rt.provider || "unknown"],
    ["Default chat", rt.default_model || "n/a"],
    ["Default embedding", rt.default_embedding_model || "n/a"],
    ["Multi-tenant", rt.multi_tenant ? "enabled" : "disabled"],
  ].forEach(([label, val]) => {
    const item = el("span", "meta-item");
    item.appendChild(document.createTextNode(label + ": "));
    item.appendChild(el("code", "", val));
    metaBar.appendChild(item);
  });

  const tagMeta = new Map();
  (spec.tags || []).forEach((t) => tagMeta.set(t.name, t.description || ""));

  const grouped = new Map();
  Object.entries(spec.paths || {}).forEach(([path, ops]) => {
    Object.entries(ops).forEach(([method, op]) => {
      const tag = (op.tags && op.tags[0]) || "General";
      if (!grouped.has(tag)) grouped.set(tag, []);
      grouped.get(tag).push({ method: method.toUpperCase(), path, op });
    });
  });

  grouped.forEach((items, tag) => {
    const section = el("section", "group");
    const head = el("div", "group-head");
    head.appendChild(el("h2", "", tag));
    if (tagMeta.has(tag)) head.appendChild(el("span", "", tagMeta.get(tag)));
    section.appendChild(head);

    items.forEach(({ method, path, op }) => {
      const card = el("details", "endpoint");
      const summary = el("summary");
      summary.appendChild(el("span", "method " + method, method));
      summary.appendChild(el("span", "path", path));
      summary.appendChild(el("span", "ep-summary", op.summary || ""));
      card.appendChild(summary);

      const body = el("div", "ep-body");
      body.appendChild(el("p", "ep-desc", op.description || ""));

      const paramInputs = new Map();
      (op.parameters || []).forEach((p) => {
        if (p.in === "path") {
          const row = el("div", "field-row");
          row.appendChild(el("strong", "", "{" + p.name + "}:"));
          const inp = el("input");
          inp.type = "text";
          inp.value = (p.schema && p.schema.example) || "default";
          row.appendChild(inp);
          if (p.description) row.appendChild(el("span", "", p.description));
          body.appendChild(row);
          paramInputs.set(p.name, inp);
        }
      });

      const hasMock = (op.parameters || []).some(
        (p) => p.$ref === "#/components/parameters/XMockMode" || p.name === "X-Mock-Mode"
      );
      let mockBox = null;
      if (hasMock) {
        const row = el("div", "field-row");
        const lbl = el("label", "mock-toggle");
        mockBox = el("input");
        mockBox.type = "checkbox";
        mockBox.checked = true;
        lbl.appendChild(mockBox);
        lbl.appendChild(document.createTextNode("X-Mock-Mode: true (zero-cost test mode)"));
        row.appendChild(lbl);
        body.appendChild(row);
      }

      let payloadArea = null;
      if (op.requestBody && op.requestBody.content && op.requestBody.content["application/json"]) {
        const example = op.requestBody.content["application/json"].example || {};
        payloadArea = el("textarea", "payload");
        payloadArea.value = JSON.stringify(example, null, 2);
        body.appendChild(payloadArea);
      }

      function resolvePath() {
        let resolved = path;
        paramInputs.forEach((inp, name) => {
          resolved = resolved.replace("{" + name + "}", encodeURIComponent(inp.value.trim() || "default"));
        });
        return resolved;
      }

      const curlPre = el("pre", "code");
      const supportsAuth = method === "POST" || path === "/budget";
      function applyAuthHeader(headersObj) {
        const tok = (tokenInput.value || "").trim();
        if (!supportsAuth || !tok) return;
        if (authMode.value === "api-key") {
          headersObj["api-key"] = tok;
        } else {
          headersObj["Authorization"] = "Bearer " + tok;
        }
      }
      function refreshCurl() {
        const target = window.location.origin + resolvePath();
        const parts = ["curl -sS"];
        if (method !== "GET") parts.push("-X " + method);
        if (supportsAuth && ((tokenInput.value || "").trim() || (rt.multi_tenant && method === "POST"))) {
          if (authMode.value === "api-key") {
            parts.push('-H "api-key: $SENTINEL_TOKEN"');
          } else {
            parts.push('-H "Authorization: Bearer $SENTINEL_TOKEN"');
          }
        }
        if (payloadArea) parts.push('-H "Content-Type: application/json"');
        if (mockBox && mockBox.checked) parts.push('-H "X-Mock-Mode: true"');
        if (payloadArea) parts.push("-d '" + payloadArea.value.replace(/\\s+/g, " ").trim() + "'");
        parts.push('"' + target + '"');
        curlPre.textContent = parts.join(" ");
      }
      refreshCurl();
      curlRefreshers.push(refreshCurl);
      paramInputs.forEach((inp) => inp.addEventListener("input", refreshCurl));
      if (mockBox) mockBox.addEventListener("change", refreshCurl);
      if (payloadArea) payloadArea.addEventListener("input", refreshCurl);

      const actions = el("div", "actions");
      const btn = el("button", "run-btn", "Try " + method);
      const statusSlot = el("span");
      actions.appendChild(btn);
      actions.appendChild(statusSlot);
      body.appendChild(actions);
      body.appendChild(curlPre);

      const output = el("pre", "code");
      output.hidden = true;
      body.appendChild(output);

      btn.addEventListener("click", async () => {
        const target = resolvePath();
        const headers = {};
        const opts = { method, headers };
        applyAuthHeader(headers);
        if (payloadArea) {
          headers["Content-Type"] = "application/json";
          opts.body = payloadArea.value;
        }
        if (mockBox && mockBox.checked) {
          headers["X-Mock-Mode"] = "true";
        }
        statusSlot.textContent = "Running...";
        const t0 = performance.now();
        try {
          const resp = await fetch(target, opts);
          const ms = Math.round(performance.now() - t0);
          const text = await resp.text();
          let display = text;
          if ((resp.headers.get("Content-Type") || "").includes("application/json")) {
            try { display = JSON.stringify(JSON.parse(text), null, 2); } catch (_) {}
          } else if (text.length > 1600) {
            display = text.slice(0, 1600) + "\\n... [truncated]";
          }
          statusSlot.textContent = "";
          statusSlot.appendChild(
            el("span", "status-pill " + (resp.ok ? "status-ok" : "status-err"), "HTTP " + resp.status + " (" + ms + " ms)")
          );
          output.hidden = false;
          output.textContent = display;
        } catch (err) {
          statusSlot.textContent = "";
          statusSlot.appendChild(el("span", "status-pill status-err", "Request error"));
          output.hidden = false;
          output.textContent = String(err);
        }
      });

      const codes = Object.entries(op.responses || {})
        .map(([code, info]) => code + ": " + (info.description || ""))
        .join(" | ");
      if (codes) body.appendChild(el("div", "resp-codes", "Responses: " + codes));

      card.appendChild(body);
      section.appendChild(card);
    });

    root.appendChild(section);
  });
})();
</script>
</body>
</html>
"""


def render_docs_html(version: str) -> str:
    """Renders a self-contained, zero-CDN offline HTML documentation UI."""
    return _DOCS_HTML_TEMPLATE.replace("__VERSION__", version)
