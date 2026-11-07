import json
import time
import uuid
import re
import urllib.request
import urllib.error
from http.server import ThreadingHTTPServer, BaseHTTPRequestHandler
from typing import Optional, Dict, Any
from ai_sentinel.crypto import UpstreamConfig

class SentinelRequestHandler(BaseHTTPRequestHandler):
    """HTTP Request Handler providing proxying, budget checks, and mock replaying."""
    
    server: 'SentinelServer'

    def log_message(self, format: str, *args: Any) -> None:
        """Custom concise logging."""
        # Suppress noisy standard logs unless in debug mode
        pass

    def send_json_response(self, status_code: int, data: Dict[str, Any]) -> None:
        """Helper to send a JSON response with proper headers."""
        payload = json.dumps(data).encode('utf-8')
        self.send_response(status_code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(payload)))
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "Content-Type, Authorization, api-key, X-Mock-Mode")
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
        """Route GET requests for health, budget, and metrics."""
        path = self.path.split("?")[0]
        
        if path == "/health":
            self.send_json_response(200, {
                "status": "healthy",
                "provider": self.server.upstream_config.provider,
                "default_model": self.server.upstream_config.default_model,
                "has_key": bool(self.server.upstream_config.api_key),
                "timestamp": int(time.time())
            })
            return

        if path == "/budget":
            budget_data = self.server.get_budget_status()
            self.send_json_response(200, budget_data)
            return

        if path == "/metrics":
            metrics_data = self.server.get_metrics_status()
            self.send_json_response(200, metrics_data)
            return

        if path == "/v1/models":
            self.send_json_response(200, {
                "object": "list",
                "data": [
                    {"id": self.server.upstream_config.default_model, "object": "model", "owned_by": "sentinel"},
                    {"id": "gpt-4o-mini", "object": "model", "owned_by": "system"},
                    {"id": "gpt-4o", "object": "model", "owned_by": "system"}
                ]
            })
            return

        self.send_json_response(404, {"error": {"message": f"Endpoint {path} not found"}})

    def do_POST(self) -> None:
        """Route POST requests for chat completions."""
        path = self.path.split("?")[0]
        
        # Match OpenAI or Azure format
        is_chat = (
            path == "/v1/chat/completions"
            or path == "/hf/v1/chat/completions"
            or bool(re.match(r"^/openai/deployments/[^/]+/chat/completions$", path))
        )

        if not is_chat:
            self.send_json_response(404, {"error": {"message": f"Endpoint {path} not found"}})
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

        # Extract model from path if Azure deployment
        azure_match = re.match(r"^/openai/deployments/([^/]+)/chat/completions$", path)
        if azure_match and "model" not in body:
            body["model"] = azure_match.group(1)

        model = body.get("model", self.server.upstream_config.default_model)
        is_stream = bool(body.get("stream", False))

        # Check budget limit before execution
        allowed, reason = self.server.check_budget_allowance(model)
        if not allowed:
            self.send_json_response(429, {
                "error": {
                    "message": f"Rate limit or budget ceiling exceeded: {reason}",
                    "type": "budget_exceeded_error",
                    "code": "budget_limit"
                }
            })
            return

        if is_mock or not self.server.upstream_config.api_key:
            self.handle_mock_completion(body, is_stream)
            return

        self.handle_upstream_proxy(body, is_stream)

    def handle_mock_completion(self, body: Dict[str, Any], stream: bool) -> None:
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
            is_mock=True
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

    def handle_upstream_proxy(self, body: Dict[str, Any], stream: bool) -> None:
        """Dispatches request upstream to Azure OpenAI, OpenAI, or Hugging Face."""
        config = self.server.upstream_config
        model = body.get("model", config.default_model)

        # Build Upstream URL and Headers
        headers = {"Content-Type": "application/json"}
        
        if config.provider == "azure":
            url = (
                f"{config.endpoint.rstrip('/')}/openai/deployments/{model}/chat/completions"
                f"?api-version={config.api_version}"
            )
            headers["api-key"] = config.api_key
        elif config.provider == "huggingface":
            url = "https://router.huggingface.co/v1/chat/completions"
            headers["Authorization"] = f"Bearer {config.api_key}"
        else:  # Standard OpenAI
            url = f"{config.endpoint.rstrip('/')}/v1/chat/completions"
            headers["Authorization"] = f"Bearer {config.api_key}"

        req = urllib.request.Request(
            url=url,
            data=json.dumps(body).encode('utf-8'),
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
                    self.server.record_transaction(
                        model=model,
                        prompt_tokens=usage.get("prompt_tokens", 0),
                        completion_tokens=usage.get("completion_tokens", 0),
                        is_mock=False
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
                        is_mock=False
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
        default_mock: bool = False
    ):
        super().__init__(server_address, SentinelRequestHandler)
        self.upstream_config = upstream_config
        self.ledger = ledger
        self.default_mock = default_mock

    def check_budget_allowance(self, model: str) -> tuple[bool, str]:
        """Queries the ledger to confirm budget ceiling is not exceeded."""
        if not self.ledger:
            return True, "No budget limit configured"
        return self.ledger.check_allowance(model)

    def record_transaction(
        self,
        model: str,
        prompt_tokens: int,
        completion_tokens: int,
        is_mock: bool
    ) -> None:
        """Records token usage and calculated spend in the ledger."""
        if self.ledger:
            self.ledger.record(model, prompt_tokens, completion_tokens, is_mock)

    def get_budget_status(self) -> Dict[str, Any]:
        """Returns budget overview."""
        if not self.ledger:
            return {"budget_enabled": False}
        return self.ledger.get_budget_overview()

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
    default_mock: bool = False
) -> SentinelServer:
    """Factory creating and configuring the SentinelServer."""
    cfg = upstream_config or UpstreamConfig(api_key="", endpoint="", provider="azure")
    return SentinelServer((host, port), cfg, ledger, default_mock)
