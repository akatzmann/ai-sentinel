import os
import time
import json
import subprocess
import urllib.error
import urllib.request
import unittest

class TestContainerIntegration(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.container_name = "test-ai-sentinel-verification"
        cls.port = 28088  # Ephemeral verification port
        cls.image_tag = "ai-sentinel:test"

        # Step 1: Build the container image inside the worktree
        print(f"\n[container-test] Building image {cls.image_tag}...")
        build_cmd = ["podman", "build", "-t", cls.image_tag, "."]
        subprocess.run(build_cmd, check=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE)

        # Step 2: Remove any leftover container
        subprocess.run(["podman", "rm", "-f", cls.container_name], stderr=subprocess.DEVNULL)

        # Step 3: Run container with mock mode enabled
        print(f"[container-test] Starting container on port {cls.port}...")
        run_cmd = [
            "podman", "run", "-d",
            "--name", cls.container_name,
            "-p", f"{cls.port}:8088",
            "-e", "SENTINEL_DEFAULT_MOCK=true",
            "-e", "SENTINEL_SESSION_BUDGET_USD=0.50",
            cls.image_tag
        ]
        subprocess.run(run_cmd, check=True)

        # Step 4: Wait for container to be ready
        ready = False
        url = f"http://127.0.0.1:{cls.port}/health"
        for _ in range(30):
            try:
                with urllib.request.urlopen(url, timeout=1) as resp:
                    if resp.status == 200:
                        ready = True
                        break
            except Exception:
                time.sleep(0.2)

        if not ready:
            logs = subprocess.run(["podman", "logs", cls.container_name], capture_output=True, text=True)
            cls.tearDownClass()
            raise RuntimeError(f"Container failed to respond within timeout. Logs:\n{logs.stdout}\n{logs.stderr}")

    @classmethod
    def tearDownClass(cls):
        print(f"\n[container-test] Dismantling container {cls.container_name}...")
        subprocess.run(["podman", "rm", "-f", cls.container_name], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

    def test_container_health(self):
        url = f"http://127.0.0.1:{self.port}/health"
        with urllib.request.urlopen(url) as resp:
            self.assertEqual(resp.status, 200)
            data = json.loads(resp.read().decode())
            self.assertEqual(data.get("status"), "healthy")

    def test_container_mock_completion(self):
        url = f"http://127.0.0.1:{self.port}/v1/chat/completions"
        payload = {
            "model": "gpt-4o-mini",
            "messages": [{"role": "user", "content": "Container test ping"}],
            "stream": False
        }
        headers = {"Content-Type": "application/json"}
        req = urllib.request.Request(url, data=json.dumps(payload).encode(), headers=headers)
        with urllib.request.urlopen(req) as resp:
            self.assertEqual(resp.status, 200)
            data = json.loads(resp.read().decode())
            self.assertEqual(data.get("object"), "chat.completion")
            self.assertIn("mock", data["choices"][0]["message"]["content"].lower())

    def test_container_budget_tracking(self):
        # Post a mock completion first to ensure transaction is recorded
        post_url = f"http://127.0.0.1:{self.port}/v1/chat/completions"
        payload = {
            "model": "gpt-4o-mini",
            "messages": [{"role": "user", "content": "Budget check transaction"}],
            "stream": False
        }
        headers = {"Content-Type": "application/json"}
        req = urllib.request.Request(post_url, data=json.dumps(payload).encode(), headers=headers)
        with urllib.request.urlopen(req) as resp:
            self.assertEqual(resp.status, 200)

        # Now verify budget reflects recorded mock transaction
        url = f"http://127.0.0.1:{self.port}/budget"
        with urllib.request.urlopen(url) as resp:
            self.assertEqual(resp.status, 200)
            data = json.loads(resp.read().decode())
            self.assertEqual(data.get("session_budget_usd"), 0.50)
            self.assertTrue(data.get("mock_transactions", 0) >= 1)

    def test_container_mock_embeddings(self):
        url = f"http://127.0.0.1:{self.port}/v1/embeddings"
        payload = {
            "model": "text-embedding-3-large",
            "input": ["container embedding one", "container embedding two"],
        }
        req = urllib.request.Request(
            url,
            data=json.dumps(payload).encode(),
            headers={"Content-Type": "application/json"},
        )
        with urllib.request.urlopen(req) as resp:
            self.assertEqual(resp.status, 200)
            data = json.loads(resp.read().decode())
            self.assertEqual(data.get("object"), "list")
            self.assertEqual(data.get("model"), "text-embedding-3-large")
            self.assertEqual(len(data.get("data", [])), 2)
            self.assertEqual(len(data["data"][0]["embedding"]), 3072)

    def test_container_discovery_openapi_and_docs(self):
        with urllib.request.urlopen(f"http://127.0.0.1:{self.port}/") as resp:
            self.assertEqual(resp.status, 200)
            root_data = json.loads(resp.read().decode())
            self.assertEqual(root_data.get("service"), "ai-sentinel")
            self.assertEqual(root_data.get("docs"), "/docs")
            self.assertEqual(root_data.get("openapi"), "/openapi.json")

        with urllib.request.urlopen(f"http://127.0.0.1:{self.port}/openapi.json") as resp:
            self.assertEqual(resp.status, 200)
            spec = json.loads(resp.read().decode())
            self.assertEqual(spec.get("openapi"), "3.1.0")
            self.assertIn("/v1/chat/completions", spec.get("paths", {}))
            self.assertIn("/v1/embeddings", spec.get("paths", {}))

        with urllib.request.urlopen(f"http://127.0.0.1:{self.port}/docs") as resp:
            self.assertEqual(resp.status, 200)
            self.assertIn("text/html", resp.headers.get("Content-Type", ""))
            html = resp.read().decode("utf-8")
            self.assertIn("/openapi.json", html)
            self.assertNotIn("https://", html)


class TestContainerMultiTenantE2E(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.container_name = "test-ai-sentinel-multitenant"
        cls.port = 28091
        cls.image_tag = "ai-sentinel:test"

        subprocess.run(["podman", "build", "-t", cls.image_tag, "."], check=True, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        subprocess.run(["podman", "rm", "-f", cls.container_name], stderr=subprocess.DEVNULL)

        run_cmd = [
            "podman", "run", "-d",
            "--name", cls.container_name,
            "-p", f"{cls.port}:8088",
            "-e", "UPSTREAM_API_KEY=sk-e2e-upstream-placeholder",
            "-e", "UPSTREAM_PROVIDER=openai",
            "-e", "SENTINEL_MULTI_TENANT=true",
            "-e", "SENTINEL_SESSION_BUDGET_USD=2.00",
            "-e", "SENTINEL_DAILY_BUDGET_USD=2.00",
            "-e", "SENTINEL_MAX_DAILY_BUDGET_USD=5.00",
            cls.image_tag,
        ]
        subprocess.run(run_cmd, check=True)

        ready = False
        for _ in range(30):
            try:
                with urllib.request.urlopen(f"http://127.0.0.1:{cls.port}/health", timeout=1) as resp:
                    if resp.status == 200:
                        ready = True
                        break
            except Exception:
                time.sleep(0.2)
        if not ready:
            logs = subprocess.run(["podman", "logs", cls.container_name], capture_output=True, text=True)
            cls.tearDownClass()
            raise RuntimeError(
                f"Multi-tenant container failed to become healthy. Logs:\n{logs.stdout}\n{logs.stderr}"
            )

    @classmethod
    def tearDownClass(cls):
        subprocess.run(["podman", "rm", "-f", cls.container_name], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

    def _exec_token(self, *args):
        return subprocess.run(
            ["podman", "exec", self.container_name, "python3", "-m", "ai_sentinel", "token", *args],
            capture_output=True,
            text=True,
            check=True,
        )

    def test_live_multitenant_create_auth_budget_and_revoke_without_restart(self):
        # 1. /health reports multi_tenant=True
        with urllib.request.urlopen(f"http://127.0.0.1:{self.port}/health") as resp:
            health = json.loads(resp.read().decode())
        self.assertIs(health.get("multi_tenant"), True)

        # 2. Unauthenticated request fails closed with 401 (even with X-Mock-Mode: true)
        post_url = f"http://127.0.0.1:{self.port}/v1/chat/completions"
        payload = json.dumps({"model": "gpt-4o-mini", "messages": [{"role": "user", "content": "ping"}]}).encode()
        req_unauth = urllib.request.Request(post_url, data=payload, headers={"Content-Type": "application/json", "X-Mock-Mode": "true"})
        with self.assertRaises(urllib.error.HTTPError) as ctx:
            urllib.request.urlopen(req_unauth)
        self.assertEqual(ctx.exception.code, 401)

        # 3. Create token live via exec (zero restart)
        created = json.loads(self._exec_token("create", "e2e-app", "--json").stdout)
        raw_token = created["token"]
        self.assertTrue(raw_token.startswith("sk-snt-"))

        # 4. Authenticated request succeeds immediately
        req_auth = urllib.request.Request(
            post_url,
            data=payload,
            headers={"Content-Type": "application/json", "Authorization": f"Bearer {raw_token}", "X-Mock-Mode": "true"},
        )
        with urllib.request.urlopen(req_auth) as resp:
            self.assertEqual(resp.status, 200)

        # 5. Authenticated /budget returns caller-scoped token section
        req_budget = urllib.request.Request(
            f"http://127.0.0.1:{self.port}/budget",
            headers={"Authorization": f"Bearer {raw_token}"},
        )
        with urllib.request.urlopen(req_budget) as resp:
            budget = json.loads(resp.read().decode())
        self.assertEqual(budget["token"]["label"], "e2e-app")
        self.assertEqual(budget["token"]["scope"], "shared")
        self.assertEqual(budget["max_daily_budget_usd"], 5.00)

        # 6. Live budget cap update to $0.00 triggers HTTP 429 without restart
        self._exec_token("set", "e2e-app", "--daily", "0.00", "--json")
        with self.assertRaises(urllib.error.HTTPError) as ctx_429:
            urllib.request.urlopen(req_auth)
        self.assertEqual(ctx_429.exception.code, 429)

        # 7. Live revoke triggers HTTP 401 immediately without restart
        self._exec_token("revoke", "e2e-app", "--json")
        with self.assertRaises(urllib.error.HTTPError) as ctx_rev:
            urllib.request.urlopen(req_auth)
        self.assertEqual(ctx_rev.exception.code, 401)

if __name__ == '__main__':
    unittest.main()
