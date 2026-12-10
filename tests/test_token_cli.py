import json
import os
import shutil
import subprocess
import sys
import unittest
import uuid
from pathlib import Path

WORKTREE_ROOT = Path(__file__).resolve().parent.parent


class TestTokenCLI(unittest.TestCase):
    def setUp(self):
        self.tmp_root = WORKTREE_ROOT / ".tmp" / f"token-cli-{uuid.uuid4().hex[:8]}"
        self.tmp_root.mkdir(parents=True, exist_ok=True)

    def tearDown(self):
        shutil.rmtree(self.tmp_root, ignore_errors=True)

    def _run_cli(self, *args, env=None):
        run_env = os.environ.copy()
        run_env["PYTHONPATH"] = str(WORKTREE_ROOT / "src")
        run_env["SENTINEL_DATA_DIR"] = str(self.tmp_root)
        if env:
            run_env.update(env)
        return subprocess.run(
            [sys.executable, "-m", "ai_sentinel", "token", *args],
            cwd=str(WORKTREE_ROOT),
            capture_output=True,
            text=True,
            env=run_env,
        )

    def test_create_list_set_and_revoke_lifecycle_json_and_text(self):
        # Create shared token (--json)
        res_create = self._run_cli("create", "app-shared", "--json")
        self.assertEqual(res_create.returncode, 0, msg=res_create.stderr)
        created = json.loads(res_create.stdout)
        raw_shared = created["token"]
        self.assertTrue(raw_shared.startswith("sk-snt-"))
        self.assertEqual(created["scope"], "shared")
        self.assertIsNone(created["daily_budget_usd"])

        # Create custom-capped token larger than daily ceiling -> succeeds + emits stderr warning
        res_custom = self._run_cli(
            "create", "app-custom", "--daily", "5.00", "--json",
            env={"SENTINEL_DAILY_BUDGET_USD": "2.00", "SENTINEL_MAX_DAILY_BUDGET_USD": "2.00"},
        )
        self.assertEqual(res_custom.returncode, 0, msg=res_custom.stderr)
        custom = json.loads(res_custom.stdout)
        self.assertEqual(custom["scope"], "custom")
        self.assertEqual(custom["daily_budget_usd"], 5.00)
        self.assertIn("--max-daily-budget", res_custom.stderr)

        # Duplicate label fails cleanly
        res_dup = self._run_cli("create", "app-shared")
        self.assertNotEqual(res_dup.returncode, 0)
        self.assertIn("already exists", res_dup.stderr)

        # List (text & JSON) never exposes raw tokens or hashes
        res_list_json = self._run_cli("list", "--json")
        self.assertEqual(res_list_json.returncode, 0, msg=res_list_json.stderr)
        items = json.loads(res_list_json.stdout)
        self.assertEqual(len(items), 2)
        self.assertNotIn(raw_shared, res_list_json.stdout)
        self.assertNotIn("token_hash", res_list_json.stdout)

        res_list_txt = self._run_cli("list")
        self.assertEqual(res_list_txt.returncode, 0, msg=res_list_txt.stderr)
        self.assertIn("app-shared", res_list_txt.stdout)
        self.assertIn("app-custom", res_list_txt.stdout)
        self.assertNotIn(raw_shared, res_list_txt.stdout)

        # Set updates caps and resets back to shared pool
        res_set = self._run_cli("set", "app-shared", "--daily", "3.50", "--session", "1.25", "--json")
        self.assertEqual(res_set.returncode, 0, msg=res_set.stderr)
        updated = json.loads(res_set.stdout)
        self.assertEqual(updated["scope"], "custom")
        self.assertEqual(updated["daily_budget_usd"], 3.50)
        self.assertEqual(updated["session_budget_usd"], 1.25)

        res_reset = self._run_cli("set", "app-shared", "--daily", "shared", "--session", "shared", "--json")
        self.assertEqual(res_reset.returncode, 0, msg=res_reset.stderr)
        reset = json.loads(res_reset.stdout)
        self.assertEqual(reset["scope"], "shared")
        self.assertIsNone(reset["daily_budget_usd"])
        self.assertIsNone(reset["session_budget_usd"])

        # Revoke disables token; revoking unknown label exits non-zero
        res_rev = self._run_cli("revoke", "app-shared", "--json")
        self.assertEqual(res_rev.returncode, 0, msg=res_rev.stderr)
        revoked = json.loads(res_rev.stdout)
        self.assertFalse(revoked["enabled"])

        res_missing = self._run_cli("revoke", "does-not-exist")
        self.assertNotEqual(res_missing.returncode, 0)
        self.assertIn("not found", res_missing.stderr)


if __name__ == "__main__":
    unittest.main()
