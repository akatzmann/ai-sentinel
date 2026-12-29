import hashlib
import json
import math
import struct
import time
import uuid
import re
import urllib.request
import urllib.error
from http.server import ThreadingHTTPServer, BaseHTTPRequestHandler
from typing import Optional, Dict, Any, List, Tuple
from ai_sentinel import __version__
from ai_sentinel.crypto import UpstreamConfig, UpstreamRouter
from ai_sentinel.openapi import build_openapi_spec, build_root_index, render_docs_html

DEFAULT_EMBEDDING_DIMS: Dict[str, int] = {
    "text-embedding-3-large": 3072,
    "text-embedding-3-small": 1536,
    "text-embedding-ada-002": 1536,
}

AUDIO_FORMAT_CONTENT_TYPES: Dict[str, str] = {
    "mp3": "audio/mpeg",
    "opus": "audio/opus",
    "aac": "audio/aac",
    "flac": "audio/flac",
    "wav": "audio/wav",
    "pcm": "audio/pcm",
}

# Valid minimal silent MPEG-1 Layer 3 audio (~210ms) for zero-cost mock TTS responses.
_MOCK_SILENT_MP3 = (b"\xff\xfb\x90\x64" + (b"\x00" * 413)) * 8


def build_upstream_target(
    config: UpstreamConfig,
    model: str,
    endpoint_kind: str = "chat/completions",
) -> Tuple[str, Dict[str, str]]:
    """Builds the provider-specific upstream URL and auth headers."""
    headers = {"Content-Type": "application/json"}
    if config.provider == "azure":
        url = (
            f"{config.endpoint.rstrip('/')}/openai/deployments/{model}/{endpoint_kind}"
            f"?api-version={config.api_version}"
        )
        headers["api-key"] = config.api_key
    elif config.provider == "huggingface":
        url = f"https://router.huggingface.co/v1/{endpoint_kind}"
        headers["Authorization"] = f"Bearer {config.api_key}"
    else:  # Standard OpenAI
        url = f"{config.endpoint.rstrip('/')}/v1/{endpoint_kind}"
        headers["Authorization"] = f"Bearer {config.api_key}"
    return url, headers


def _deterministic_mock_embedding(text: str, dimensions: int) -> List[float]:
    """Generates a deterministic SHA-256-seeded unit-normalized float vector."""
    seed = hashlib.sha256(text.encode("utf-8")).digest()
    raw: List[float] = []
    counter = 0
    while len(raw) < dimensions:
        block = hashlib.sha256(seed + struct.pack(">I", counter)).digest()
        counter += 1
        for offset in range(0, len(block), 4):
            if len(raw) >= dimensions:
                break
            val_u32 = struct.unpack(">I", block[offset:offset + 4])[0]
            raw.append((val_u32 / 2147483647.5) - 1.0)
    norm = math.sqrt(sum(v * v for v in raw)) or 1.0
    return [round(v / norm, 7) for v in raw]

def extract_client_token(headers: Any) -> Optional[str]:
    """Extracts a client token from standard Authorization Bearer or Azure api-key headers."""
    auth_header = headers.get("Authorization")
    if isinstance(auth_header, str):
        stripped = auth_header.strip()
        if stripped.lower().startswith("bearer "):
            token = stripped[7:].strip()
            if token:
                return token
    api_key_header = headers.get("api-key")
    if isinstance(api_key_header, str):
        token = api_key_header.strip()
        if token:
            return token
    return None


class SentinelRequestHandler(BaseHTTPRequestHandler):
    """HTTP Request Handler providing proxying, budget checks, and mock replaying."""
    
    server: 'SentinelServer'

    def log_message(self, format: str, *args: Any) -> None:
        """Custom concise logging."""
        # Suppress noisy standard logs unless in debug mode
        pass

    def send_json_response(
        self,
        status_code: int,
        data: Dict[str, Any],
        extra_headers: Optional[Dict[str, str]] = None,
    ) -> None:
        """Helper to send a JSON response with proper headers."""
        payload = json.dumps(data).encode('utf-8')
        self.send_response(status_code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(payload)))
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "Content-Type, Authorization, api-key, X-Mock-Mode")
        if extra_headers:
            for k, v in extra_headers.items():
                self.send_header(k, v)
        self.end_headers()
        self.wfile.write(payload)

    def send_binary_response(
        self,
        status_code: int,
        payload: bytes,
        content_type: str = "audio/mpeg",
        extra_headers: Optional[Dict[str, str]] = None,
    ) -> None:
        """Helper to send a binary response (e.g., audio/mpeg) with CORS headers."""
        self.send_response(status_code)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(payload)))
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "Content-Type, Authorization, api-key, X-Mock-Mode")
        if extra_headers:
            for k, v in extra_headers.items():
                self.send_header(k, v)
        self.end_headers()
        self.wfile.write(payload)

    def send_html_response(self, status_code: int, html: str) -> None:
        """Helper to send an HTML response with security headers."""
        payload = html.encode("utf-8")
        self.send_response(status_code)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(payload)))
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Access-Control-Allow-Origin", "*")
        self.end_headers()
        self.wfile.write(payload)

    def send_binary_response(
        self,
        status_code: int,
        payload: bytes,
        content_type: str = "audio/mpeg",
        extra_headers: Optional[Dict[str, str]] = None,
    ) -> None:
        """Helper to send a binary response (e.g., audio/mpeg) with CORS headers."""
        self.send_response(status_code)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(payload)))
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "Content-Type, Authorization, api-key, X-Mock-Mode")
        if extra_headers:
            for k, v in extra_headers.items():
                self.send_header(k, v)
        self.end_headers()
        self.wfile.write(payload)

    def do_OPTIONS(self) -> None:
        """Handle CORS pre-flight requests."""
        self.send_response(204)
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "Content-Type, Authorization, api-key, X-Mock-Mode")
        self.end_headers()

    def do_GET(self) -> None:
        """Route GET requests for discovery, docs, health, budget, metrics, and models."""
        path = self.path.split("?")[0]
        cfg = self.server.upstream_config

        if path == "/":
            self.send_json_response(
                200,
                build_root_index(
                    version=__version__,
                    provider=cfg.provider,
                    default_model=cfg.default_model,
                    default_embedding_model=cfg.default_embedding_model,
                    multi_tenant=self.server.multi_tenant,
                ),
            )
            return

        if path == "/openapi.json":
            self.send_json_response(
                200,
                build_openapi_spec(
                    version=__version__,
                    provider=cfg.provider,
                    default_model=cfg.default_model,
                    default_embedding_model=cfg.default_embedding_model,
                    multi_tenant=self.server.multi_tenant,
                ),
            )
            return

        if path in ("/docs", "/docs/"):
            self.send_html_response(200, render_docs_html(__version__))
            return
        
        if path == "/health":
            self.send_json_response(200, {
                "status": "healthy",
                "provider": self.server.upstream_config.provider,
                "default_model": self.server.upstream_config.default_model,
                "default_embedding_model": self.server.upstream_config.default_embedding_model,
                "multi_tenant": self.server.multi_tenant,
                "default_mock": self.server.default_mock,
                "has_key": self.server.upstream_router.has_any_live_key(),
                "route_count": len(self.server.upstream_router.rules),
                "routes": self.server.upstream_router.route_patterns(),
                "timestamp": int(time.time())
            })
            return

        if path == "/budget":
            token_record = None
            if self.server.multi_tenant:
                raw_token = extract_client_token(self.headers)
                if raw_token is not None:
                    token_record = self.server.authenticate_client_token(raw_token)
                    if token_record is None:
                        self.send_json_response(
                            401,
                            {
                                "error": {
                                    "message": "Invalid or revoked client token.",
                                    "type": "authentication_error",
                                    "code": "invalid_api_key",
                                }
                            },
                            extra_headers={"WWW-Authenticate": "Bearer"},
                        )
                        return
            budget_data = self.server.get_budget_status(token_record=token_record)
            self.send_json_response(200, budget_data)
            return

        if path == "/metrics":
            metrics_data = self.server.get_metrics_status()
            self.send_json_response(200, metrics_data)
            return

        if path == "/v1/models":
            seen: set[str] = set()
            model_entries: List[Dict[str, str]] = []
            routed_exact = [
                (pat, "sentinel-route")
                for pat in self.server.upstream_router.route_patterns()
                if pat and "*" not in pat and "?" not in pat
            ]
            for mid, owner in [
                (self.server.upstream_config.default_model, "sentinel"),
                (self.server.upstream_config.default_embedding_model, "sentinel"),
                *routed_exact,
                ("gpt-4o-mini", "system"),
                ("gpt-4o", "system"),
                ("text-embedding-3-large", "system"),
                ("text-embedding-3-small", "system"),
                ("gpt-4o-mini-tts", "system"),
                ("tts-hd", "system"),
                ("tts", "system"),
            ]:
                if mid and mid not in seen:
                    seen.add(mid)
                    model_entries.append({"id": mid, "object": "model", "owned_by": owner})
            self.send_json_response(200, {
                "object": "list",
                "data": model_entries,
            })
            return

        self.send_json_response(404, {"error": {"message": f"Endpoint {path} not found"}})

    def do_POST(self) -> None:
        """Route POST requests for chat completions and embeddings."""
        path = self.path.split("?")[0]
        
        # Match OpenAI, HuggingFace, or Azure format
        azure_chat_match = re.match(r"^/openai/deployments/([^/]+)/chat/completions$", path)
        azure_embed_match = re.match(r"^/openai/deployments/([^/]+)/embeddings$", path)
        azure_audio_match = re.match(r"^/openai/deployments/([^/]+)/audio/speech$", path)
        is_chat = (
            path == "/v1/chat/completions"
            or path == "/hf/v1/chat/completions"
            or bool(azure_chat_match)
        )
        is_embeddings = (
            path == "/v1/embeddings"
            or path == "/hf/v1/embeddings"
            or bool(azure_embed_match)
        )
        is_audio_speech = (
            path == "/v1/audio/speech"
            or bool(azure_audio_match)
        )

        if not is_chat and not is_embeddings and not is_audio_speech:
            self.send_json_response(404, {"error": {"message": f"Endpoint {path} not found"}})
            return

        # Authenticate client token before budget checks or per-request mock handling
        token_record: Optional[Dict[str, Any]] = None
        if self.server.multi_tenant:
            raw_token = extract_client_token(self.headers)
            if raw_token:
                token_record = self.server.authenticate_client_token(raw_token)
            if not self.server.allow_unauth_mock and token_record is None:
                self.send_json_response(
                    401,
                    {
                        "error": {
                            "message": "Missing, invalid, or revoked client token.",
                            "type": "authentication_error",
                            "code": "invalid_api_key",
                        }
                    },
                    extra_headers={"WWW-Authenticate": "Bearer"},
                )
                return

        # Read request body
        content_length = int(self.headers.get("Content-Length", 0))
        raw_body = self.rfile.read(content_length)
        
        try:
            body = json.loads(raw_body.decode('utf-8')) if raw_body else {}
        except Exception as e:
            self.send_json_response(400, {"error": {"message": f"Invalid JSON payload: {e}"}})
            return

        # Check for mock mode
        mock_header = self.headers.get("X-Mock-Mode", "").lower() == "true"
        is_mock = mock_header or self.server.default_mock

        if is_embeddings:
            if azure_embed_match and "model" not in body:
                body["model"] = azure_embed_match.group(1)
            model = body.get("model") or self.server.upstream_config.default_embedding_model
            body["model"] = model
            self._handle_embeddings_request(body, model, is_mock, token_record=token_record)
            return

        if is_audio_speech:
            if azure_audio_match and "model" not in body:
                body["model"] = azure_audio_match.group(1)
            model = body.get("model") or "gpt-4o-mini-tts"
            body["model"] = model
            self._handle_audio_speech_request(body, model, is_mock, token_record=token_record)
            return

        # Extract model from path if Azure deployment
        if azure_chat_match and "model" not in body:
            body["model"] = azure_chat_match.group(1)

        model = body.get("model", self.server.upstream_config.default_model)
        is_stream = bool(body.get("stream", False))

        # Check budget limit before execution
        allowed, reason = self.server.check_budget_allowance(model, token_record=token_record)
        if not allowed:
            self.send_json_response(429, {
                "error": {
                    "message": f"Rate limit or budget ceiling exceeded: {reason}",
                    "type": "budget_exceeded_error",
                    "code": "budget_limit"
                }
            })
            return

        route_cfg, _ = self.server.resolve_upstream(model)
        if is_mock or not route_cfg.api_key:
            self.handle_mock_completion(body, is_stream, token_record=token_record)
            return

        self.handle_upstream_proxy(body, is_stream, token_record=token_record)

    def _normalize_embedding_inputs(self, raw_input: Any) -> Optional[List[str]]:
        if isinstance(raw_input, str):
            return [raw_input]
        if isinstance(raw_input, list) and len(raw_input) > 0:
            if all(isinstance(item, str) for item in raw_input):
                return raw_input
            if all(isinstance(item, list) for item in raw_input):
                return [json.dumps(item) for item in raw_input]
        return None

    def _handle_embeddings_request(
        self,
        body: Dict[str, Any],
        model: str,
        is_mock: bool,
        token_record: Optional[Dict[str, Any]] = None,
    ) -> None:
        inputs = self._normalize_embedding_inputs(body.get("input"))
        if inputs is None:
            self.send_json_response(400, {
                "error": {"message": "Field 'input' must be a string or a non-empty list of strings."}
            })
            return

        allowed, reason = self.server.check_budget_allowance(model, token_record=token_record)
        if not allowed:
            self.send_json_response(429, {
                "error": {
                    "message": f"Rate limit or budget ceiling exceeded: {reason}",
                    "type": "budget_exceeded_error",
                    "code": "budget_limit"
                }
            })
            return

        route_cfg, _ = self.server.resolve_upstream(model)
        if is_mock or not route_cfg.api_key:
            self.handle_mock_embeddings(body, model, inputs, token_record=token_record)
            return

        self.handle_upstream_embeddings(body, model, token_record=token_record)

    def _handle_audio_speech_request(
        self,
        body: Dict[str, Any],
        model: str,
        is_mock: bool,
        token_record: Optional[Dict[str, Any]] = None,
    ) -> None:
        raw_input = body.get("input")
        if not isinstance(raw_input, str) or not raw_input.strip():
            self.send_json_response(400, {
                "error": {"message": "Field 'input' must be a non-empty string."}
            })
            return

        allowed, reason = self.server.check_budget_allowance(model, token_record=token_record)
        if not allowed:
            self.send_json_response(429, {
                "error": {
                    "message": f"Rate limit or budget ceiling exceeded: {reason}",
                    "type": "budget_exceeded_error",
                    "code": "budget_limit",
                }
            })
            return

        route_cfg, deployment_model = self.server.resolve_upstream(model)
        if is_mock or not route_cfg.api_key:
            self.handle_mock_audio_speech(body, model, raw_input, token_record=token_record)
            return

        self.handle_upstream_audio_speech(
            body, model, raw_input, route_cfg, deployment_model, token_record=token_record
        )

    def _record_audio_speech_usage(
        self,
        model: str,
        input_text: str,
        instructions: str,
        audio_bytes_len: int,
        *,
        is_mock: bool,
        token_record: Optional[Dict[str, Any]] = None,
    ) -> None:
        norm = model.strip().lower()
        if norm.startswith("tts"):
            # Character-priced legacy TTS models ($15/$30 per 1M input characters)
            prompt_units = max(1, len(input_text))
            completion_units = 0
        else:
            # Token-priced gpt-4o-mini-tts ($0.60/1M text input tokens + $12/1M audio output tokens)
            prompt_units = max(1, (len(input_text) + len(instructions)) // 4)
            completion_units = max(25, int((audio_bytes_len / 16000.0) * 25.0))
        self.server.record_transaction(
            model=model,
            prompt_tokens=prompt_units,
            completion_tokens=completion_units,
            is_mock=is_mock,
            token_record=token_record,
        )

    def handle_mock_audio_speech(
        self,
        body: Dict[str, Any],
        model: str,
        input_text: str,
        token_record: Optional[Dict[str, Any]] = None,
    ) -> None:
        """Returns valid silent MP3 audio at $0.00 spend for development and CI tests."""
        instructions = str(body.get("instructions") or "")
        self._record_audio_speech_usage(
            model,
            input_text,
            instructions,
            len(_MOCK_SILENT_MP3),
            is_mock=True,
            token_record=token_record,
        )
        self.send_binary_response(200, _MOCK_SILENT_MP3, content_type="audio/mpeg")

    def handle_upstream_audio_speech(
        self,
        body: Dict[str, Any],
        model: str,
        input_text: str,
        route_cfg: UpstreamConfig,
        deployment_model: str,
        token_record: Optional[Dict[str, Any]] = None,
    ) -> None:
        """Forwards audio/speech request to the routed upstream and returns binary audio."""
        outbound = dict(body)
        outbound.setdefault("voice", "alloy")
        fmt = str(outbound.get("response_format") or "mp3").strip().lower()
        outbound["model"] = deployment_model

        url, headers = build_upstream_target(route_cfg, deployment_model, endpoint_kind="audio/speech")
        req = urllib.request.Request(
            url=url,
            data=json.dumps(outbound).encode("utf-8"),
            headers=headers,
            method="POST",
        )
        try:
            with urllib.request.urlopen(req, timeout=60) as resp:
                status = resp.status
                audio_bytes = resp.read()
                resp_ct = resp.headers.get("Content-Type") or AUDIO_FORMAT_CONTENT_TYPES.get(fmt, "audio/mpeg")
                instructions = str(body.get("instructions") or "")
                self._record_audio_speech_usage(
                    model,
                    input_text,
                    instructions,
                    len(audio_bytes),
                    is_mock=False,
                    token_record=token_record,
                )
                self.send_binary_response(status, audio_bytes, content_type=resp_ct)
        except urllib.error.HTTPError as e:
            err_body = e.read().decode("utf-8", errors="replace")
            try:
                err_data = json.loads(err_body)
            except Exception:
                err_data = {"error": {"message": err_body, "status": e.code}}
            self.send_json_response(e.code, err_data)
        except Exception as e:
            self.send_json_response(502, {"error": {"message": f"Upstream audio speech dispatch failure: {e}"}})

    def handle_mock_embeddings(
        self,
        body: Dict[str, Any],
        model: str,
        inputs: List[str],
        token_record: Optional[Dict[str, Any]] = None,
    ) -> None:
        """Generates deterministic unit-normalized mock embeddings at $0.00 cost."""
        default_dim = DEFAULT_EMBEDDING_DIMS.get(model, 1536)
        dims = body.get("dimensions", default_dim)
        if not isinstance(dims, int) or dims <= 0:
            self.send_json_response(400, {"error": {"message": "'dimensions' must be a positive integer."}})
            return

        prompt_tokens = sum(max(1, len(text.split())) for text in inputs)
        self.server.record_transaction(
            model=model,
            prompt_tokens=prompt_tokens,
            completion_tokens=0,
            is_mock=True,
            token_record=token_record,
        )

        data_items = [
            {
                "object": "embedding",
                "index": idx,
                "embedding": _deterministic_mock_embedding(f"{model}:{text}", dims),
            }
            for idx, text in enumerate(inputs)
        ]
        self.send_json_response(200, {
            "object": "list",
            "data": data_items,
            "model": model,
            "usage": {
                "prompt_tokens": prompt_tokens,
                "total_tokens": prompt_tokens,
            },
        })

    def handle_upstream_embeddings(
        self,
        body: Dict[str, Any],
        model: str,
        token_record: Optional[Dict[str, Any]] = None,
    ) -> None:
        """Dispatches an embeddings request upstream and records token usage."""
        route_cfg, deployment_model = self.server.resolve_upstream(model)
        outbound = dict(body)
        outbound["model"] = deployment_model
        url, headers = build_upstream_target(route_cfg, deployment_model, endpoint_kind="embeddings")
        req = urllib.request.Request(
            url=url,
            data=json.dumps(outbound).encode("utf-8"),
            headers=headers,
            method="POST",
        )
        try:
            with urllib.request.urlopen(req, timeout=30) as resp:
                status = resp.status
                data = json.loads(resp.read().decode("utf-8"))
                usage = data.get("usage", {})
                prompt_tokens = int(usage.get("prompt_tokens", usage.get("total_tokens", 0)) or 0)
                self.server.record_transaction(
                    model=model,
                    prompt_tokens=prompt_tokens,
                    completion_tokens=0,
                    is_mock=False,
                    token_record=token_record,
                )
                self.send_json_response(status, data)
        except urllib.error.HTTPError as e:
            err_body = e.read().decode("utf-8", errors="replace")
            try:
                err_data = json.loads(err_body)
            except Exception:
                err_data = {"error": {"message": err_body, "status": e.code}}
            self.send_json_response(e.code, err_data)
        except Exception as e:
            self.send_json_response(502, {"error": {"message": f"Upstream embeddings proxy failure: {e}"}})

    def handle_mock_completion(
        self,
        body: Dict[str, Any],
        stream: bool,
        token_record: Optional[Dict[str, Any]] = None,
    ) -> None:
        """Generates a realistic deterministic mock completion without upstream calls."""
        req_id = f"chatcmpl-mock-{uuid.uuid4().hex[:8]}"
        created = int(time.time())
        model = body.get("model", self.server.upstream_config.default_model)
        messages = body.get("messages", [])
        last_msg = messages[-1].get("content", "") if messages else ""
        
        reply_text = f"[AI Sentinel Mock] Received: {last_msg[:50]}. Simulated completion."

        # Prompt & completion token estimates
        prompt_tokens = max(10, sum(len(m.get("content", "").split()) for m in messages))
        completion_tokens = max(15, len(reply_text.split()))

        # Record in ledger if available
        self.server.record_transaction(
            model=model,
            prompt_tokens=prompt_tokens,
            completion_tokens=completion_tokens,
            is_mock=True,
            token_record=token_record,
        )

        if not stream:
            response_data = {
                "id": req_id,
                "object": "chat.completion",
                "created": created,
                "model": model,
                "choices": [{
                    "index": 0,
                    "message": {"role": "assistant", "content": reply_text},
                    "finish_reason": "stop"
                }],
                "usage": {
                    "prompt_tokens": prompt_tokens,
                    "completion_tokens": completion_tokens,
                    "total_tokens": prompt_tokens + completion_tokens
                }
            }
            self.send_json_response(200, response_data)
        else:
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream")
            self.send_header("Cache-Control", "no-cache")
            self.send_header("Connection", "close")
            self.send_header("Access-Control-Allow-Origin", "*")
            self.end_headers()

            words = reply_text.split(" ")
            for i, word in enumerate(words):
                chunk = {
                    "id": req_id,
                    "object": "chat.completion.chunk",
                    "created": created,
                    "model": model,
                    "choices": [{
                        "index": 0,
                        "delta": {"content": word + (" " if i < len(words) - 1 else "")},
                        "finish_reason": None
                    }]
                }
                self.wfile.write(f"data: {json.dumps(chunk)}\n\n".encode('utf-8'))
                self.wfile.flush()
                time.sleep(0.01)

            done_chunk = {
                "id": req_id,
                "object": "chat.completion.chunk",
                "created": created,
                "model": model,
                "choices": [{
                    "index": 0,
                    "delta": {},
                    "finish_reason": "stop"
                }]
            }
            self.wfile.write(f"data: {json.dumps(done_chunk)}\n\n".encode('utf-8'))
            self.wfile.write(b"data: [DONE]\n\n")
            self.wfile.flush()

    def handle_upstream_proxy(
        self,
        body: Dict[str, Any],
        stream: bool,
        token_record: Optional[Dict[str, Any]] = None,
    ) -> None:
        """Dispatches request upstream to Azure OpenAI, OpenAI, or Hugging Face."""
        model = body.get("model", self.server.upstream_config.default_model)
        route_cfg, deployment_model = self.server.resolve_upstream(model)
        outbound = dict(body)
        outbound["model"] = deployment_model

        # Build Upstream URL and Headers
        url, headers = build_upstream_target(route_cfg, deployment_model, endpoint_kind="chat/completions")

        req = urllib.request.Request(
            url=url,
            data=json.dumps(outbound).encode('utf-8'),
            headers=headers,
            method="POST"
        )

        try:
            with urllib.request.urlopen(req, timeout=30) as resp:
                status = resp.status
                if not stream:
                    resp_bytes = resp.read()
                    data = json.loads(resp_bytes.decode('utf-8'))
                    usage = data.get("usage", {})
                    prompt_details = usage.get("prompt_tokens_details") or {}
                    cached_tokens = int(prompt_details.get("cached_tokens", 0) or 0)
                    self.server.record_transaction(
                        model=model,
                        prompt_tokens=usage.get("prompt_tokens", 0),
                        completion_tokens=usage.get("completion_tokens", 0),
                        is_mock=False,
                        cached_tokens=cached_tokens,
                        token_record=token_record,
                    )
                    self.send_json_response(status, data)
                else:
                    self.send_response(status)
                    self.send_header("Content-Type", "text/event-stream")
                    self.send_header("Cache-Control", "no-cache")
                    self.send_header("Connection", "keep-alive")
                    self.send_header("Access-Control-Allow-Origin", "*")
                    self.end_headers()

                    total_chars = 0
                    for line in resp:
                        self.wfile.write(line)
                        self.wfile.flush()
                        total_chars += len(line)

                    # Estimate completion tokens from streaming length
                    self.server.record_transaction(
                        model=model,
                        prompt_tokens=20,
                        completion_tokens=max(1, total_chars // 4),
                        is_mock=False,
                        token_record=token_record,
                    )

        except urllib.error.HTTPError as e:
            err_body = e.read().decode('utf-8', errors='replace')
            try:
                err_data = json.loads(err_body)
            except Exception:
                err_data = {"error": {"message": err_body, "status": e.code}}
            self.send_json_response(e.code, err_data)
        except Exception as e:
            self.send_json_response(502, {"error": {"message": f"Upstream proxy dispatch failure: {e}"}})


class SentinelServer(ThreadingHTTPServer):
    """Threading HTTP Server holding configuration, spend ledger, and limiter state."""
    allow_reuse_address = True
    
    def __init__(
        self,
        server_address: tuple,
        upstream_config: UpstreamConfig,
        ledger: Optional[Any] = None,
        default_mock: bool = False,
        multi_tenant: Optional[bool] = None,
        allow_unauth_mock: Optional[bool] = None,
        upstream_router: Optional[UpstreamRouter] = None,
    ):
        super().__init__(server_address, SentinelRequestHandler)
        self.upstream_config = upstream_config
        self.upstream_router = upstream_router or UpstreamRouter(default_config=upstream_config)
        self.ledger = ledger
        self.default_mock = default_mock
        self.allow_unauth_mock = bool(default_mock) if allow_unauth_mock is None else bool(allow_unauth_mock)
        if multi_tenant is None:
            self.multi_tenant = bool(getattr(ledger, "multi_tenant", False))
        else:
            self.multi_tenant = bool(multi_tenant)

    def resolve_upstream(self, model: str) -> Tuple[UpstreamConfig, str]:
        """Resolves the target upstream config and deployment name for a model."""
        return self.upstream_router.resolve(model)

    def authenticate_client_token(self, raw_token: Optional[str]) -> Optional[Dict[str, Any]]:
        """Validates a client token against the ledger."""
        if not self.ledger or not raw_token:
            return None
        return self.ledger.authenticate_token(raw_token)

    def check_budget_allowance(
        self,
        model: str,
        token_record: Optional[Dict[str, Any]] = None,
    ) -> tuple[bool, str]:
        """Queries the ledger to confirm budget ceiling is not exceeded."""
        if not self.ledger:
            return True, "No budget limit configured"
        return self.ledger.check_allowance(model, token_record=token_record)

    def record_transaction(
        self,
        model: str,
        prompt_tokens: int,
        completion_tokens: int,
        is_mock: bool,
        cached_tokens: int = 0,
        token_record: Optional[Dict[str, Any]] = None,
    ) -> None:
        """Records token usage and calculated spend in the ledger."""
        if self.ledger:
            self.ledger.record(
                model,
                prompt_tokens,
                completion_tokens,
                is_mock,
                cached_tokens=cached_tokens,
                token_record=token_record,
            )

    def get_budget_status(self, token_record: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        """Returns budget overview."""
        if not self.ledger:
            return {"budget_enabled": False}
        return self.ledger.get_budget_overview(token_record=token_record)

    def get_metrics_status(self) -> Dict[str, Any]:
        """Returns usage metrics."""
        if not self.ledger:
            return {"metrics_enabled": False}
        return self.ledger.get_metrics_overview()


def create_server(
    host: str = "0.0.0.0",
    port: int = 8088,
    upstream_config: Optional[UpstreamConfig] = None,
    ledger: Optional[Any] = None,
    default_mock: bool = False,
    multi_tenant: Optional[bool] = None,
    allow_unauth_mock: Optional[bool] = None,
    upstream_router: Optional[UpstreamRouter] = None,
) -> SentinelServer:
    """Factory creating and configuring the SentinelServer."""
    cfg = upstream_config or UpstreamConfig(api_key="", endpoint="", provider="azure")
    return SentinelServer(
        (host, port),
        cfg,
        ledger,
        default_mock,
        multi_tenant=multi_tenant,
        allow_unauth_mock=allow_unauth_mock,
        upstream_router=upstream_router,
    )
