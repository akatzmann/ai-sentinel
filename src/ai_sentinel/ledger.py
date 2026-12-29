import hashlib
import hmac
import json
import math
import os
import secrets
import sys
import time
import sqlite3
import threading
from typing import Dict, Any, List, Optional, Tuple

# Default pricing per million tokens in USD (OpenAI / Azure Global Standard, <272k context)
MODEL_PRICING: Dict[str, Dict[str, float]] = {
    # GPT-6 family
    "gpt-6.2-sol": {"prompt": 2.00, "cached_prompt": 0.10, "completion": 10.00},
    "gpt-6.1-sol": {"prompt": 2.00, "cached_prompt": 0.10, "completion": 10.00},
    "gpt-6.1-terra": {"prompt": 1.00, "cached_prompt": 0.05, "completion": 5.00},
    "gpt-6.1": {"prompt": 2.00, "cached_prompt": 0.10, "completion": 10.00},
    "gpt-6-luna": {"prompt": 0.10, "cached_prompt": 0.01, "completion": 0.50},
    # GPT-5.6 family (post-promo Global Standard rates)
    "gpt-5.6-sol": {"prompt": 5.00, "cached_prompt": 0.50, "completion": 30.00},
    "gpt-5.6-terra": {"prompt": 2.00, "cached_prompt": 0.20, "completion": 12.00},
    "gpt-5.6-luna": {"prompt": 0.20, "cached_prompt": 0.02, "completion": 1.20},
    "gpt-5.6": {"prompt": 5.00, "cached_prompt": 0.50, "completion": 30.00},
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
    # Text-to-Speech (OpenAI / Azure Global Standard)
    # gpt-4o-mini-tts: $0.60/1M input text tokens + $12.00/1M audio output tokens
    "gpt-4o-mini-tts": {"prompt": 0.60, "cached_prompt": 0.60, "completion": 12.00},
    # tts / tts-hd: billed per 1M input characters ($15 / $30), stored in prompt_tokens
    "tts-1-hd": {"prompt": 30.00, "cached_prompt": 30.00, "completion": 0.0},
    "tts-hd": {"prompt": 30.00, "cached_prompt": 30.00, "completion": 0.0},
    "tts-1": {"prompt": 15.00, "cached_prompt": 15.00, "completion": 0.0},
    "tts": {"prompt": 15.00, "cached_prompt": 15.00, "completion": 0.0},
    # Conservative fail-closed default for unrecognized models
    "default": {"prompt": 5.00, "cached_prompt": 5.00, "completion": 30.00},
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
        session_budget_usd: Optional[float] = None,
        daily_budget_usd: Optional[float] = None,
        max_rpm: Optional[int] = None,
        max_daily_budget_usd: Optional[float] = None,
        max_session_budget_usd: Optional[float] = None,
        multi_tenant: Optional[bool] = None,
    ):
        self.db_path = db_path
        self.session_budget_usd: float = self._resolve_budget_arg(
            "session_budget_usd", session_budget_usd, "SENTINEL_SESSION_BUDGET_USD", 0.10
        )
        self.daily_budget_usd: float = self._resolve_budget_arg(
            "daily_budget_usd", daily_budget_usd, "SENTINEL_DAILY_BUDGET_USD", 1.00
        )
        self.max_rpm: int = self._resolve_non_negative_int_arg(
            "max_rpm", max_rpm, "SENTINEL_RATE_LIMIT_RPM", 30
        )

        if multi_tenant is None:
            self.multi_tenant = os.getenv("SENTINEL_MULTI_TENANT", "").strip().lower() in ("1", "true", "yes")
        else:
            self.multi_tenant = bool(multi_tenant)

        self.max_daily_budget_usd: float = self._resolve_budget_arg(
            "max_daily_budget_usd",
            max_daily_budget_usd,
            "SENTINEL_MAX_DAILY_BUDGET_USD",
            self.daily_budget_usd,
        )

        env_max_session = (os.getenv("SENTINEL_MAX_SESSION_BUDGET_USD") or "").strip()
        if max_session_budget_usd is not None:
            self.max_session_budget_usd: Optional[float] = self._validate_budget_value(
                "max_session_budget_usd", max_session_budget_usd
            )
        elif env_max_session:
            self.max_session_budget_usd = self._validate_budget_value(
                "max_session_budget_usd", float(env_max_session)
            )
        else:
            self.max_session_budget_usd = None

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
        """Initializes database schema, additive migrations, and indexes."""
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
                    is_mock INTEGER NOT NULL,
                    token_id INTEGER,
                    budget_scope TEXT NOT NULL DEFAULT 'shared'
                );
            """)
            existing_cols = {
                row[1] for row in conn.execute("PRAGMA table_info(transactions);").fetchall()
            }
            if "token_id" not in existing_cols:
                conn.execute("ALTER TABLE transactions ADD COLUMN token_id INTEGER;")
            if "budget_scope" not in existing_cols:
                conn.execute("ALTER TABLE transactions ADD COLUMN budget_scope TEXT NOT NULL DEFAULT 'shared';")

            conn.execute("""
                CREATE TABLE IF NOT EXISTS tokens (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    label TEXT NOT NULL UNIQUE,
                    token_hash TEXT NOT NULL UNIQUE,
                    token_prefix TEXT NOT NULL,
                    daily_budget_usd REAL,
                    session_budget_usd REAL,
                    enabled INTEGER NOT NULL DEFAULT 1,
                    created_at REAL NOT NULL,
                    updated_at REAL NOT NULL
                );
            """)

            conn.execute("CREATE INDEX IF NOT EXISTS idx_trans_time ON transactions(timestamp);")
            conn.execute("CREATE INDEX IF NOT EXISTS idx_trans_token_time ON transactions(token_id, timestamp);")
            conn.execute("CREATE INDEX IF NOT EXISTS idx_trans_scope_time ON transactions(budget_scope, timestamp);")
            conn.commit()

    @staticmethod
    def _hash_token(raw_token: str) -> str:
        return hashlib.sha256(raw_token.encode("utf-8")).hexdigest()

    @staticmethod
    def _token_scope(daily_budget_usd: Optional[float], session_budget_usd: Optional[float]) -> str:
        if daily_budget_usd is not None or session_budget_usd is not None:
            return "custom"
        return "shared"

    @staticmethod
    def _validate_budget_value(field_name: str, value: Optional[float]) -> Optional[float]:
        if value is None:
            return None
        parsed = float(value)
        if not math.isfinite(parsed) or parsed < 0.0:
            raise ValueError(f"{field_name} must be a finite non-negative number (got {parsed})")
        return parsed

    @classmethod
    def _resolve_budget_arg(
        cls,
        field_name: str,
        explicit_value: Optional[float],
        env_var: str,
        default_value: float,
    ) -> float:
        if explicit_value is not None:
            return float(cls._validate_budget_value(field_name, explicit_value))
        raw_env = (os.getenv(env_var) or "").strip()
        if raw_env:
            return float(cls._validate_budget_value(field_name, float(raw_env)))
        return float(cls._validate_budget_value(field_name, default_value))

    @staticmethod
    def _resolve_non_negative_int_arg(
        field_name: str,
        explicit_value: Optional[int],
        env_var: str,
        default_value: int,
    ) -> int:
        if explicit_value is not None:
            parsed = int(explicit_value)
        else:
            raw_env = (os.getenv(env_var) or "").strip()
            parsed = int(raw_env) if raw_env else int(default_value)
        if parsed < 0:
            raise ValueError(f"{field_name} must be a non-negative integer (got {parsed})")
        return parsed

    @classmethod
    def _row_to_token_dict(cls, row: Tuple[Any, ...], daily_spend_usd: Optional[float] = None) -> Dict[str, Any]:
        token_id, label, token_prefix, daily_b, session_b, enabled, created_at, updated_at = row
        item: Dict[str, Any] = {
            "id": int(token_id),
            "label": label,
            "prefix": token_prefix,
            "scope": cls._token_scope(daily_b, session_b),
            "daily_budget_usd": daily_b,
            "session_budget_usd": session_b,
            "enabled": bool(enabled),
            "created_at": float(created_at),
            "updated_at": float(updated_at),
        }
        if daily_spend_usd is not None:
            item["daily_spend_usd"] = round(float(daily_spend_usd), 6)
        return item

    def create_token(
        self,
        label: str,
        daily_budget_usd: Optional[float] = None,
        session_budget_usd: Optional[float] = None,
    ) -> Dict[str, Any]:
        """Creates a persistent hashed client token and returns the raw secret once."""
        clean_label = (label or "").strip()
        if not clean_label:
            raise ValueError("Token label must be non-empty")
        daily_b = self._validate_budget_value("daily_budget_usd", daily_budget_usd)
        session_b = self._validate_budget_value("session_budget_usd", session_budget_usd)

        raw_token = f"sk-snt-{secrets.token_urlsafe(24)}"
        token_hash = self._hash_token(raw_token)
        token_prefix = raw_token[:13]
        now = time.time()

        with self.lock:
            with self._get_connection() as conn:
                try:
                    cursor = conn.execute(
                        """
                        INSERT INTO tokens
                        (label, token_hash, token_prefix, daily_budget_usd, session_budget_usd, enabled, created_at, updated_at)
                        VALUES (?, ?, ?, ?, ?, 1, ?, ?);
                        """,
                        (clean_label, token_hash, token_prefix, daily_b, session_b, now, now),
                    )
                    conn.commit()
                    token_id = cursor.lastrowid
                except sqlite3.IntegrityError as exc:
                    raise ValueError(f"Token with label '{clean_label}' already exists") from exc

        result = self._row_to_token_dict(
            (token_id, clean_label, token_prefix, daily_b, session_b, 1, now, now)
        )
        result["token"] = raw_token
        return result

    def authenticate_token(self, raw_token: Optional[str]) -> Optional[Dict[str, Any]]:
        """Validates a raw client token against enabled hashed tokens in constant time."""
        if not raw_token or not isinstance(raw_token, str):
            return None
        candidate_hash = self._hash_token(raw_token.strip())
        with self._get_connection() as conn:
            row = conn.execute(
                """
                SELECT id, label, token_prefix, daily_budget_usd, session_budget_usd, enabled, created_at, updated_at, token_hash
                FROM tokens
                WHERE token_hash = ? AND enabled = 1;
                """,
                (candidate_hash,),
            ).fetchone()
        if not row or not hmac.compare_digest(row[8], candidate_hash):
            return None
        return self._row_to_token_dict(row[:8])

    def get_token_by_label(self, label: str) -> Optional[Dict[str, Any]]:
        """Returns token metadata (without secret/hash) for a given label."""
        clean_label = (label or "").strip()
        if not clean_label:
            return None
        with self._get_connection() as conn:
            row = conn.execute(
                """
                SELECT id, label, token_prefix, daily_budget_usd, session_budget_usd, enabled, created_at, updated_at
                FROM tokens
                WHERE label = ?;
                """,
                (clean_label,),
            ).fetchone()
        return self._row_to_token_dict(row) if row else None

    def list_tokens(self) -> List[Dict[str, Any]]:
        """Lists all registered tokens with rolling 24h live spend (never exposes secrets or hashes)."""
        cutoff_24h = time.time() - 86400.0
        with self._get_connection() as conn:
            rows = conn.execute(
                """
                SELECT
                    t.id, t.label, t.token_prefix, t.daily_budget_usd, t.session_budget_usd,
                    t.enabled, t.created_at, t.updated_at,
                    COALESCE(SUM(CASE WHEN tr.timestamp >= ? AND tr.is_mock = 0 THEN tr.cost_usd ELSE 0.0 END), 0.0)
                FROM tokens t
                LEFT JOIN transactions tr ON tr.token_id = t.id
                GROUP BY t.id
                ORDER BY t.id ASC;
                """,
                (cutoff_24h,),
            ).fetchall()
        return [self._row_to_token_dict(row[:8], daily_spend_usd=row[8]) for row in rows]

    def update_token(
        self,
        label: str,
        daily_budget_usd: Optional[float] = None,
        session_budget_usd: Optional[float] = None,
        clear_daily: bool = False,
        clear_session: bool = False,
        enabled: Optional[bool] = None,
    ) -> Dict[str, Any]:
        """Updates a token's caps or enabled status live in SQLite."""
        clean_label = (label or "").strip()
        validated_daily = self._validate_budget_value("daily_budget_usd", daily_budget_usd)
        validated_session = self._validate_budget_value("session_budget_usd", session_budget_usd)

        with self.lock:
            with self._get_connection() as conn:
                row = conn.execute(
                    """
                    SELECT id, label, token_prefix, daily_budget_usd, session_budget_usd, enabled, created_at, updated_at
                    FROM tokens
                    WHERE label = ?;
                    """,
                    (clean_label,),
                ).fetchone()
                if not row:
                    raise KeyError(f"Token '{clean_label}' not found")

                new_daily = None if clear_daily else (validated_daily if daily_budget_usd is not None else row[3])
                new_session = None if clear_session else (validated_session if session_budget_usd is not None else row[4])
                new_enabled = row[5] if enabled is None else (1 if enabled else 0)
                now = time.time()

                conn.execute(
                    """
                    UPDATE tokens
                    SET daily_budget_usd = ?, session_budget_usd = ?, enabled = ?, updated_at = ?
                    WHERE id = ?;
                    """,
                    (new_daily, new_session, new_enabled, now, row[0]),
                )
                conn.commit()
                return self._row_to_token_dict(
                    (row[0], row[1], row[2], new_daily, new_session, new_enabled, row[6], now)
                )

    def revoke_token(self, label: str) -> Dict[str, Any]:
        """Disables a token while preserving historical transaction attribution."""
        return self.update_token(label, enabled=False)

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
        token_record: Optional[Dict[str, Any]] = None,
    ) -> float:
        """Records a completed transaction in the ledger with immutable token and budget_scope attribution."""
        now = time.time()
        cost = self.calculate_cost(model, prompt_tokens, completion_tokens, is_mock, cached_tokens=cached_tokens)
        total_tokens = prompt_tokens + completion_tokens
        token_id = int(token_record["id"]) if token_record and token_record.get("id") is not None else None
        budget_scope = "custom" if (token_record and token_record.get("scope") == "custom") else "shared"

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
                    (timestamp, model, prompt_tokens, completion_tokens, total_tokens, cost_usd, is_mock, token_id, budget_scope)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?);
                """,
                    (
                        now,
                        model,
                        prompt_tokens,
                        completion_tokens,
                        total_tokens,
                        cost,
                        1 if is_mock else 0,
                        token_id,
                        budget_scope,
                    ),
                )
                conn.commit()

        return cost

    @staticmethod
    def _sum_spend(
        conn: sqlite3.Connection,
        since: float,
        budget_scope: Optional[str] = None,
        token_id: Optional[int] = None,
    ) -> float:
        clauses = ["timestamp >= ?", "is_mock = 0"]
        params: List[Any] = [since]
        if budget_scope is not None:
            clauses.append("budget_scope = ?")
            params.append(budget_scope)
        if token_id is not None:
            clauses.append("token_id = ?")
            params.append(int(token_id))
        sql = f"SELECT COALESCE(SUM(cost_usd), 0.0) FROM transactions WHERE {' AND '.join(clauses)};"
        return float(conn.execute(sql, params).fetchone()[0])

    def get_session_spend(self) -> float:
        """Returns total USD spend during the current server session."""
        with self._get_connection() as conn:
            return self._sum_spend(conn, self.session_start)

    def get_daily_spend(self) -> float:
        """Returns total USD spend in the rolling 24-hour window."""
        with self._get_connection() as conn:
            return self._sum_spend(conn, time.time() - 86400.0)

    def get_shared_session_spend(self) -> float:
        """Returns live USD spend attributed to the shared pool during the current session."""
        with self._get_connection() as conn:
            return self._sum_spend(conn, self.session_start, budget_scope="shared")

    def get_shared_daily_spend(self) -> float:
        """Returns live USD spend attributed to the shared pool in the rolling 24-hour window."""
        with self._get_connection() as conn:
            return self._sum_spend(conn, time.time() - 86400.0, budget_scope="shared")

    def get_token_session_spend(self, token_id: int) -> float:
        """Returns live USD spend for a single token during the current session."""
        with self._get_connection() as conn:
            return self._sum_spend(conn, self.session_start, token_id=token_id)

    def get_token_daily_spend(self, token_id: int) -> float:
        """Returns live USD spend for a single token in the rolling 24-hour window."""
        with self._get_connection() as conn:
            return self._sum_spend(conn, time.time() - 86400.0, token_id=token_id)

    def check_allowance(
        self,
        model: str,
        estimated_tokens: int = 1500,
        token_record: Optional[Dict[str, Any]] = None,
    ) -> Tuple[bool, str]:
        """Checks rate limit and budget caps atomically over a single SQLite snapshot."""
        now = time.time()
        cutoff_24h = now - 86400.0

        with self.lock:
            # Check Rate Limit (RPM)
            cutoff = now - 60.0
            self.request_timestamps = [t for t in self.request_timestamps if t >= cutoff]
            if len(self.request_timestamps) >= self.max_rpm:
                return False, f"Rate limit of {self.max_rpm} RPM exceeded ({len(self.request_timestamps)} requests in last 60s)"

            # Estimate cost of pending request
            estimated_cost = self.calculate_cost(model, estimated_tokens // 2, estimated_tokens // 2, is_mock=False)

            with self._get_connection() as conn:
                if not self.multi_tenant or token_record is None:
                    session_spend = self._sum_spend(conn, self.session_start)
                    if (session_spend + estimated_cost) > self.session_budget_usd:
                        return (
                            False,
                            f"Session budget ceiling of ${self.session_budget_usd:.2f} exceeded "
                            f"(current spend: ${session_spend:.4f}, estimated: ${estimated_cost:.4f})"
                        )

                    daily_spend = self._sum_spend(conn, cutoff_24h)
                    if (daily_spend + estimated_cost) > self.daily_budget_usd:
                        return (
                            False,
                            f"Daily budget ceiling of ${self.daily_budget_usd:.2f} exceeded "
                            f"(current 24h spend: ${daily_spend:.4f}, estimated: ${estimated_cost:.4f})"
                        )

                    return True, "OK"

                # Multi-tenant Gate 3 (hard fail-closed global ceiling across all tokens)
                total_daily_spend = self._sum_spend(conn, cutoff_24h)
                if (total_daily_spend + estimated_cost) > self.max_daily_budget_usd:
                    return (
                        False,
                        f"Global daily budget ceiling of ${self.max_daily_budget_usd:.2f} exceeded "
                        f"(current 24h spend: ${total_daily_spend:.4f}, estimated: ${estimated_cost:.4f})"
                    )

                if self.max_session_budget_usd is not None:
                    total_session_spend = self._sum_spend(conn, self.session_start)
                    if (total_session_spend + estimated_cost) > self.max_session_budget_usd:
                        return (
                            False,
                            f"Global session budget ceiling of ${self.max_session_budget_usd:.2f} exceeded "
                            f"(current spend: ${total_session_spend:.4f}, estimated: ${estimated_cost:.4f})"
                        )

                # Multi-tenant Gate 1 (custom-capped token) vs Gate 2 (shared pool token)
                if token_record.get("scope") == "custom":
                    token_id = int(token_record["id"])
                    tok_session_cap = token_record.get("session_budget_usd")
                    if tok_session_cap is not None:
                        tok_session_spend = self._sum_spend(conn, self.session_start, token_id=token_id)
                        if (tok_session_spend + estimated_cost) > float(tok_session_cap):
                            return (
                                False,
                                f"Token session budget ceiling of ${float(tok_session_cap):.2f} exceeded "
                                f"(current spend: ${tok_session_spend:.4f}, estimated: ${estimated_cost:.4f})"
                            )
                    tok_daily_cap = token_record.get("daily_budget_usd")
                    if tok_daily_cap is not None:
                        tok_daily_spend = self._sum_spend(conn, cutoff_24h, token_id=token_id)
                        if (tok_daily_spend + estimated_cost) > float(tok_daily_cap):
                            return (
                                False,
                                f"Token daily budget ceiling of ${float(tok_daily_cap):.2f} exceeded "
                                f"(current 24h spend: ${tok_daily_spend:.4f}, estimated: ${estimated_cost:.4f})"
                            )
                else:
                    shared_session_spend = self._sum_spend(conn, self.session_start, budget_scope="shared")
                    if (shared_session_spend + estimated_cost) > self.session_budget_usd:
                        return (
                            False,
                            f"Shared session budget ceiling of ${self.session_budget_usd:.2f} exceeded "
                            f"(current shared spend: ${shared_session_spend:.4f}, estimated: ${estimated_cost:.4f})"
                        )
                    shared_daily_spend = self._sum_spend(conn, cutoff_24h, budget_scope="shared")
                    if (shared_daily_spend + estimated_cost) > self.daily_budget_usd:
                        return (
                            False,
                            f"Shared daily budget ceiling of ${self.daily_budget_usd:.2f} exceeded "
                            f"(current shared 24h spend: ${shared_daily_spend:.4f}, estimated: ${estimated_cost:.4f})"
                        )

                return True, "OK"

    def get_budget_overview(self, token_record: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        """Returns snapshot-consistent budget metrics, global ceilings, and optional caller-scoped token budget."""
        cutoff_24h = time.time() - 86400.0
        with self.lock:
            with self._get_connection() as conn:
                session_spend = self._sum_spend(conn, self.session_start)
                daily_spend = self._sum_spend(conn, cutoff_24h)
                shared_session_spend = self._sum_spend(conn, self.session_start, budget_scope="shared")
                shared_daily_spend = self._sum_spend(conn, cutoff_24h, budget_scope="shared")

                cursor = conn.execute("SELECT COUNT(*), SUM(is_mock) FROM transactions;")
                row = cursor.fetchone()
                total_trans = row[0] or 0
                mock_trans = row[1] or 0

                tok_daily_spend = 0.0
                tok_session_spend = 0.0
                if token_record is not None:
                    token_id = int(token_record["id"])
                    tok_daily_spend = self._sum_spend(conn, cutoff_24h, token_id=token_id)
                    tok_session_spend = self._sum_spend(conn, self.session_start, token_id=token_id)

        global_daily_remaining = max(0.0, round(self.max_daily_budget_usd - daily_spend, 6))
        global_session_remaining = (
            max(0.0, round(self.max_session_budget_usd - session_spend, 6))
            if self.max_session_budget_usd is not None
            else None
        )

        overview: Dict[str, Any] = {
            "session_spend_usd": round(session_spend, 6),
            "session_budget_usd": self.session_budget_usd,
            "session_remaining_usd": max(0.0, round(self.session_budget_usd - session_spend, 6)),
            "daily_spend_usd": round(daily_spend, 6),
            "daily_budget_usd": self.daily_budget_usd,
            "daily_remaining_usd": max(0.0, round(self.daily_budget_usd - daily_spend, 6)),
            "max_rpm": self.max_rpm,
            "total_transactions": total_trans,
            "mock_transactions": mock_trans,
            "live_transactions": total_trans - mock_trans,
            "multi_tenant": self.multi_tenant,
            "max_daily_budget_usd": self.max_daily_budget_usd,
            "max_session_budget_usd": self.max_session_budget_usd,
            "global_daily_remaining_usd": global_daily_remaining,
            "shared_session_spend_usd": round(shared_session_spend, 6),
            "shared_daily_spend_usd": round(shared_daily_spend, 6),
        }

        if token_record is not None:
            scope = token_record.get("scope", "shared")

            if scope == "custom":
                tok_daily_budget = token_record.get("daily_budget_usd")
                tok_session_budget = token_record.get("session_budget_usd")
                if tok_daily_budget is not None:
                    tok_daily_remaining = max(
                        0.0, round(min(float(tok_daily_budget) - tok_daily_spend, global_daily_remaining), 6)
                    )
                else:
                    tok_daily_remaining = global_daily_remaining

                if tok_session_budget is not None:
                    raw_sess_rem = float(tok_session_budget) - tok_session_spend
                    if global_session_remaining is not None:
                        raw_sess_rem = min(raw_sess_rem, global_session_remaining)
                    tok_session_remaining: Optional[float] = max(0.0, round(raw_sess_rem, 6))
                else:
                    tok_session_remaining = global_session_remaining
            else:
                tok_daily_budget = self.daily_budget_usd
                tok_session_budget = self.session_budget_usd
                tok_daily_remaining = max(
                    0.0, round(min(self.daily_budget_usd - shared_daily_spend, global_daily_remaining), 6)
                )
                raw_sess_rem = self.session_budget_usd - shared_session_spend
                if global_session_remaining is not None:
                    raw_sess_rem = min(raw_sess_rem, global_session_remaining)
                tok_session_remaining = max(0.0, round(raw_sess_rem, 6))

            overview["token"] = {
                "label": token_record["label"],
                "prefix": token_record["prefix"],
                "scope": scope,
                "daily_spend_usd": round(tok_daily_spend, 6),
                "daily_budget_usd": tok_daily_budget,
                "daily_remaining_usd": tok_daily_remaining,
                "session_spend_usd": round(tok_session_spend, 6),
                "session_budget_usd": tok_session_budget,
                "session_remaining_usd": tok_session_remaining,
            }

        return overview

    def get_metrics_overview(self) -> Dict[str, Any]:
        """Returns detailed usage breakdown by model and by registered token (without secrets)."""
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

            tok_cursor = conn.execute("""
                SELECT
                    t.label,
                    t.token_prefix,
                    t.daily_budget_usd,
                    t.session_budget_usd,
                    t.enabled,
                    COUNT(tr.id) as req_count,
                    COALESCE(SUM(tr.prompt_tokens), 0) as total_prompt,
                    COALESCE(SUM(tr.completion_tokens), 0) as total_completion,
                    COALESCE(SUM(tr.cost_usd), 0.0) as total_cost
                FROM tokens t
                LEFT JOIN transactions tr ON tr.token_id = t.id
                GROUP BY t.id
                ORDER BY t.id ASC;
            """)
            tokens_summary = []
            for r in tok_cursor.fetchall():
                tokens_summary.append({
                    "label": r[0],
                    "prefix": r[1],
                    "scope": self._token_scope(r[2], r[3]),
                    "enabled": bool(r[4]),
                    "requests": r[5],
                    "prompt_tokens": r[6],
                    "completion_tokens": r[7],
                    "cost_usd": round(r[8], 6),
                })

        return {
            "session_uptime_seconds": int(time.time() - self.session_start),
            "models": models,
            "tokens": tokens_summary,
            "budget": self.get_budget_overview()
        }
