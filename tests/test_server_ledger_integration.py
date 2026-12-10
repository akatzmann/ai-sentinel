import json
import shutil
import time
import tempfile
import threading
import urllib.request
import urllib.error
import unittest
import uuid
from pathlib import Path
from ai_sentinel.crypto import UpstreamConfig
from ai_sentinel.ledger import CostLedger
from ai_sentinel.server import create_server

class TestServerLedgerIntegration(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp_dir = tempfile.TemporaryDirectory()
        cls.db_path = f"{cls.temp_dir.name}/integ_ledger.sqlite"
        cls.port = 18090
        cls.host = "127.0.0.1"

        # Tiny budget for quick 429 testing: $0.001
        cls.ledger = CostLedger(
            db_path=cls.db_path,
            session_budget_usd=0.001,
            daily_budget_usd=0.01,
            max_rpm=10
        )
        cls.upstream_config = UpstreamConfig(
            api_key="mock-key",
            endpoint="https://mock.openai.azure.com/",
            provider="azure",
            default_model="gpt-4o-mini"
        )
        cls.server = create_server(
            host=cls.host,
            port=cls.port,
            upstream_config=cls.upstream_config,
            ledger=cls.ledger,
            default_mock=True
        )
        cls.server_thread = threading.Thread(target=cls.server.serve_forever, daemon=True)
        cls.server_thread.start()
        time.sleep(0.05)

    @classmethod
    def tearDownClass(cls):
        threading.Thread(target=cls.server.shutdown, daemon=True).start()
        cls.server.server_close()
        cls.ledger.close()
        cls.temp_dir.cleanup()

    def test_1_budget_endpoint_returns_metrics(self):
        url = f"http://{self.host}:{self.port}/budget"
        with urllib.request.urlopen(url) as resp:
            self.assertEqual(resp.status, 200)
            data = json.loads(resp.read().decode())
            self.assertEqual(data["session_budget_usd"], 0.001)
            self.assertIn("session_spend_usd", data)

    def test_2_metrics_endpoint_aggregates_usage(self):
        # Make a mock request
        post_url = f"http://{self.host}:{self.port}/v1/chat/completions"
        payload = {"messages": [{"role": "user", "content": "hello"}], "stream": False}
        req = urllib.request.Request(
            post_url,
            data=json.dumps(payload).encode(),
            headers={"Content-Type": "application/json"}
        )
        with urllib.request.urlopen(req) as resp:
            self.assertEqual(resp.status, 200)

        # Check /metrics
        metrics_url = f"http://{self.host}:{self.port}/metrics"
        with urllib.request.urlopen(metrics_url) as resp:
            self.assertEqual(resp.status, 200)
            data = json.loads(resp.read().decode())
            self.assertTrue(len(data.get("models", [])) > 0)
            self.assertEqual(data["models"][0]["requests"], 1)

    def test_3_fail_closed_on_budget_exceeded(self):
        # Artificially inject spend into ledger to exhaust budget
        self.ledger.record(
            model="gpt-4o",
            prompt_tokens=5000,
            completion_tokens=5000,
            is_mock=False
        )

        post_url = f"http://{self.host}:{self.port}/v1/chat/completions"
        payload = {"messages": [{"role": "user", "content": "should be blocked"}], "stream": False}
        req = urllib.request.Request(
            post_url,
            data=json.dumps(payload).encode(),
            headers={"Content-Type": "application/json"}
        )

        with self.assertRaises(urllib.error.HTTPError) as ctx:
            urllib.request.urlopen(req)

        self.assertEqual(ctx.exception.code, 429)
        err_data = json.loads(ctx.exception.read().decode())
        self.assertEqual(err_data["error"]["code"], "budget_limit")
        self.assertIn("Session budget ceiling", err_data["error"]["message"])

    def test_4_embeddings_fail_closed_on_budget_exceeded(self):
        post_url = f"http://{self.host}:{self.port}/v1/embeddings"
        payload = {"model": "text-embedding-3-large", "input": ["blocked embed"]}
        req = urllib.request.Request(
            post_url,
            data=json.dumps(payload).encode(),
            headers={"Content-Type": "application/json"},
        )
        with self.assertRaises(urllib.error.HTTPError) as ctx:
            urllib.request.urlopen(req)
        self.assertEqual(ctx.exception.code, 429)
        err_data = json.loads(ctx.exception.read().decode())
        self.assertEqual(err_data["error"]["code"], "budget_limit")

    def test_5_live_embedding_proxy_records_prompt_tokens_and_cost(self):
        from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

        received = {}

        class FakeUpstream(BaseHTTPRequestHandler):
            def log_message(self, format, *args):
                pass

            def do_POST(self):
                length = int(self.headers.get("Content-Length", 0))
                received["path"] = self.path
                received["auth"] = self.headers.get("Authorization")
                received["body"] = json.loads(self.rfile.read(length).decode())
                resp_payload = json.dumps({
                    "object": "list",
                    "data": [{"object": "embedding", "index": 0, "embedding": [0.6, 0.8]}],
                    "model": "text-embedding-3-large",
                    "usage": {"prompt_tokens": 10_000, "total_tokens": 10_000},
                }).encode()
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(resp_payload)))
                self.end_headers()
                self.wfile.write(resp_payload)

        upstream = ThreadingHTTPServer(("127.0.0.1", 0), FakeUpstream)
        upstream_port = upstream.server_address[1]
        up_thread = threading.Thread(target=upstream.serve_forever, daemon=True)
        up_thread.start()

        live_ledger = CostLedger(
            db_path=f"{self.temp_dir.name}/live_embed.sqlite",
            session_budget_usd=1.00,
            daily_budget_usd=2.00,
            max_rpm=30,
        )
        live_cfg = UpstreamConfig(
            api_key="sk-live-secret",
            endpoint=f"http://127.0.0.1:{upstream_port}",
            provider="openai",
            default_embedding_model="text-embedding-3-large",
        )
        proxy = create_server(host="127.0.0.1", port=0, upstream_config=live_cfg, ledger=live_ledger, default_mock=False)
        proxy_port = proxy.server_address[1]
        proxy_thread = threading.Thread(target=proxy.serve_forever, daemon=True)
        proxy_thread.start()
        try:
            req = urllib.request.Request(
                f"http://127.0.0.1:{proxy_port}/v1/embeddings",
                data=json.dumps({"input": ["hello live embed"]}).encode(),
                headers={"Content-Type": "application/json"},
            )
            with urllib.request.urlopen(req) as resp:
                self.assertEqual(resp.status, 200)
                data = json.loads(resp.read().decode())
            self.assertEqual(data["data"][0]["embedding"], [0.6, 0.8])
            self.assertEqual(received["path"], "/v1/embeddings")
            self.assertEqual(received["auth"], "Bearer sk-live-secret")
            # 10,000 tokens * $0.13 / 1M = $0.0013
            overview = live_ledger.get_budget_overview()
            self.assertAlmostEqual(overview["session_spend_usd"], 0.0013, places=6)
            self.assertEqual(overview["live_transactions"], 1)
        finally:
            proxy.shutdown()
            proxy.server_close()
            upstream.shutdown()
            upstream.server_close()
            live_ledger.close()

    def test_6_live_chat_proxy_applies_cached_prompt_token_discount(self):
        from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

        class FakeChatUpstream(BaseHTTPRequestHandler):
            def log_message(self, format, *args):
                pass

            def do_POST(self):
                length = int(self.headers.get("Content-Length", 0))
                _ = self.rfile.read(length)
                resp_payload = json.dumps({
                    "id": "chatcmpl-live-cached",
                    "object": "chat.completion",
                    "model": "gpt-5.4-nano",
                    "choices": [{
                        "index": 0,
                        "message": {"role": "assistant", "content": "ok"},
                        "finish_reason": "stop",
                    }],
                    "usage": {
                        "prompt_tokens": 100_000,
                        "completion_tokens": 10_000,
                        "total_tokens": 110_000,
                        "prompt_tokens_details": {"cached_tokens": 80_000},
                    },
                }).encode()
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(resp_payload)))
                self.end_headers()
                self.wfile.write(resp_payload)

        upstream = ThreadingHTTPServer(("127.0.0.1", 0), FakeChatUpstream)
        upstream_port = upstream.server_address[1]
        threading.Thread(target=upstream.serve_forever, daemon=True).start()

        live_ledger = CostLedger(
            db_path=f"{self.temp_dir.name}/live_chat_cached.sqlite",
            session_budget_usd=1.00,
            daily_budget_usd=2.00,
            max_rpm=30,
        )
        live_cfg = UpstreamConfig(
            api_key="sk-live-secret",
            endpoint=f"http://127.0.0.1:{upstream_port}",
            provider="openai",
            default_model="gpt-5.4-nano",
        )
        proxy = create_server(host="127.0.0.1", port=0, upstream_config=live_cfg, ledger=live_ledger, default_mock=False)
        proxy_port = proxy.server_address[1]
        threading.Thread(target=proxy.serve_forever, daemon=True).start()
        try:
            req = urllib.request.Request(
                f"http://127.0.0.1:{proxy_port}/v1/chat/completions",
                data=json.dumps({
                    "model": "gpt-5.4-nano",
                    "messages": [{"role": "user", "content": "ping"}],
                }).encode(),
                headers={"Content-Type": "application/json"},
            )
            with urllib.request.urlopen(req) as resp:
                self.assertEqual(resp.status, 200)

            with urllib.request.urlopen(f"http://127.0.0.1:{proxy_port}/budget") as resp:
                budget = json.loads(resp.read().decode())
            # (20k * $0.20 + 80k * $0.02 + 10k * $1.25) / 1M = $0.0181
            self.assertAlmostEqual(budget["session_spend_usd"], 0.0181, places=6)
            self.assertEqual(budget["live_transactions"], 1)
        finally:
            proxy.shutdown()
            proxy.server_close()
            upstream.shutdown()
            upstream.server_close()
            live_ledger.close()


class TestMultiTenantProxyAuthIntegration(unittest.TestCase):
    def setUp(self):
        self.tmp_root = Path(__file__).resolve().parent.parent / ".tmp" / f"mt-proxy-{uuid.uuid4().hex[:8]}"
        self.tmp_root.mkdir(parents=True, exist_ok=True)
        self.db_path = str(self.tmp_root / "mt_proxy.sqlite")
        self.ledger = CostLedger(
            db_path=self.db_path,
            session_budget_usd=2.00,
            daily_budget_usd=2.00,
            max_daily_budget_usd=5.00,
            multi_tenant=True,
            max_rpm=100,
        )
        self.cfg = UpstreamConfig(
            api_key="sk-upstream-secret",
            endpoint="https://mock.openai.azure.com/",
            provider="azure",
            default_model="gpt-4o",
            default_embedding_model="text-embedding-3-large",
        )
        self.server = create_server(
            host="127.0.0.1",
            port=0,
            upstream_config=self.cfg,
            ledger=self.ledger,
            default_mock=False,
            multi_tenant=True,
        )
        self.port = self.server.server_address[1]
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()
        self.ledger.close()
        shutil.rmtree(self.tmp_root, ignore_errors=True)

    def _post(self, path: str, payload: dict, headers: dict):
        req = urllib.request.Request(
            f"http://127.0.0.1:{self.port}{path}",
            data=json.dumps(payload).encode(),
            headers={"Content-Type": "application/json", **headers},
        )
        return urllib.request.urlopen(req)

    def test_rejects_missing_unknown_and_revoked_tokens_including_mock_header(self):
        t1 = self.ledger.create_token("app-one")
        raw_tok = t1["token"]

        for path, body in (
            ("/v1/chat/completions", {"messages": [{"role": "user", "content": "hi"}]}),
            ("/v1/embeddings", {"input": ["hello"]}),
        ):
            # Missing token (even with X-Mock-Mode: true) -> 401
            with self.assertRaises(urllib.error.HTTPError) as ctx:
                self._post(path, body, {"X-Mock-Mode": "true"})
            self.assertEqual(ctx.exception.code, 401)
            err = json.loads(ctx.exception.read().decode())
            self.assertEqual(err["error"]["code"], "invalid_api_key")
            self.assertEqual(err["error"]["type"], "authentication_error")

            # Dummy / unknown Bearer token -> 401
            with self.assertRaises(urllib.error.HTTPError) as ctx:
                self._post(path, body, {"Authorization": "Bearer sentinel-local", "X-Mock-Mode": "true"})
            self.assertEqual(ctx.exception.code, 401)

        # Valid Bearer token with X-Mock-Mode: true succeeds and attributes mock call
        with self._post(
            "/v1/chat/completions",
            {"messages": [{"role": "user", "content": "ok"}]},
            {"Authorization": f"Bearer {raw_tok}", "X-Mock-Mode": "true"},
        ) as resp:
            self.assertEqual(resp.status, 200)

        # Valid Azure api-key header succeeds on embeddings
        with self._post(
            "/v1/embeddings",
            {"input": ["azure auth"]},
            {"api-key": raw_tok, "X-Mock-Mode": "true"},
        ) as resp:
            self.assertEqual(resp.status, 200)

        # Live revoke takes effect immediately on next request
        self.ledger.revoke_token("app-one")
        with self.assertRaises(urllib.error.HTTPError) as ctx:
            self._post(
                "/v1/chat/completions",
                {"messages": [{"role": "user", "content": "after revoke"}]},
                {"Authorization": f"Bearer {raw_tok}", "X-Mock-Mode": "true"},
            )
        self.assertEqual(ctx.exception.code, 401)

    def test_budget_endpoint_caller_scoped_and_three_gate_http_enforcement(self):
        t_shared = self.ledger.create_token("shared-app")
        t_custom = self.ledger.create_token("custom-app", daily_budget_usd=5.00)

        # Exhaust $2.00 shared pool
        self.ledger.record("gpt-4o", 0, 200_000, is_mock=False, token_record=t_shared)

        # Shared token is blocked (429), custom token is still allowed (200)
        with self.assertRaises(urllib.error.HTTPError) as ctx:
            self._post(
                "/v1/chat/completions",
                {"messages": [{"role": "user", "content": "over shared"}]},
                {"Authorization": f"Bearer {t_shared['token']}", "X-Mock-Mode": "true"},
            )
        self.assertEqual(ctx.exception.code, 429)

        with self._post(
            "/v1/chat/completions",
            {"messages": [{"role": "user", "content": "custom allowed"}]},
            {"Authorization": f"Bearer {t_custom['token']}", "X-Mock-Mode": "true"},
        ) as resp:
            self.assertEqual(resp.status, 200)

        # Unauthenticated GET /budget returns aggregate without token section
        with urllib.request.urlopen(f"http://127.0.0.1:{self.port}/budget") as resp:
            agg = json.loads(resp.read().decode())
            self.assertTrue(agg["multi_tenant"])
            self.assertEqual(agg["max_daily_budget_usd"], 5.00)
            self.assertNotIn("token", agg)

        # Authenticated GET /budget includes caller-scoped token stats
        req = urllib.request.Request(
            f"http://127.0.0.1:{self.port}/budget",
            headers={"Authorization": f"Bearer {t_custom['token']}"},
        )
        with urllib.request.urlopen(req) as resp:
            scoped = json.loads(resp.read().decode())
            self.assertEqual(scoped["token"]["label"], "custom-app")
            self.assertEqual(scoped["token"]["scope"], "custom")
            self.assertAlmostEqual(scoped["token"]["daily_remaining_usd"], 3.00, places=4)

        # Explicit invalid token on GET /budget returns HTTP 401 (does not silently mask bad credentials)
        bad_budget_req = urllib.request.Request(
            f"http://127.0.0.1:{self.port}/budget",
            headers={"Authorization": "Bearer sk-snt-definitely-invalid"},
        )
        with self.assertRaises(urllib.error.HTTPError) as ctx_bad:
            urllib.request.urlopen(bad_budget_req)
        self.assertEqual(ctx_bad.exception.code, 401)

    def test_hf_and_azure_routes_enforce_auth_and_attribute_token_id(self):
        t_app = self.ledger.create_token("multi-route-app")
        for path, body in (
            ("/hf/v1/chat/completions", {"messages": [{"role": "user", "content": "hf"}]}),
            ("/hf/v1/embeddings", {"input": ["hf"]}),
            ("/openai/deployments/gpt-4o-mini/chat/completions", {"messages": [{"role": "user", "content": "az"}]}),
            ("/openai/deployments/text-embedding-3-small/embeddings", {"input": ["az"]}),
        ):
            with self.assertRaises(urllib.error.HTTPError) as ctx:
                self._post(path, body, {"X-Mock-Mode": "true"})
            self.assertEqual(ctx.exception.code, 401)

            with self._post(path, body, {"api-key": t_app["token"], "X-Mock-Mode": "true"}) as resp:
                self.assertEqual(resp.status, 200)

        metrics = self.ledger.get_metrics_overview()
        by_label = {item["label"]: item for item in metrics["tokens"]}
        self.assertEqual(by_label["multi-route-app"]["requests"], 4)

    def test_missing_key_fallback_mock_still_enforces_401_when_unauth_mock_not_explicit(self):
        fallback_server = create_server(
            host="127.0.0.1",
            port=0,
            upstream_config=UpstreamConfig(api_key="", endpoint="", provider="azure"),
            ledger=self.ledger,
            default_mock=True,
            multi_tenant=True,
            allow_unauth_mock=False,
        )
        fb_port = fallback_server.server_address[1]
        threading.Thread(target=fallback_server.serve_forever, daemon=True).start()
        try:
            with urllib.request.urlopen(f"http://127.0.0.1:{fb_port}/health") as resp:
                health = json.loads(resp.read().decode())
                self.assertIs(health.get("multi_tenant"), True)
                self.assertIs(health.get("default_mock"), True)

            req = urllib.request.Request(
                f"http://127.0.0.1:{fb_port}/v1/chat/completions",
                data=json.dumps({"messages": [{"role": "user", "content": "must fail closed"}]}).encode(),
                headers={"Content-Type": "application/json"},
            )
            with self.assertRaises(urllib.error.HTTPError) as ctx:
                urllib.request.urlopen(req)
            self.assertEqual(ctx.exception.code, 401)
        finally:
            fallback_server.shutdown()
            fallback_server.server_close()

    def test_server_level_default_mock_stays_open_even_with_multi_tenant(self):
        mock_server = create_server(
            host="127.0.0.1",
            port=0,
            upstream_config=self.cfg,
            ledger=self.ledger,
            default_mock=True,
            multi_tenant=True,
        )
        mock_port = mock_server.server_address[1]
        threading.Thread(target=mock_server.serve_forever, daemon=True).start()
        try:
            req = urllib.request.Request(
                f"http://127.0.0.1:{mock_port}/v1/chat/completions",
                data=json.dumps({"messages": [{"role": "user", "content": "open mock"}]}).encode(),
                headers={"Content-Type": "application/json"},
            )
            with urllib.request.urlopen(req) as resp:
                self.assertEqual(resp.status, 200)
        finally:
            mock_server.shutdown()
            mock_server.server_close()


if __name__ == '__main__':
    unittest.main()
