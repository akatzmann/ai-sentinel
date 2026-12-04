import json
import os
import sys
import time
import sqlite3
import threading
from typing import Dict, Any, Optional, Tuple

# Default pricing per million tokens in USD (OpenAI / Azure Global Standard)
MODEL_PRICING: Dict[str, Dict[str, float]] = {
    # GPT-6 family
    "gpt-6.1-sol": {"prompt": 2.00, "cached_prompt": 0.10, "completion": 10.00},
    "gpt-6.1": {"prompt": 2.00, "cached_prompt": 0.10, "completion": 10.00},
    # GPT-5.4 family
    "gpt-5.4": {"prompt": 2.50, "cached_prompt": 0.25, "completion": 15.00},
    "gpt-5.4-mini": {"prompt": 0.75, "cached_prompt": 0.075, "completion": 4.50},
    "gpt-5.4-nano": {"prompt": 0.20, "cached_prompt": 0.02, "completion": 1.25},
    # GPT-5 family
    "gpt-5.2": {"prompt": 1.75, "cached_prompt": 0.175, "completion": 14.00},
    "gpt-5.1": {"prompt": 1.25, "cached_prompt": 0.125, "completion": 10.00},
    "gpt-5": {"prompt": 1.25, "cached_prompt": 0.125, "completion": 10.00},
    "gpt-5-mini": {"prompt": 0.25, "cached_prompt": 0.025, "completion": 2.00},
    "gpt-5-nano": {"prompt": 0.05, "cached_prompt": 0.005, "completion": 0.40},
    # GPT-4.1 family
    "gpt-4.1": {"prompt": 2.00, "cached_prompt": 0.50, "completion": 8.00},
    "gpt-4.1-mini": {"prompt": 0.40, "cached_prompt": 0.10, "completion": 1.60},
    "gpt-4.1-nano": {"prompt": 0.10, "cached_prompt": 0.025, "completion": 0.50},
    # GPT-4o / legacy family
    "gpt-4o": {"prompt": 2.50, "cached_prompt": 1.25, "completion": 10.00},
    "gpt-4o-mini": {"prompt": 0.15, "cached_prompt": 0.075, "completion": 0.60},
    "gpt-4-turbo": {"prompt": 10.00, "cached_prompt": 10.00, "completion": 30.00},
    # Embeddings
    "text-embedding-3-large": {"prompt": 0.13, "cached_prompt": 0.13, "completion": 0.0},
    "text-embedding-3-small": {"prompt": 0.02, "cached_prompt": 0.02, "completion": 0.0},
    "text-embedding-ada-002": {"prompt": 0.10, "cached_prompt": 0.10, "completion": 0.0},
    # Conservative fail-closed default for unrecognized models
    "default": {"prompt": 2.50, "cached_prompt": 2.50, "completion": 15.00},
}


def _load_pricing_overrides(raw_json: Optional[str]) -> Dict[str, Dict[str, float]]:
    """Parses optional SENTINEL_MODEL_PRICING_JSON overrides."""
    if not raw_json:
        return {}
    try:
        parsed = json.loads(raw_json)
    except Exception as exc:
        print(f"[ai-sentinel] Warning: ignoring invalid SENTINEL_MODEL_PRICING_JSON: {exc}", file=sys.stderr)
        return {}
    if not isinstance(parsed, dict):
        return {}
    overrides: Dict[str, Dict[str, float]] = {}
    for model_name, rates in parsed.items():
        if not isinstance(model_name, str) or not isinstance(rates, dict):
            continue
        if "prompt" not in rates or "completion" not in rates:
            continue
        try:
            prompt_rate = float(rates["prompt"])
            completion_rate = float(rates["completion"])
            cached_rate = float(rates.get("cached_prompt", prompt_rate))
        except (TypeError, ValueError):
            continue
        overrides[model_name.strip().lower()] = {
            "prompt": prompt_rate,
            "cached_prompt": cached_rate,
            "completion": completion_rate,
        }
    return overrides


def resolve_model_pricing(
    model: str,
    pricing_table: Optional[Dict[str, Dict[str, float]]] = None,
) -> Tuple[Dict[str, float], bool]:
    """Resolves pricing for a model via exact match, provider-stripped match, or longest boundary prefix.

    Returns (rates_dict, used_default_fallback).
    """
    table = pricing_table or MODEL_PRICING
    normalized = (model or "").strip().lower()
    candidates = [normalized]
    if "/" in normalized:
        candidates.append(normalized.rsplit("/", 1)[-1])

    for cand in candidates:
        if cand in table and cand != "default":
            return table[cand], False

    # Longest boundary prefix match (e.g., gpt-5.4-nano-2026-08-01 -> gpt-5.4-nano, not gpt-5.4)
    keys_by_len = sorted((k for k in table if k != "default"), key=len, reverse=True)
    for cand in candidates:
        for key in keys_by_len:
            if cand.startswith(f"{key}-") or cand.startswith(f"{key}:") or cand.startswith(f"{key}_"):
                return table[key], False

    return table.get("default", MODEL_PRICING["default"]), True

class CostLedger:
    """Persistent SQLite ledger tracking token metrics, spend limits, and rate limiting."""

    def __init__(
        self,
        db_path: str = "/data/sentinel_ledger.sqlite",
        session_budget_usd: float = 0.10,
        daily_budget_usd: float = 1.00,
        max_rpm: int = 30
    ):
        self.db_path = db_path
        self.session_budget_usd = float(os.getenv("SENTINEL_SESSION_BUDGET_USD", session_budget_usd))
        self.daily_budget_usd = float(os.getenv("SENTINEL_DAILY_BUDGET_USD", daily_budget_usd))
        self.max_rpm = int(os.getenv("SENTINEL_RATE_LIMIT_RPM", max_rpm))

        # Effective pricing table (defaults + optional SENTINEL_MODEL_PRICING_JSON override)
        self.pricing_table: Dict[str, Dict[str, float]] = dict(MODEL_PRICING)
        self.pricing_table.update(_load_pricing_overrides(os.getenv("SENTINEL_MODEL_PRICING_JSON")))
        self._warned_unknown_models: set[str] = set()

        # Session start timestamp and in-memory rate tracker
        self.session_start = time.time()
        self.request_timestamps: list[float] = []
        self.lock = threading.Lock()

        # Ensure directory exists
        db_dir = os.path.dirname(self.db_path)
        if db_dir and not os.path.exists(db_dir):
            os.makedirs(db_dir, exist_ok=True)

        self._init_db()

    def _get_connection(self) -> sqlite3.Connection:
        """Returns a connection with WAL mode enabled."""
        conn = sqlite3.connect(self.db_path, timeout=10.0)
        conn.execute("PRAGMA journal_mode=WAL;")
        return conn

    def _init_db(self) -> None:
        """Initializes database schema and indexes."""
        with self._get_connection() as conn:
            conn.execute("""
                CREATE TABLE IF NOT EXISTS transactions (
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
            conn.execute("CREATE INDEX IF NOT EXISTS idx_trans_time ON transactions(timestamp);")
            conn.commit()

    def close(self) -> None:
        """No persistent connection held; nothing to close explicitly."""
        pass

    def calculate_cost(
        self,
        model: str,
        prompt_tokens: int,
        completion_tokens: int,
        is_mock: bool,
        cached_tokens: int = 0,
    ) -> float:
        """Calculates USD cost based on token counts, cached prompt tokens, and model pricing."""
        if is_mock:
            return 0.0

        pricing, used_default = resolve_model_pricing(model, self.pricing_table)
        if used_default and model and model not in self._warned_unknown_models:
            self._warned_unknown_models.add(model)
            print(
                f"[ai-sentinel] Warning: unknown model '{model}'; using conservative default pricing "
                f"(${pricing['prompt']:.2f}/${pricing['completion']:.2f} per 1M tokens)",
                file=sys.stderr,
            )

        safe_prompt = max(0, int(prompt_tokens or 0))
        safe_cached = max(0, min(int(cached_tokens or 0), safe_prompt))
        uncached_prompt = safe_prompt - safe_cached
        safe_completion = max(0, int(completion_tokens or 0))
        cached_rate = pricing.get("cached_prompt", pricing["prompt"])

        cost = (
            (uncached_prompt * pricing["prompt"] / 1_000_000.0)
            + (safe_cached * cached_rate / 1_000_000.0)
            + (safe_completion * pricing["completion"] / 1_000_000.0)
        )
        return round(cost, 8)

    def record(
        self,
        model: str,
        prompt_tokens: int,
        completion_tokens: int,
        is_mock: bool = False,
        cached_tokens: int = 0,
    ) -> float:
        """Records a completed transaction in the ledger."""
        now = time.time()
        cost = self.calculate_cost(model, prompt_tokens, completion_tokens, is_mock, cached_tokens=cached_tokens)
        total_tokens = prompt_tokens + completion_tokens

        with self.lock:
            if not is_mock:
                self.request_timestamps.append(now)
            # Prune timestamps older than 60 seconds
            cutoff = now - 60.0
            self.request_timestamps = [t for t in self.request_timestamps if t >= cutoff]

            with self._get_connection() as conn:
                conn.execute(
                    """
                    INSERT INTO transactions 
                    (timestamp, model, prompt_tokens, completion_tokens, total_tokens, cost_usd, is_mock)
                    VALUES (?, ?, ?, ?, ?, ?, ?);
                """,
                    (now, model, prompt_tokens, completion_tokens, total_tokens, cost, 1 if is_mock else 0)
                )
                conn.commit()

        return cost

    def get_session_spend(self) -> float:
        """Returns total USD spend during the current server session."""
        with self._get_connection() as conn:
            cursor = conn.execute(
                "SELECT COALESCE(SUM(cost_usd), 0.0) FROM transactions WHERE timestamp >= ? AND is_mock = 0;",
                (self.session_start,)
            )
            return float(cursor.fetchone()[0])

    def get_daily_spend(self) -> float:
        """Returns total USD spend in the rolling 24-hour window."""
        cutoff_24h = time.time() - 86400.0
        with self._get_connection() as conn:
            cursor = conn.execute(
                "SELECT COALESCE(SUM(cost_usd), 0.0) FROM transactions WHERE timestamp >= ? AND is_mock = 0;",
                (cutoff_24h,)
            )
            return float(cursor.fetchone()[0])

    def check_allowance(self, model: str, estimated_tokens: int = 1500) -> Tuple[bool, str]:
        """Checks rate limit and budget caps before dispatching an upstream request."""
        now = time.time()

        with self.lock:
            # Check Rate Limit (RPM)
            cutoff = now - 60.0
            self.request_timestamps = [t for t in self.request_timestamps if t >= cutoff]
            if len(self.request_timestamps) >= self.max_rpm:
                return False, f"Rate limit of {self.max_rpm} RPM exceeded ({len(self.request_timestamps)} requests in last 60s)"

            # Estimate cost of pending request
            estimated_cost = self.calculate_cost(model, estimated_tokens // 2, estimated_tokens // 2, is_mock=False)

            session_spend = self.get_session_spend()
            if (session_spend + estimated_cost) > self.session_budget_usd:
                return (
                    False,
                    f"Session budget ceiling of ${self.session_budget_usd:.2f} exceeded "
                    f"(current spend: ${session_spend:.4f}, estimated: ${estimated_cost:.4f})"
                )

            daily_spend = self.get_daily_spend()
            if (daily_spend + estimated_cost) > self.daily_budget_usd:
                return (
                    False,
                    f"Daily budget ceiling of ${self.daily_budget_usd:.2f} exceeded "
                    f"(current 24h spend: ${daily_spend:.4f}, estimated: ${estimated_cost:.4f})"
                )

            return True, "OK"

    def get_budget_overview(self) -> Dict[str, Any]:
        """Returns comprehensive budget metrics and limits."""
        session_spend = self.get_session_spend()
        daily_spend = self.get_daily_spend()

        with self._get_connection() as conn:
            cursor = conn.execute("SELECT COUNT(*), SUM(is_mock) FROM transactions;")
            row = cursor.fetchone()
            total_trans = row[0] or 0
            mock_trans = row[1] or 0

        return {
            "session_spend_usd": round(session_spend, 6),
            "session_budget_usd": self.session_budget_usd,
            "session_remaining_usd": max(0.0, round(self.session_budget_usd - session_spend, 6)),
            "daily_spend_usd": round(daily_spend, 6),
            "daily_budget_usd": self.daily_budget_usd,
            "daily_remaining_usd": max(0.0, round(self.daily_budget_usd - daily_spend, 6)),
            "max_rpm": self.max_rpm,
            "total_transactions": total_trans,
            "mock_transactions": mock_trans,
            "live_transactions": total_trans - mock_trans
        }

    def get_metrics_overview(self) -> Dict[str, Any]:
        """Returns detailed usage breakdown by model."""
        with self._get_connection() as conn:
            cursor = conn.execute("""
                SELECT 
                    model,
                    COUNT(*) as req_count,
                    COALESCE(SUM(prompt_tokens), 0) as total_prompt,
                    COALESCE(SUM(completion_tokens), 0) as total_completion,
                    COALESCE(SUM(cost_usd), 0.0) as total_cost
                FROM transactions
                GROUP BY model;
            """)
            models = []
            for r in cursor.fetchall():
                models.append({
                    "model": r[0],
                    "requests": r[1],
                    "prompt_tokens": r[2],
                    "completion_tokens": r[3],
                    "cost_usd": round(r[4], 6)
                })

        return {
            "session_uptime_seconds": int(time.time() - self.session_start),
            "models": models,
            "budget": self.get_budget_overview()
        }
