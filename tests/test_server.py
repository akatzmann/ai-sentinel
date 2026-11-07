import json
import time
import threading
import urllib.request
import urllib.error
import unittest
from ai_sentinel.crypto import UpstreamConfig
from ai_sentinel.server import create_server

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

if __name__ == '__main__':
    unittest.main()
