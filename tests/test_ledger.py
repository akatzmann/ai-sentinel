import io
import json
import os
import shutil
import sqlite3
import tempfile
import unittest
import uuid
from pathlib import Path
from unittest.mock import patch
from ai_sentinel.ledger import CostLedger, resolve_model_pricing

class TestCostLedger(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.db_path = os.path.join(self.temp_dir.name, "test_ledger.sqlite")
        self.ledger = CostLedger(
            db_path=self.db_path,
            session_budget_usd=0.05,
            daily_budget_usd=0.20,
            max_rpm=60
        )

    def tearDown(self):
        self.ledger.close()
        self.temp_dir.cleanup()

    def test_schema_initialization(self):
        self.assertTrue(os.path.exists(self.db_path))
        overview = self.ledger.get_budget_overview()
        self.assertEqual(overview["session_spend_usd"], 0.0)
        self.assertEqual(overview["daily_spend_usd"], 0.0)
        self.assertEqual(overview["session_budget_usd"], 0.05)

    def test_record_transaction_and_cost_calculation(self):
        # 10,000 prompt tokens and 10,000 completion tokens on gpt-4o-mini
        # Cost: (10,000 * 0.15 / 1M) + (10,000 * 0.60 / 1M) = 0.0015 + 0.0060 = 0.0075 USD
        self.ledger.record(
            model="gpt-4o-mini",
            prompt_tokens=10000,
            completion_tokens=10000,
            is_mock=False
        )

        overview = self.ledger.get_budget_overview()
        self.assertAlmostEqual(overview["session_spend_usd"], 0.0075, places=5)
        self.assertAlmostEqual(overview["daily_spend_usd"], 0.0075, places=5)
        self.assertEqual(overview["total_transactions"], 1)

    def test_mock_transactions_have_zero_cost(self):
        self.ledger.record(
            model="gpt-4o-mini",
            prompt_tokens=10000,
            completion_tokens=10000,
            is_mock=True
        )
        overview = self.ledger.get_budget_overview()
        self.assertEqual(overview["session_spend_usd"], 0.0)
        self.assertEqual(overview["daily_spend_usd"], 0.0)
        self.assertEqual(overview["mock_transactions"], 1)

    def test_budget_allowance_enforcement(self):
        allowed, reason = self.ledger.check_allowance("gpt-4o-mini")
        self.assertTrue(allowed)

        # Force record large spend exceeding session budget ($0.05)
        # 100,000 completion tokens on gpt-4o-mini = 100k * 0.60 / 1M = 0.06 USD
        self.ledger.record(
            model="gpt-4o-mini",
            prompt_tokens=0,
            completion_tokens=100000,
            is_mock=False
        )

        allowed, reason = self.ledger.check_allowance("gpt-4o-mini")
        self.assertFalse(allowed)
        self.assertIn("Session budget", reason)

    def test_rate_limiting_enforcement(self):
        # Create ledger with low RPM = 2
        low_rpm_ledger = CostLedger(
            db_path=os.path.join(self.temp_dir.name, "rpm_ledger.sqlite"),
            max_rpm=2
        )
        try:
            self.assertTrue(low_rpm_ledger.check_allowance("gpt-4o-mini")[0])
            low_rpm_ledger.record("gpt-4o-mini", 10, 10, is_mock=False)
            self.assertTrue(low_rpm_ledger.check_allowance("gpt-4o-mini")[0])
            low_rpm_ledger.record("gpt-4o-mini", 10, 10, is_mock=False)

            # 3rd request in same second should exceed rate limit of 2 RPM
            allowed, reason = low_rpm_ledger.check_allowance("gpt-4o-mini")
            self.assertFalse(allowed)
            self.assertIn("Rate limit", reason)
        finally:
            low_rpm_ledger.close()

    def test_embedding_model_pricing(self):
        # 100,000 prompt tokens on text-embedding-3-large ($0.13 / 1M) = $0.013
        cost_large = self.ledger.record(
            model="text-embedding-3-large",
            prompt_tokens=100_000,
            completion_tokens=0,
            is_mock=False,
        )
        self.assertAlmostEqual(cost_large, 0.013, places=6)

        # 100,000 prompt tokens on text-embedding-3-small ($0.02 / 1M) = $0.002
        cost_small = self.ledger.record(
            model="text-embedding-3-small",
            prompt_tokens=100_000,
            completion_tokens=0,
            is_mock=False,
        )
        self.assertAlmostEqual(cost_small, 0.002, places=6)

    def test_mock_calls_do_not_consume_live_rpm_window(self):
        low_rpm_ledger = CostLedger(
            db_path=os.path.join(self.temp_dir.name, "mock_rpm_ledger.sqlite"),
            max_rpm=2,
        )
        try:
            for _ in range(5):
                low_rpm_ledger.record("text-embedding-3-large", 25, 0, is_mock=True)
            allowed, reason = low_rpm_ledger.check_allowance("text-embedding-3-large")
            self.assertTrue(allowed, msg=f"Mock calls should not block live RPM: {reason}")
            overview = low_rpm_ledger.get_budget_overview()
            self.assertEqual(overview["mock_transactions"], 5)
            self.assertEqual(overview["session_spend_usd"], 0.0)
        finally:
            low_rpm_ledger.close()

    def test_current_model_pricing_rates(self):
        # Verify updated OpenAI/Azure Global Standard rates (1M prompt + 1M completion)
        expected = {
            "gpt-6.2-sol": 2.00 + 10.00,
            "gpt-6.1-sol": 2.00 + 10.00,
            "gpt-6.1-terra": 1.00 + 5.00,
            "gpt-6-luna": 0.10 + 0.50,
            "gpt-5.6-sol": 5.00 + 30.00,
            "gpt-5.6-terra": 2.00 + 12.00,
            "gpt-5.6-luna": 0.20 + 1.20,
            "gpt-5.6": 5.00 + 30.00,
            "gpt-5.4": 2.50 + 15.00,
            "gpt-5.4-mini": 0.75 + 4.50,
            "gpt-5.4-nano": 0.20 + 1.25,
            "gpt-5-mini": 0.25 + 2.00,
            "gpt-5-nano": 0.05 + 0.40,
            "gpt-4.1-mini": 0.40 + 1.60,
        }
        for model, expected_cost in expected.items():
            cost = self.ledger.calculate_cost(model, 1_000_000, 1_000_000, is_mock=False)
            self.assertAlmostEqual(cost, expected_cost, places=6, msg=f"Unexpected cost for {model}")

    def test_longest_boundary_prefix_and_provider_strip_resolution(self):
        # Versioned snapshot must match gpt-5.4-nano, NOT gpt-5.4
        nano_rates, used_default = resolve_model_pricing("gpt-5.4-nano-2026-08-01")
        self.assertFalse(used_default)
        self.assertEqual(nano_rates["prompt"], 0.20)
        self.assertEqual(nano_rates["completion"], 1.25)

        # GPT-5.6 variants must match exact tier (not gpt-5.6 or default)
        sol56_rates, used_default = resolve_model_pricing("gpt-5.6-sol-2026-09-01")
        self.assertFalse(used_default)
        self.assertEqual(sol56_rates["prompt"], 5.00)
        self.assertEqual(sol56_rates["cached_prompt"], 0.50)
        self.assertEqual(sol56_rates["completion"], 30.00)

        luna56_rates, used_default = resolve_model_pricing("gpt-5.6-luna-2026-09-01")
        self.assertFalse(used_default)
        self.assertEqual(luna56_rates["prompt"], 0.20)
        self.assertEqual(luna56_rates["completion"], 1.20)

        # GPT-6.1 Terra must match gpt-6.1-terra, NOT gpt-6.1
        terra61_rates, used_default = resolve_model_pricing("gpt-6.1-terra-2026-11-01")
        self.assertFalse(used_default)
        self.assertEqual(terra61_rates["prompt"], 1.00)
        self.assertEqual(terra61_rates["cached_prompt"], 0.05)
        self.assertEqual(terra61_rates["completion"], 5.00)

        # Provider prefix stripped (e.g., openai/gpt-6.1-sol)
        sol_rates, used_default = resolve_model_pricing("openai/gpt-6.1-sol")
        self.assertFalse(used_default)
        self.assertEqual(sol_rates["prompt"], 2.00)
        self.assertEqual(sol_rates["completion"], 10.00)

        # Azure/date suffix with colon or underscore boundary
        mini_rates, used_default = resolve_model_pricing("gpt-4.1-mini:2025-04-14")
        self.assertFalse(used_default)
        self.assertEqual(mini_rates["prompt"], 0.40)

    def test_unknown_model_uses_conservative_default_and_warns_once(self):
        stderr_buf = io.StringIO()
        with patch("sys.stderr", stderr_buf):
            cost1 = self.ledger.calculate_cost("unknown-frontier-model", 1_000_000, 1_000_000, is_mock=False)
            cost2 = self.ledger.calculate_cost("unknown-frontier-model", 1_000_000, 1_000_000, is_mock=False)
        # Conservative fail-closed default: $5.00 prompt + $30.00 completion
        self.assertAlmostEqual(cost1, 35.00, places=6)
        self.assertAlmostEqual(cost2, 35.00, places=6)
        self.assertEqual(stderr_buf.getvalue().count("unknown-frontier-model"), 1)

    def test_cached_prompt_tokens_discount_and_clamping(self):
        # gpt-5.4-nano: prompt $0.20/1M, cached_prompt $0.02/1M, completion $1.25/1M
        # 100k prompt (80k cached, 20k uncached) + 10k completion:
        # (20k * 0.20 + 80k * 0.02 + 10k * 1.25) / 1M = (0.004 + 0.0016 + 0.0125) = 0.0181
        cost = self.ledger.calculate_cost(
            model="gpt-5.4-nano",
            prompt_tokens=100_000,
            completion_tokens=10_000,
            is_mock=False,
            cached_tokens=80_000,
        )
        self.assertAlmostEqual(cost, 0.0181, places=6)

        # Clamping when cached_tokens exceeds prompt_tokens
        clamped = self.ledger.calculate_cost(
            model="gpt-5.4-nano",
            prompt_tokens=100_000,
            completion_tokens=0,
            is_mock=False,
            cached_tokens=250_000,
        )
        self.assertAlmostEqual(clamped, 0.002, places=6)

    def test_env_pricing_json_override(self):
        override = json.dumps({
            "gpt-6.1-sol": {"prompt": 2.40, "cached_prompt": 0.12, "completion": 12.00},
            "custom-eu-model": {"prompt": 1.00, "completion": 4.00},
        })
        with patch.dict(os.environ, {"SENTINEL_MODEL_PRICING_JSON": override}):
            override_ledger = CostLedger(
                db_path=os.path.join(self.temp_dir.name, "override_ledger.sqlite"),
            )
            try:
                # 500k prompt (200k cached) + 100k completion on overridden gpt-6.1-sol:
                # (300k * 2.40 + 200k * 0.12 + 100k * 12.00) / 1M = 0.72 + 0.024 + 1.20 = 1.944
                sol_cost = override_ledger.calculate_cost(
                    "gpt-6.1-sol", 500_000, 100_000, is_mock=False, cached_tokens=200_000
                )
                self.assertAlmostEqual(sol_cost, 1.944, places=6)

                # Custom model without explicit cached_prompt defaults cached rate to prompt rate
                custom_cost = override_ledger.calculate_cost(
                    "custom-eu-model", 100_000, 50_000, is_mock=False, cached_tokens=50_000
                )
                self.assertAlmostEqual(custom_cost, 0.30, places=6)
            finally:
                override_ledger.close()


class TestTokenStoreAndMigration(unittest.TestCase):
    def setUp(self):
        self.tmp_root = Path(__file__).resolve().parent.parent / ".tmp" / f"ledger-{uuid.uuid4().hex[:8]}"
        self.tmp_root.mkdir(parents=True, exist_ok=True)
        self.db_path = str(self.tmp_root / "tokens_ledger.sqlite")

    def tearDown(self):
        shutil.rmtree(self.tmp_root, ignore_errors=True)

    def test_legacy_db_migration_preserves_rows_and_is_idempotent(self):
        # Create pre-migration legacy schema without tokens table or token_id/budget_scope columns
        with sqlite3.connect(self.db_path) as conn:
            conn.execute("""
                CREATE TABLE transactions (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    timestamp REAL NOT NULL,
                    model TEXT NOT NULL,
                    prompt_tokens INTEGER NOT NULL,
                    completion_tokens INTEGER NOT NULL,
                    total_tokens INTEGER NOT NULL,
                    cost_usd REAL NOT NULL,
                    is_mock INTEGER NOT NULL
                );
            """)
            conn.execute(
                "INSERT INTO transactions (timestamp, model, prompt_tokens, completion_tokens, total_tokens, cost_usd, is_mock) "
                "VALUES (1700000000.0, 'gpt-4o-mini', 100, 50, 150, 0.0005, 0);"
            )
            conn.commit()

        # Open ledger twice to assert migration idempotence invariant
        ledger1 = CostLedger(db_path=self.db_path)
        ledger1.close()
        ledger2 = CostLedger(db_path=self.db_path)
        try:
            with sqlite3.connect(self.db_path) as conn:
                cols = {row[1] for row in conn.execute("PRAGMA table_info(transactions);").fetchall()}
                self.assertIn("token_id", cols)
                self.assertIn("budget_scope", cols)
                row = conn.execute("SELECT model, cost_usd, token_id, budget_scope FROM transactions;").fetchone()
                self.assertEqual(row, ("gpt-4o-mini", 0.0005, None, "shared"))
                tables = {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table';").fetchall()}
                self.assertIn("tokens", tables)
        finally:
            ledger2.close()

    def test_create_authenticate_list_update_and_revoke_token(self):
        ledger = CostLedger(db_path=self.db_path)
        try:
            created = ledger.create_token("app-alpha")
            raw_token = created["token"]
            self.assertTrue(raw_token.startswith("sk-snt-"))
            self.assertEqual(created["label"], "app-alpha")
            self.assertEqual(created["scope"], "shared")
            self.assertIsNone(created["daily_budget_usd"])
            self.assertIsNone(created["session_budget_usd"])
            self.assertTrue(created["enabled"])

            # Verify plaintext token is NEVER stored in SQLite
            with sqlite3.connect(self.db_path) as conn:
                stored_row = conn.execute("SELECT token_hash, token_prefix FROM tokens WHERE label = ?;", ("app-alpha",)).fetchone()
                self.assertIsNotNone(stored_row)
                self.assertNotEqual(stored_row[0], raw_token)
                self.assertNotIn(raw_token, stored_row[0])
                self.assertNotIn(raw_token, stored_row[1])
                self.assertEqual(len(stored_row[0]), 64)

            # Authenticate valid and invalid tokens
            authed = ledger.authenticate_token(raw_token)
            self.assertIsNotNone(authed)
            self.assertEqual(authed["label"], "app-alpha")
            self.assertEqual(authed["scope"], "shared")
            self.assertIsNone(ledger.authenticate_token("sk-snt-wrong-token"))
            self.assertIsNone(ledger.authenticate_token(""))

            # Duplicate label rejected
            with self.assertRaises(ValueError):
                ledger.create_token("app-alpha")

            # Negative budget rejected
            with self.assertRaises(ValueError):
                ledger.create_token("bad-cap", daily_budget_usd=-1.0)

            # Update to custom-capped, then reset back to shared
            updated = ledger.update_token("app-alpha", daily_budget_usd=5.00, session_budget_usd=2.50)
            self.assertEqual(updated["scope"], "custom")
            self.assertEqual(updated["daily_budget_usd"], 5.00)
            self.assertEqual(updated["session_budget_usd"], 2.50)

            listed = ledger.list_tokens()
            self.assertEqual(len(listed), 1)
            self.assertNotIn("token", listed[0])
            self.assertNotIn("token_hash", listed[0])
            self.assertEqual(listed[0]["scope"], "custom")

            reset = ledger.update_token("app-alpha", clear_daily=True, clear_session=True)
            self.assertEqual(reset["scope"], "shared")
            self.assertIsNone(reset["daily_budget_usd"])
            self.assertIsNone(reset["session_budget_usd"])

            # Revoke disables authentication while keeping row for audit
            revoked = ledger.revoke_token("app-alpha")
            self.assertFalse(revoked["enabled"])
            self.assertIsNone(ledger.authenticate_token(raw_token))
            self.assertEqual(len(ledger.list_tokens()), 1)
        finally:
            ledger.close()


class TestMultiTenantThreeGateBudget(unittest.TestCase):
    def setUp(self):
        self.tmp_root = Path(__file__).resolve().parent.parent / ".tmp" / f"mt-ledger-{uuid.uuid4().hex[:8]}"
        self.tmp_root.mkdir(parents=True, exist_ok=True)
        self.db_path = str(self.tmp_root / "mt_ledger.sqlite")

    def tearDown(self):
        shutil.rmtree(self.tmp_root, ignore_errors=True)

    def _spend(self, ledger: CostLedger, usd_amount: float, token_record=None) -> None:
        """Records exact USD spend using gpt-4o ($10/1M completion => 100k tokens = $1.00)."""
        completion_tokens = int(round(usd_amount * 100_000))
        ledger.record(
            model="gpt-4o",
            prompt_tokens=0,
            completion_tokens=completion_tokens,
            is_mock=False,
            token_record=token_record,
        )

    def test_shared_pool_custom_exemption_and_global_ceiling_example(self):
        # Example: Shared pool = $2.00/day & session; T1..T3 shared; T4 custom $5.00/day; Global max = $5.00
        ledger = CostLedger(
            db_path=self.db_path,
            session_budget_usd=2.00,
            daily_budget_usd=2.00,
            max_daily_budget_usd=5.00,
            multi_tenant=True,
            max_rpm=100,
        )
        try:
            t1 = ledger.create_token("t1")
            t2 = ledger.create_token("t2")
            t3 = ledger.create_token("t3")
            t4 = ledger.create_token("t4", daily_budget_usd=5.00)

            # T1 + T2 exhaust $2.00 shared pool
            self._spend(ledger, 1.20, token_record=t1)
            self._spend(ledger, 0.80, token_record=t2)

            # T3 (shared) is now blocked by shared pool cap
            allowed, reason = ledger.check_allowance("gpt-4o", estimated_tokens=1500, token_record=t3)
            self.assertFalse(allowed)
            self.assertIn("Shared", reason)

            # T4 (custom $5.00) is exempt from shared pool and still allowed up to remaining $3.00 global
            allowed, reason = ledger.check_allowance("gpt-4o", estimated_tokens=1500, token_record=t4)
            self.assertTrue(allowed, msg=reason)

            # T4 spends $2.95 (total global = $4.95); still allowed tiny call, then hits $5.00 ceiling
            self._spend(ledger, 2.95, token_record=t4)
            self._spend(ledger, 0.05, token_record=t4)

            allowed, reason = ledger.check_allowance("gpt-4o", estimated_tokens=1500, token_record=t4)
            self.assertFalse(allowed)
            self.assertIn("Global daily", reason)

            # Budget overview preserves legacy keys + adds multi-tenant & caller-scoped token view
            overview = ledger.get_budget_overview(token_record=t4)
            self.assertTrue(overview["multi_tenant"])
            self.assertEqual(overview["max_daily_budget_usd"], 5.00)
            self.assertAlmostEqual(overview["shared_daily_spend_usd"], 2.00, places=4)
            self.assertAlmostEqual(overview["daily_spend_usd"], 5.00, places=4)
            self.assertEqual(overview["token"]["label"], "t4")
            self.assertEqual(overview["token"]["scope"], "custom")
            self.assertAlmostEqual(overview["token"]["daily_spend_usd"], 3.00, places=4)
            self.assertEqual(overview["token"]["daily_remaining_usd"], 0.0)
            self.assertNotIn("token_hash", json.dumps(overview))
        finally:
            ledger.close()

    def test_custom_token_spend_cuts_off_shared_tokens_at_global_ceiling(self):
        ledger = CostLedger(
            db_path=self.db_path,
            session_budget_usd=2.00,
            daily_budget_usd=2.00,
            max_daily_budget_usd=5.00,
            multi_tenant=True,
            max_rpm=100,
        )
        try:
            t1 = ledger.create_token("t1")
            t4 = ledger.create_token("t4", daily_budget_usd=5.00)

            # T4 spends $4.00 -> only $1.00 left globally even though shared pool is $0/$2
            self._spend(ledger, 4.00, token_record=t4)
            self.assertTrue(ledger.check_allowance("gpt-4o", estimated_tokens=1500, token_record=t1)[0])

            # T1 spends $1.00 -> global ceiling hit ($5.00), T1 now blocked
            self._spend(ledger, 1.00, token_record=t1)
            allowed, reason = ledger.check_allowance("gpt-4o", estimated_tokens=1500, token_record=t1)
            self.assertFalse(allowed)
            self.assertIn("Global daily", reason)
        finally:
            ledger.close()

    def test_global_ceiling_defaults_fail_closed_to_daily_budget(self):
        ledger = CostLedger(
            db_path=self.db_path,
            session_budget_usd=2.00,
            daily_budget_usd=2.00,
            multi_tenant=True,
            max_rpm=100,
        )
        try:
            self.assertEqual(ledger.max_daily_budget_usd, 2.00)
            t4 = ledger.create_token("t4", daily_budget_usd=5.00)
            self._spend(ledger, 2.00, token_record=t4)
            allowed, reason = ledger.check_allowance("gpt-4o", estimated_tokens=1500, token_record=t4)
            self.assertFalse(allowed)
            self.assertIn("Global daily", reason)
        finally:
            ledger.close()

    def test_per_token_cap_and_optional_global_session_cap(self):
        ledger = CostLedger(
            db_path=self.db_path,
            session_budget_usd=2.00,
            daily_budget_usd=2.00,
            max_daily_budget_usd=10.00,
            max_session_budget_usd=3.00,
            multi_tenant=True,
            max_rpm=100,
        )
        try:
            t_small = ledger.create_token("t-small", daily_budget_usd=1.00, session_budget_usd=0.50)
            t_big = ledger.create_token("t-big", daily_budget_usd=8.00)

            self._spend(ledger, 0.50, token_record=t_small)
            allowed, reason = ledger.check_allowance("gpt-4o", estimated_tokens=1500, token_record=t_small)
            self.assertFalse(allowed)
            self.assertIn("Token session", reason)

            # Global session cap ($3.00) cuts off t_big after $2.50 more ($3.00 total)
            self._spend(ledger, 2.50, token_record=t_big)
            allowed, reason = ledger.check_allowance("gpt-4o", estimated_tokens=1500, token_record=t_big)
            self.assertFalse(allowed)
            self.assertIn("Global session", reason)
        finally:
            ledger.close()

    def test_immutable_budget_scope_and_conservation_invariant(self):
        ledger = CostLedger(
            db_path=self.db_path,
            session_budget_usd=2.00,
            daily_budget_usd=2.00,
            max_daily_budget_usd=5.00,
            multi_tenant=True,
            max_rpm=100,
        )
        try:
            t1 = ledger.create_token("t1")
            t4 = ledger.create_token("t4", daily_budget_usd=5.00)

            # T4 records $2.50 while custom-capped, then is switched back to shared pool
            self._spend(ledger, 2.50, token_record=t4)
            t4_shared = ledger.update_token("t4", clear_daily=True, clear_session=True)
            self.assertEqual(t4_shared["scope"], "shared")

            # Shared pool spend MUST still be $0.00 (prior custom spend stays immutable in custom bucket)
            self.assertAlmostEqual(ledger.get_shared_daily_spend(), 0.0, places=6)
            self.assertTrue(ledger.check_allowance("gpt-4o", estimated_tokens=1500, token_record=t1)[0])

            # Now T4 (as shared) spends $0.50 and T1 spends $0.25 -> shared=$0.75, custom=$2.50, total=$3.25
            self._spend(ledger, 0.50, token_record=t4_shared)
            self._spend(ledger, 0.25, token_record=t1)
            shared_24h = ledger.get_shared_daily_spend()
            total_24h = ledger.get_daily_spend()
            self.assertAlmostEqual(shared_24h, 0.75, places=6)
            self.assertAlmostEqual(total_24h, 3.25, places=6)

            # Metrics overview includes per-token breakdown without leaking hashes
            metrics = ledger.get_metrics_overview()
            self.assertIn("tokens", metrics)
            by_label = {item["label"]: item for item in metrics["tokens"]}
            self.assertAlmostEqual(by_label["t4"]["cost_usd"], 3.00, places=5)
            self.assertAlmostEqual(by_label["t1"]["cost_usd"], 0.25, places=5)
            self.assertNotIn("token_hash", json.dumps(metrics))
        finally:
            ledger.close()

    def test_explicit_constructor_args_override_env_and_validate_inputs(self):
        with patch.dict(
            os.environ,
            {
                "SENTINEL_SESSION_BUDGET_USD": "0.10",
                "SENTINEL_DAILY_BUDGET_USD": "1.00",
                "SENTINEL_RATE_LIMIT_RPM": "5",
            },
        ):
            ledger = CostLedger(
                db_path=self.db_path,
                session_budget_usd=3.00,
                daily_budget_usd=7.00,
                max_rpm=120,
            )
            try:
                self.assertEqual(ledger.session_budget_usd, 3.00)
                self.assertEqual(ledger.daily_budget_usd, 7.00)
                self.assertEqual(ledger.max_daily_budget_usd, 7.00)
                self.assertEqual(ledger.max_rpm, 120)
            finally:
                ledger.close()

        # Empty env var falls back cleanly to defaults instead of crashing float("")
        with patch.dict(
            os.environ,
            {
                "SENTINEL_SESSION_BUDGET_USD": "   ",
                "SENTINEL_DAILY_BUDGET_USD": "",
                "SENTINEL_RATE_LIMIT_RPM": "",
            },
        ):
            ledger_empty = CostLedger(db_path=self.db_path)
            try:
                self.assertEqual(ledger_empty.session_budget_usd, 0.10)
                self.assertEqual(ledger_empty.daily_budget_usd, 1.00)
                self.assertEqual(ledger_empty.max_rpm, 30)
            finally:
                ledger_empty.close()

        # Negative budget or RPM rejected
        with self.assertRaises(ValueError):
            CostLedger(db_path=self.db_path, daily_budget_usd=-0.50)
        with self.assertRaises(ValueError):
            CostLedger(db_path=self.db_path, max_rpm=-1)


if __name__ == '__main__':
    unittest.main()
