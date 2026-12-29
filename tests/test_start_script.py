import json
import os
import subprocess
import unittest
import urllib.request
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
START_SCRIPT = REPO_ROOT / "start.sh"


class TestStartScriptCLI(unittest.TestCase):
    def _run(self, *args, env=None):
        run_env = os.environ.copy()
        if env:
            run_env.update(env)
        return subprocess.run(
            [str(START_SCRIPT), *args],
            cwd=str(REPO_ROOT),
            capture_output=True,
            text=True,
            env=run_env,
        )

    def test_help_subcommand_and_flags(self):
        for arg in ("help", "--help", "-h"):
            res = self._run(arg)
            self.assertEqual(res.returncode, 0, msg=res.stderr)
            for token in (
                "start", "stop", "replace", "build", "status", "logs", "token",
                "--daemon", "--foreground", "--session-budget",
                "--multi-tenant", "--max-daily-budget", "--max-session-budget",
            ):
                self.assertIn(token, res.stdout)

    def test_dry_run_defaults_match_operator_config(self):
        res = self._run("start", "--dry-run", "--mock")
        self.assertEqual(res.returncode, 0, msg=res.stderr)
        out = res.stdout
        self.assertIn("run -d --rm --name ai-sentinel", out)
        self.assertIn("-p 127.0.0.1:8088:8088", out)
        self.assertIn("-v ai_sentinel_data:/data", out)
        self.assertIn("SENTINEL_SESSION_BUDGET_USD=0.25", out)
        self.assertIn("SENTINEL_DAILY_BUDGET_USD=2.00", out)
        self.assertIn("SENTINEL_RATE_LIMIT_RPM=30", out)
        self.assertIn("DEFAULT_MODEL=gpt-4o-mini", out)
        self.assertIn("DEFAULT_EMBEDDING_MODEL=text-embedding-3-large", out)

    def test_dry_run_env_key_and_fernet_key_passthrough(self):
        res_api = self._run(
            "start",
            "--dry-run",
            env={"UPSTREAM_API_KEY": "sk-synthetic-demo", "SENTINEL_KEY_FILE": "/nonexistent/nope.enc"},
        )
        self.assertEqual(res_api.returncode, 0, msg=res_api.stderr)
        self.assertIn("-e UPSTREAM_API_KEY", res_api.stdout)
        # Never leak the secret value onto the container CLI line
        self.assertNotIn("sk-synthetic-demo", res_api.stdout)
        self.assertNotIn("/keys/oai_key.enc", res_api.stdout)

        res_fernet = self._run(
            "start",
            "--dry-run",
            "--mock",
            env={"SENTINEL_FERNET_KEY": "synthetic-fernet-key"},
        )
        self.assertEqual(res_fernet.returncode, 0, msg=res_fernet.stderr)
        self.assertIn("-e SENTINEL_FERNET_KEY", res_fernet.stdout)
        self.assertNotIn("synthetic-fernet-key", res_fernet.stdout)

        res_pricing = self._run(
            "start",
            "--dry-run",
            "--mock",
            env={"SENTINEL_MODEL_PRICING_JSON": '{"gpt-5.6-sol":{"prompt":5.5,"completion":33.0}}'},
        )
        self.assertEqual(res_pricing.returncode, 0, msg=res_pricing.stderr)
        self.assertIn("-e SENTINEL_MODEL_PRICING_JSON", res_pricing.stdout)
        self.assertNotIn("gpt-5.6-sol", res_pricing.stdout)

    def test_dry_run_foreground_and_custom_overrides(self):
        res = self._run(
            "start",
            "--dry-run",
            "--foreground",
            "--mock",
            "--host", "0.0.0.0",
            "--port", "18088",
            "--session-budget", "5.00",
            "--daily-budget", "10.00",
            "--max-rpm", "300",
            "--model", "gpt-4o-mini",
            "--embedding-model", "text-embedding-3-small",
        )
        self.assertEqual(res.returncode, 0, msg=res.stderr)
        out = res.stdout
        self.assertNotIn(" -d ", out)
        self.assertIn("--rm --name ai-sentinel", out)
        self.assertIn("-p 0.0.0.0:18088:8088", out)
        self.assertIn("SENTINEL_SESSION_BUDGET_USD=5.00", out)
        self.assertIn("SENTINEL_DAILY_BUDGET_USD=10.00", out)
        self.assertIn("SENTINEL_RATE_LIMIT_RPM=300", out)
        self.assertIn("DEFAULT_MODEL=gpt-4o-mini", out)
        self.assertIn("DEFAULT_EMBEDDING_MODEL=text-embedding-3-small", out)
        self.assertIn("SENTINEL_DEFAULT_MOCK=true", out)

    def test_dry_run_replace_with_build_and_stop(self):
        res_rep = self._run("replace", "--dry-run", "--build", "--daemon", "--mock")
        self.assertEqual(res_rep.returncode, 0, msg=res_rep.stderr)
        self.assertIn("build -t ai-sentinel:latest", res_rep.stdout)
        self.assertIn("rm -f ai-sentinel", res_rep.stdout)
        self.assertIn("run -d --rm --name ai-sentinel", res_rep.stdout)

        res_stop = self._run("stop", "--dry-run")
        self.assertEqual(res_stop.returncode, 0, msg=res_stop.stderr)
        self.assertIn("rm -f ai-sentinel", res_stop.stdout)

    def test_unknown_command_fails_cleanly(self):
        res = self._run("bogus-cmd")
        self.assertNotEqual(res.returncode, 0)
        self.assertIn("Usage:", res.stderr + res.stdout)

    def test_dry_run_routes_file_auto_mounts_enc_keys_without_leaking_secrets(self):
        import tempfile

        with tempfile.TemporaryDirectory() as tmpdir:
            tts_enc = Path(tmpdir) / "oai_key_tts.enc"
            tts_enc.write_bytes(b"synthetic-encrypted-bytes")
            routes_path = Path(tmpdir) / "sentinel_routes.json"
            routes_path.write_text(
                json.dumps(
                    {
                        "upstreams": {
                            "azure-tts": {
                                "provider": "azure",
                                "endpoint": "https://secret-tts-endpoint.cognitiveservices.azure.com/",
                                "api_version": "2025-03-01-preview",
                                "key_file": str(tts_enc),
                            },
                            "azure-env": {
                                "provider": "azure",
                                "endpoint": "https://secret-env-endpoint.openai.azure.com/",
                                "api_key_env": "SENTINEL_EXTRA_SECRET_KEY",
                            },
                        },
                        "routes": [
                            {"match": "gpt-4o-mini-tts", "upstream": "azure-tts"},
                            {"match": "*", "upstream": "default"},
                        ],
                    }
                ),
                encoding="utf-8",
            )
            res = self._run(
                "start",
                "--dry-run",
                "--routes-file",
                str(routes_path),
                env={
                    "SENTINEL_KEY_FILE": "/nonexistent/default.enc",
                    "SENTINEL_FERNET_KEY": "synthetic-fernet",
                    "SENTINEL_EXTRA_SECRET_KEY": "sk-super-secret-value-do-not-print",
                },
            )
            self.assertEqual(res.returncode, 0, msg=res.stderr)
            out = res.stdout
            self.assertIn(f"-v {routes_path}:/keys/routes.json:ro", out)
            self.assertIn("-e SENTINEL_ROUTES_FILE=/keys/routes.json", out)
            self.assertIn(f"-v {tts_enc}:/keys/routes/oai_key_tts.enc:ro", out)
            self.assertIn("-e SENTINEL_EXTRA_SECRET_KEY", out)
            # Never leak endpoints or secret values onto --dry-run output
            self.assertNotIn("secret-tts-endpoint", out)
            self.assertNotIn("sk-super-secret-value-do-not-print", out)

    def test_dry_run_routes_json_forwarded_by_name_only(self):
        routes_json = json.dumps(
            {
                "gpt-4o-mini-tts": {
                    "provider": "azure",
                    "endpoint": "https://secret-inline.openai.azure.com/",
                    "api_key": "sk-inline-secret",
                }
            }
        )
        res = self._run(
            "start",
            "--dry-run",
            "--mock",
            env={"SENTINEL_ROUTES_JSON": routes_json},
        )
        self.assertEqual(res.returncode, 0, msg=res.stderr)
        self.assertIn("-e SENTINEL_ROUTES_JSON", res.stdout)
        self.assertNotIn("secret-inline", res.stdout)
        self.assertNotIn("sk-inline-secret", res.stdout)

    def test_dry_run_multi_tenant_and_global_caps(self):
        res = self._run(
            "start",
            "--dry-run",
            "--foreground",
            "--multi-tenant",
            "--daily-budget", "2.00",
            "--max-daily-budget", "5.00",
            "--max-session-budget", "5.00",
            "--mock",
        )
        self.assertEqual(res.returncode, 0, msg=res.stderr)
        out = res.stdout
        self.assertNotIn(" -d ", out)
        self.assertIn("SENTINEL_MULTI_TENANT=true", out)
        self.assertIn("SENTINEL_DAILY_BUDGET_USD=2.00", out)
        self.assertIn("SENTINEL_MAX_DAILY_BUDGET_USD=5.00", out)
        self.assertIn("SENTINEL_MAX_SESSION_BUDGET_USD=5.00", out)

        # Whitespace-padded SENTINEL_MULTI_TENANT env var trims cleanly
        res_ws = self._run("start", "--dry-run", "--mock", env={"SENTINEL_MULTI_TENANT": "  true  "})
        self.assertEqual(res_ws.returncode, 0, msg=res_ws.stderr)
        self.assertIn("SENTINEL_MULTI_TENANT=true", res_ws.stdout)

    def test_dry_run_token_passthrough(self):
        res = self._run(
            "token",
            "create",
            "app-demo",
            "--daily", "3.00",
            "--name", "nonexistent-sentinel-dryrun",
            "--volume", "demo_vol",
            "--dry-run",
            env={"SENTINEL_DAILY_BUDGET_USD": "2.00", "SENTINEL_MAX_DAILY_BUDGET_USD": "5.00"},
        )
        self.assertEqual(res.returncode, 0, msg=res.stderr)
        out = res.stdout
        self.assertIn("SENTINEL_DAILY_BUDGET_USD=2.00", out)
        self.assertIn("SENTINEL_MAX_DAILY_BUDGET_USD=5.00", out)
        self.assertIn("-v demo_vol:/data", out)
        self.assertIn("ai-sentinel:latest token create app-demo --daily 3.00", out)

    def test_dotenv_autoload_precedence_enc_file_and_secret_redaction(self):
        import tempfile
        repo_root = Path(__file__).resolve().parent.parent
        self.assertTrue((repo_root / ".env.template").is_file())
        ign = subprocess.run(["git", "-C", str(repo_root), "check-ignore", ".env"], capture_output=True, text=True)
        self.assertEqual(ign.returncode, 0, msg=".env must be gitignored")

        with tempfile.TemporaryDirectory() as td:
            env_path = Path(td) / ".env"
            enc_path = Path(td) / "oai_key.enc"
            enc_path.write_text("dummy-ciphertext", encoding="utf-8")
            env_path.write_text(
                "# Comment line\n"
                "SENTINEL_PORT=18088\n"
                "UPSTREAM_PROVIDER=azure\n"
                'UPSTREAM_ENDPOINT="https://example.openai.azure.com/"\n'
                f"SENTINEL_KEY_FILE={enc_path}\n"
                "SENTINEL_FERNET_KEY=super_secret_fernet_key_do_not_echo\n"
                "SENTINEL_SESSION_BUDGET_USD=10.00\n"
                "SENTINEL_DAILY_BUDGET_USD=60.00\n"
                "SENTINEL_RATE_LIMIT_RPM=100\n",
                encoding="utf-8",
            )
            # 1) .env values load cleanly, Fernet key forwarded by name only (never printed in dry-run)
            res = self._run("replace", "--env-file", str(env_path), "--dry-run")
            self.assertEqual(res.returncode, 0, msg=res.stderr)
            out = res.stdout
            self.assertIn("-p 127.0.0.1:18088:8088", out)
            self.assertIn("UPSTREAM_PROVIDER=azure", out)
            self.assertIn("UPSTREAM_ENDPOINT=https://example.openai.azure.com/", out)
            self.assertIn(f"-v {enc_path}:/keys/oai_key.enc:ro", out)
            self.assertIn("-e SENTINEL_FERNET_KEY", out)
            self.assertNotIn("super_secret_fernet_key_do_not_echo", out)
            self.assertIn("SENTINEL_SESSION_BUDGET_USD=10.00", out)
            self.assertIn("SENTINEL_DAILY_BUDGET_USD=60.00", out)
            self.assertIn("SENTINEL_RATE_LIMIT_RPM=100", out)

            # 2) Shell env overrides .env, and CLI flags override shell env
            res2 = self._run(
                "replace",
                "--env-file", str(env_path),
                "--session-budget", "25.00",
                "--dry-run",
                env={"SENTINEL_DAILY_BUDGET_USD": "99.00"},
            )
            self.assertEqual(res2.returncode, 0, msg=res2.stderr)
            self.assertIn("SENTINEL_SESSION_BUDGET_USD=25.00", res2.stdout)
            self.assertIn("SENTINEL_DAILY_BUDGET_USD=99.00", res2.stdout)

    def test_live_podman_replace_status_and_stop_e2e(self):
        name = "test-ai-sentinel-start-cli"
        port = "28089"
        vol = "test_ai_sentinel_start_cli_data"
        try:
            res = self._run("replace", "--build", "--mock", "--name", name, "--port", port, "--volume", vol)
            self.assertEqual(res.returncode, 0, msg=f"stdout:\n{res.stdout}\nstderr:\n{res.stderr}")

            status = self._run("status", "--name", name, "--port", port)
            self.assertEqual(status.returncode, 0, msg=status.stdout + status.stderr)
            self.assertIn("healthy", status.stdout)

            # Live HTTP embedding verification on the container launched by start.sh
            req = urllib.request.Request(
                f"http://127.0.0.1:{port}/v1/embeddings",
                data=json.dumps({"input": ["start.sh e2e"]}).encode(),
                headers={"Content-Type": "application/json"},
            )
            with urllib.request.urlopen(req, timeout=5) as resp:
                self.assertEqual(resp.status, 200)
                data = json.loads(resp.read().decode())
                self.assertEqual(len(data["data"][0]["embedding"]), 3072)

            # Live running-container `./start.sh token` exec branch verification
            tok_create = self._run("token", "create", "start-cli-e2e-app", "--json", "--name", name, "--volume", vol)
            self.assertEqual(tok_create.returncode, 0, msg=tok_create.stderr)
            created_tok = json.loads(tok_create.stdout)
            self.assertTrue(created_tok["token"].startswith("sk-snt-"))

            tok_list = self._run("token", "list", "--json", "--name", name, "--volume", vol)
            self.assertEqual(tok_list.returncode, 0, msg=tok_list.stderr)
            labels = [t["label"] for t in json.loads(tok_list.stdout)]
            self.assertIn("start-cli-e2e-app", labels)

            tok_rev = self._run("token", "revoke", "start-cli-e2e-app", "--json", "--name", name, "--volume", vol)
            self.assertEqual(tok_rev.returncode, 0, msg=tok_rev.stderr)
            self.assertFalse(json.loads(tok_rev.stdout)["enabled"])

            stop = self._run("stop", "--name", name)
            self.assertEqual(stop.returncode, 0, msg=stop.stdout + stop.stderr)
        finally:
            self._run("stop", "--name", name)
            subprocess.run(["podman", "volume", "rm", "-f", vol], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)


if __name__ == "__main__":
    unittest.main()
