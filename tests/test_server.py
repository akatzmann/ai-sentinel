import json
import math
import time
import threading
import urllib.request
import urllib.error
import unittest
from ai_sentinel.crypto import UpstreamConfig
from ai_sentinel.server import create_server, build_upstream_target, extract_client_token

class TestSentinelServer(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.port = 18088
        cls.host = "127.0.0.1"
        cls.upstream_config = UpstreamConfig(
            api_key="mock-key-for-test",
            endpoint="https://mock.openai.azure.com/",
            provider="azure",
            default_model="gpt-4o-mini"
        )
        cls.server = create_server(
            host=cls.host,
            port=cls.port,
            upstream_config=cls.upstream_config,
            default_mock=False
        )
        cls.server_thread = threading.Thread(target=cls.server.serve_forever, daemon=True)
        cls.server_thread.start()
        time.sleep(0.1)

    @classmethod
    def tearDownClass(cls):
        threading.Thread(target=cls.server.shutdown, daemon=True).start()
        cls.server.server_close()

    def test_health_check(self):
        url = f"http://{self.host}:{self.port}/health"
        req = urllib.request.Request(url)
        with urllib.request.urlopen(req) as resp:
            self.assertEqual(resp.status, 200)
            data = json.loads(resp.read().decode())
            self.assertEqual(data.get("status"), "healthy")

    def test_mock_chat_completion_non_streaming(self):
        url = f"http://{self.host}:{self.port}/v1/chat/completions"
        payload = {
            "model": "gpt-4o-mini",
            "messages": [{"role": "user", "content": "Hello Sentinel!"}],
            "stream": False
        }
        headers = {
            "Content-Type": "application/json",
            "X-Mock-Mode": "true"
        }
        req = urllib.request.Request(url, data=json.dumps(payload).encode(), headers=headers)
        with urllib.request.urlopen(req) as resp:
            self.assertEqual(resp.status, 200)
            data = json.loads(resp.read().decode())
            self.assertEqual(data.get("object"), "chat.completion")
            self.assertTrue(len(data.get("choices", [])) > 0)
            self.assertIn("mock", data["choices"][0]["message"]["content"].lower())
            self.assertIn("usage", data)

    def test_mock_chat_completion_streaming(self):
        url = f"http://{self.host}:{self.port}/v1/chat/completions"
        payload = {
            "model": "gpt-4o-mini",
            "messages": [{"role": "user", "content": "Hello Stream!"}],
            "stream": True
        }
        headers = {
            "Content-Type": "application/json",
            "X-Mock-Mode": "true"
        }
        req = urllib.request.Request(url, data=json.dumps(payload).encode(), headers=headers)
        with urllib.request.urlopen(req) as resp:
            self.assertEqual(resp.status, 200)
            self.assertEqual(resp.headers.get("Content-Type"), "text/event-stream")
            lines = []
            for _ in range(30):
                line = resp.readline().decode('utf-8')
                if not line:
                    break
                lines.append(line)
                if "[DONE]" in line:
                    break
            content = "".join(lines)
            self.assertIn("data: ", content)
            self.assertIn("[DONE]", content)

    def test_azure_deployment_path_rewrite(self):
        url = f"http://{self.host}:{self.port}/openai/deployments/gpt-4o-mini/chat/completions"
        payload = {
            "messages": [{"role": "user", "content": "Test Azure"}],
            "stream": False
        }
        headers = {
            "Content-Type": "application/json",
            "X-Mock-Mode": "true"
        }
        req = urllib.request.Request(url, data=json.dumps(payload).encode(), headers=headers)
        with urllib.request.urlopen(req) as resp:
            self.assertEqual(resp.status, 200)
            data = json.loads(resp.read().decode())
            self.assertEqual(data.get("object"), "chat.completion")

    def test_health_and_models_expose_embedding_models(self):
        with urllib.request.urlopen(f"http://{self.host}:{self.port}/health") as resp:
            health = json.loads(resp.read().decode())
            self.assertEqual(health.get("default_embedding_model"), "text-embedding-3-large")

        with urllib.request.urlopen(f"http://{self.host}:{self.port}/v1/models") as resp:
            models = json.loads(resp.read().decode())
            ids = {m["id"] for m in models.get("data", [])}
            self.assertIn("text-embedding-3-large", ids)
            self.assertIn("text-embedding-3-small", ids)

    def test_mock_embeddings_single_and_batch_invariants(self):
        url = f"http://{self.host}:{self.port}/v1/embeddings"
        headers = {"Content-Type": "application/json", "X-Mock-Mode": "true"}

        # Single string -> default 3072 dims for text-embedding-3-large
        payload1 = {"model": "text-embedding-3-large", "input": "semantic collapse"}
        req1 = urllib.request.Request(url, data=json.dumps(payload1).encode(), headers=headers)
        with urllib.request.urlopen(req1) as resp:
            self.assertEqual(resp.status, 200)
            data1 = json.loads(resp.read().decode())
        self.assertEqual(data1["object"], "list")
        self.assertEqual(data1["model"], "text-embedding-3-large")
        self.assertEqual(len(data1["data"]), 1)
        vec1 = data1["data"][0]["embedding"]
        self.assertEqual(len(vec1), 3072)
        norm1 = math.sqrt(sum(v * v for v in vec1))
        self.assertAlmostEqual(norm1, 1.0, places=5)

        # Batch with text-embedding-3-small (1536 dims)
        payload2 = {"model": "text-embedding-3-small", "input": ["semantic collapse", "scarcity"]}
        req2 = urllib.request.Request(url, data=json.dumps(payload2).encode(), headers=headers)
        with urllib.request.urlopen(req2) as resp:
            data2 = json.loads(resp.read().decode())
        self.assertEqual(len(data2["data"]), 2)
        self.assertEqual(len(data2["data"][0]["embedding"]), 1536)
        self.assertEqual(data2["data"][1]["index"], 1)
        self.assertNotEqual(data2["data"][0]["embedding"], data2["data"][1]["embedding"])

        # Custom dimensions + exact determinism
        payload3 = {"model": "text-embedding-3-large", "input": "semantic collapse", "dimensions": 128}
        req3a = urllib.request.Request(url, data=json.dumps(payload3).encode(), headers=headers)
        req3b = urllib.request.Request(url, data=json.dumps(payload3).encode(), headers=headers)
        with urllib.request.urlopen(req3a) as r3a, urllib.request.urlopen(req3b) as r3b:
            v3a = json.loads(r3a.read().decode())["data"][0]["embedding"]
            v3b = json.loads(r3b.read().decode())["data"][0]["embedding"]
        self.assertEqual(len(v3a), 128)
        self.assertEqual(v3a, v3b)
        self.assertAlmostEqual(math.sqrt(sum(v * v for v in v3a)), 1.0, places=5)

    def test_embeddings_azure_hf_routes_and_invalid_input(self):
        headers = {"Content-Type": "application/json", "X-Mock-Mode": "true"}

        # Azure deployment route extracts model from path
        azure_url = f"http://{self.host}:{self.port}/openai/deployments/text-embedding-3-small/embeddings"
        req = urllib.request.Request(azure_url, data=json.dumps({"input": "azure embed"}).encode(), headers=headers)
        with urllib.request.urlopen(req) as resp:
            data = json.loads(resp.read().decode())
            self.assertEqual(data["model"], "text-embedding-3-small")
            self.assertEqual(len(data["data"][0]["embedding"]), 1536)

        # HuggingFace route
        hf_url = f"http://{self.host}:{self.port}/hf/v1/embeddings"
        req_hf = urllib.request.Request(hf_url, data=json.dumps({"input": "hf embed"}).encode(), headers=headers)
        with urllib.request.urlopen(req_hf) as resp:
            self.assertEqual(resp.status, 200)

        # Missing input -> HTTP 400
        bad_req = urllib.request.Request(
            f"http://{self.host}:{self.port}/v1/embeddings",
            data=json.dumps({"model": "text-embedding-3-large"}).encode(),
            headers=headers,
        )
        with self.assertRaises(urllib.error.HTTPError) as ctx:
            urllib.request.urlopen(bad_req)
        self.assertEqual(ctx.exception.code, 400)

    def test_provider_upstream_url_routing_for_embeddings(self):
        azure_cfg = UpstreamConfig(api_key="k1", endpoint="https://myaz.openai.azure.com/", provider="azure", api_version="2024-12-01-preview")
        url, hdrs = build_upstream_target(azure_cfg, "text-embedding-3-large", endpoint_kind="embeddings")
        self.assertEqual(url, "https://myaz.openai.azure.com/openai/deployments/text-embedding-3-large/embeddings?api-version=2024-12-01-preview")
        self.assertEqual(hdrs["api-key"], "k1")

        oai_cfg = UpstreamConfig(api_key="k2", endpoint="https://api.openai.com", provider="openai")
        url, hdrs = build_upstream_target(oai_cfg, "text-embedding-3-large", endpoint_kind="embeddings")
        self.assertEqual(url, "https://api.openai.com/v1/embeddings")
        self.assertEqual(hdrs["Authorization"], "Bearer k2")

        hf_cfg = UpstreamConfig(api_key="k3", endpoint="", provider="huggingface")
        url, hdrs = build_upstream_target(hf_cfg, "BAAI/bge-large-en-v1.5", endpoint_kind="embeddings")
        self.assertEqual(url, "https://router.huggingface.co/v1/embeddings")
        self.assertEqual(hdrs["Authorization"], "Bearer k3")

    def test_root_index_and_openapi_parity_and_liveness(self):
        # 1. Root JSON discovery index
        with urllib.request.urlopen(f"http://{self.host}:{self.port}/") as resp:
            self.assertEqual(resp.status, 200)
            self.assertIn("application/json", resp.headers.get("Content-Type", ""))
            root_data = json.loads(resp.read().decode())

        self.assertEqual(root_data.get("service"), "ai-sentinel")
        self.assertEqual(root_data.get("docs"), "/docs")
        self.assertEqual(root_data.get("openapi"), "/openapi.json")
        self.assertEqual(root_data.get("provider"), "azure")
        self.assertEqual(root_data.get("default_model"), "gpt-4o-mini")
        self.assertEqual(root_data.get("default_embedding_model"), "text-embedding-3-large")
        self.assertIs(root_data.get("multi_tenant"), False)
        self.assertTrue(len(root_data.get("endpoints", [])) >= 10)

        # Health includes multi_tenant boolean
        with urllib.request.urlopen(f"http://{self.host}:{self.port}/health") as resp:
            health_data = json.loads(resp.read().decode())
        self.assertIs(health_data.get("multi_tenant"), False)

        # 2. OpenAPI 3.1.0 schema
        with urllib.request.urlopen(f"http://{self.host}:{self.port}/openapi.json") as resp:
            self.assertEqual(resp.status, 200)
            self.assertIn("application/json", resp.headers.get("Content-Type", ""))
            spec = json.loads(resp.read().decode())

        self.assertEqual(spec.get("openapi"), "3.1.0")
        self.assertEqual(spec.get("info", {}).get("title"), "AI Sentinel Proxy API")
        self.assertIn("XMockMode", spec.get("components", {}).get("parameters", {}))
        sec_schemes = spec.get("components", {}).get("securitySchemes", {})
        self.assertIn("BearerAuth", sec_schemes)
        self.assertIn("ApiKeyAuth", sec_schemes)
        self.assertIn("401", spec["paths"]["/v1/chat/completions"]["post"]["responses"])
        self.assertIn("401", spec["paths"]["/v1/embeddings"]["post"]["responses"])
        self.assertIn("401", spec["paths"]["/v1/audio/speech"]["post"]["responses"])
        self.assertIn("/openai/deployments/{deployment}/audio/speech", spec["paths"])
        self.assertIn("AudioSpeechRequest", spec.get("components", {}).get("schemas", {}))
        self.assertIn("401", spec["paths"]["/budget"]["get"]["responses"])
        budget_props = spec["components"]["schemas"]["BudgetResponse"]["properties"]
        for field in (
            "session_remaining_usd",
            "daily_remaining_usd",
            "global_daily_remaining_usd",
            "total_transactions",
            "live_transactions",
            "token",
        ):
            self.assertIn(field, budget_props)
        self.assertIn("TokenBudgetSummary", spec["components"]["schemas"])
        self.assertIn("ChatCompletionRequest", spec.get("components", {}).get("schemas", {}))
        self.assertIn("EmbeddingRequest", spec.get("components", {}).get("schemas", {}))

        # 3. Exact (method, path) parity invariant between GET / and GET /openapi.json
        root_pairs = {(ep["method"].upper(), ep["path"]) for ep in root_data["endpoints"]}
        openapi_pairs = set()
        for path, ops in spec.get("paths", {}).items():
            for method in ops:
                if method.lower() in {"get", "post", "put", "delete", "patch", "options"}:
                    openapi_pairs.add((method.upper(), path))
        self.assertEqual(root_pairs, openapi_pairs)

        # 4. Liveness oracle: every documented GET route responds HTTP 200
        for method, path in sorted(openapi_pairs):
            if method == "GET" and "{" not in path:
                with urllib.request.urlopen(f"http://{self.host}:{self.port}{path}") as resp:
                    self.assertEqual(resp.status, 200, f"Documented GET {path} did not return 200")

    def test_docs_html_is_offline_and_readable(self):
        for docs_path in ("/docs", "/docs/"):
            with urllib.request.urlopen(f"http://{self.host}:{self.port}{docs_path}") as resp:
                self.assertEqual(resp.status, 200)
                self.assertIn("text/html", resp.headers.get("Content-Type", ""))
                self.assertEqual(resp.headers.get("X-Content-Type-Options"), "nosniff")
                html = resp.read().decode("utf-8")

            self.assertIn("<!DOCTYPE html>", html)
            self.assertIn("/openapi.json", html)
            self.assertIn("X-Mock-Mode", html)
            self.assertIn("sentinel-token-input", html)
            self.assertIn("multi_tenant", html)
            # Zero external CDN script/stylesheet references
            self.assertNotIn("https://", html)
            self.assertNotIn("http://", html)

    def test_extract_client_token_header_invariants(self):
        self.assertEqual(extract_client_token({"Authorization": "Bearer sk-snt-abc"}), "sk-snt-abc")
        self.assertEqual(extract_client_token({"Authorization": "bearer   sk-snt-xyz  "}), "sk-snt-xyz")
        self.assertEqual(extract_client_token({"api-key": " sk-snt-az "}), "sk-snt-az")
        self.assertEqual(
            extract_client_token({"Authorization": "Basic dXNlcjpwYXNz", "api-key": "sk-snt-fallback"}),
            "sk-snt-fallback",
        )
        self.assertIsNone(extract_client_token({"Authorization": "Bearer   "}))
        self.assertIsNone(extract_client_token({}))

    def test_audio_speech_mock_and_validation(self):
        # Empty input -> 400
        req_bad = urllib.request.Request(
            f"http://{self.host}:{self.port}/v1/audio/speech",
            data=json.dumps({"model": "gpt-4o-mini-tts", "input": ""}).encode("utf-8"),
            headers={"Content-Type": "application/json", "X-Mock-Mode": "true"},
            method="POST",
        )
        with self.assertRaises(urllib.error.HTTPError) as ctx:
            urllib.request.urlopen(req_bad)
        self.assertEqual(ctx.exception.code, 400)

        # Valid mock request -> valid silent MP3 audio at $0.00 spend
        req_ok = urllib.request.Request(
            f"http://{self.host}:{self.port}/v1/audio/speech",
            data=json.dumps({
                "model": "gpt-4o-mini-tts",
                "input": "Rom greift Neapel an!",
                "voice": "ash",
                "instructions": "Energetic sports commentator",
            }).encode("utf-8"),
            headers={"Content-Type": "application/json", "X-Mock-Mode": "true"},
            method="POST",
        )
        with urllib.request.urlopen(req_ok) as resp:
            self.assertEqual(resp.status, 200)
            self.assertIn("audio/mpeg", resp.headers.get("Content-Type", ""))
            audio = resp.read()
            self.assertGreater(len(audio), 400)
            self.assertEqual(audio[0], 0xFF)
            self.assertEqual(audio[1] & 0xE0, 0xE0)

    def test_multi_endpoint_live_routing_audio_speech_and_ledger_spend(self):
        import tempfile
        from http.server import BaseHTTPRequestHandler, HTTPServer
        from ai_sentinel.crypto import FernetKeyManager
        from ai_sentinel.ledger import CostLedger

        captured = []
        fake_mp3 = (b"\xff\xfb\x90\x64" + b"\x00" * 413) * 40  # ~16.7 KB

        class FakeAzureHandler(BaseHTTPRequestHandler):
            label = "primary"

            def log_message(self, fmt, *args):
                pass

            def do_POST(self):
                length = int(self.headers.get("Content-Length", 0))
                body = json.loads(self.rfile.read(length).decode("utf-8"))
                captured.append({
                    "label": self.label,
                    "path": self.path,
                    "api_key": self.headers.get("api-key"),
                    "body": body,
                })
                self.send_response(200)
                self.send_header("Content-Type", "audio/mpeg")
                self.send_header("Content-Length", str(len(fake_mp3)))
                self.end_headers()
                self.wfile.write(fake_mp3)

        class PrimaryHandler(FakeAzureHandler):
            label = "primary"

        class SecondaryHandler(FakeAzureHandler):
            label = "secondary"

        primary_srv = HTTPServer(("127.0.0.1", 0), PrimaryHandler)
        secondary_srv = HTTPServer(("127.0.0.1", 0), SecondaryHandler)
        t1 = threading.Thread(target=primary_srv.serve_forever, daemon=True)
        t2 = threading.Thread(target=secondary_srv.serve_forever, daemon=True)
        t1.start()
        t2.start()

        with tempfile.TemporaryDirectory() as tmpdir:
            ledger = CostLedger(
                db_path=f"{tmpdir}/ledger.sqlite",
                session_budget_usd=5.0,
                daily_budget_usd=10.0,
                max_rpm=60,
            )
            km = FernetKeyManager()
            default_cfg = UpstreamConfig(
                api_key="sk-primary-secret",
                endpoint=f"http://127.0.0.1:{primary_srv.server_port}",
                provider="azure",
                api_version="2024-12-01-preview",
            )
            router = km.resolve_upstream_router(
                default_cfg,
                routes_json=json.dumps({
                    "upstreams": {
                        "azure-tts": {
                            "provider": "azure",
                            "endpoint": f"http://127.0.0.1:{secondary_srv.server_port}",
                            "api_version": "2025-03-01-preview",
                            "api_key": "sk-secondary-tts-secret",
                        }
                    },
                    "routes": [
                        {"match": "gpt-4o-mini-tts", "upstream": "azure-tts"},
                        {"match": "*", "upstream": "default"},
                    ],
                }),
            )
            routed_srv = create_server(
                host="127.0.0.1",
                port=0,
                upstream_config=default_cfg,
                upstream_router=router,
                ledger=ledger,
                default_mock=False,
            )
            rport = routed_srv.server_address[1]
            rt = threading.Thread(target=routed_srv.serve_forever, daemon=True)
            rt.start()
            try:
                # /health shows route_count & patterns ONLY, never URLs or keys
                with urllib.request.urlopen(f"http://127.0.0.1:{rport}/health") as hr:
                    hdata = json.loads(hr.read().decode("utf-8"))
                self.assertEqual(hdata["route_count"], 2)
                self.assertEqual(hdata["routes"], ["gpt-4o-mini-tts", "*"])
                self.assertNotIn("sk-secondary-tts-secret", json.dumps(hdata))

                # 1. gpt-4o-mini-tts -> hits SECONDARY endpoint with 2025-03-01-preview + secondary key
                req1 = urllib.request.Request(
                    f"http://127.0.0.1:{rport}/v1/audio/speech",
                    data=json.dumps({
                        "model": "gpt-4o-mini-tts",
                        "input": "Rom schlägt im Herbst zu!",
                        "voice": "ash",
                        "instructions": "Excited commentator",
                    }).encode("utf-8"),
                    headers={"Content-Type": "application/json"},
                    method="POST",
                )
                with urllib.request.urlopen(req1) as r1:
                    self.assertEqual(r1.status, 200)
                    self.assertEqual(r1.read(), fake_mp3)

                # 2. tts-hd -> matches '*' -> hits PRIMARY endpoint with 2024-12-01-preview + primary key
                req2 = urllib.request.Request(
                    f"http://127.0.0.1:{rport}/openai/deployments/tts-hd/audio/speech",
                    data=json.dumps({"input": "Klassische Ansage.", "voice": "onyx"}).encode("utf-8"),
                    headers={"Content-Type": "application/json"},
                    method="POST",
                )
                with urllib.request.urlopen(req2) as r2:
                    self.assertEqual(r2.status, 200)
                    self.assertEqual(r2.read(), fake_mp3)

                self.assertEqual(len(captured), 2)
                self.assertEqual(captured[0]["label"], "secondary")
                self.assertIn("/openai/deployments/gpt-4o-mini-tts/audio/speech?api-version=2025-03-01-preview", captured[0]["path"])
                self.assertEqual(captured[0]["api_key"], "sk-secondary-tts-secret")
                self.assertEqual(captured[0]["body"]["instructions"], "Excited commentator")

                self.assertEqual(captured[1]["label"], "primary")
                self.assertIn("/openai/deployments/tts-hd/audio/speech?api-version=2024-12-01-preview", captured[1]["path"])
                self.assertEqual(captured[1]["api_key"], "sk-primary-secret")

                # Verify both transactions recorded non-zero USD spend in CostLedger
                overview = ledger.get_budget_overview()
                self.assertEqual(overview["live_transactions"], 2)
                self.assertGreater(overview["session_spend_usd"], 0.0)
            finally:
                routed_srv.shutdown()
                routed_srv.server_close()
                ledger.close()
                primary_srv.shutdown()
                primary_srv.server_close()
                secondary_srv.shutdown()
                secondary_srv.server_close()

if __name__ == '__main__':
    unittest.main()
