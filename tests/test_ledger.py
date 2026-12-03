import os
import tempfile
import unittest
from ai_sentinel.ledger import CostLedger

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

if __name__ == '__main__':
    unittest.main()
