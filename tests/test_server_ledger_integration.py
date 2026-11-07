import json
import time
import tempfile
import threading
import urllib.request
import urllib.error
import unittest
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

if __name__ == '__main__':
    unittest.main()
