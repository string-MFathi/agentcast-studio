"""Daily Quota Guard per AI provider (PostgreSQL-backed with JSON fallback for offline/CI)."""
from __future__ import annotations
import logging

logger = logging.getLogger(__name__)

import json
import os
import threading
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any, Dict, Optional

ROOT = Path(__file__).resolve().parent.parent.parent
FALLBACK_QUOTA_FILE = ROOT / "output" / ".cache" / "quota_guard.json"

DEFAULT_DAILY_LIMITS: Dict[str, int] = {
    "freellmapi": int(os.getenv("QUOTA_LIMIT_FREELLMAPI", "5000")),
    "gemini": int(os.getenv("QUOTA_LIMIT_GEMINI_LLM", "1200")),
    "mistral": int(os.getenv("QUOTA_LIMIT_MISTRAL", "400")),
    "groq": int(os.getenv("QUOTA_LIMIT_GROQ", "800")),
    "openrouter": int(os.getenv("QUOTA_LIMIT_OPENROUTER", "400")),
    "ollama": int(os.getenv("QUOTA_LIMIT_OLLAMA", "100000")),
    "gemini_tts": int(os.getenv("QUOTA_LIMIT_GEMINI_TTS", "45")),
    "edge_tts": int(os.getenv("QUOTA_LIMIT_EDGE_TTS", "2000")),
    "local_tts": int(os.getenv("QUOTA_LIMIT_LOCAL_TTS", "100000")),
    "cloudflare_flux": int(os.getenv("QUOTA_LIMIT_CLOUDFLARE_FLUX", "250")),
    "local_image": int(os.getenv("QUOTA_LIMIT_LOCAL_IMAGE", "100000")),
}

_LOCK = threading.Lock()
_SCHEMA_READY = False


def _today_str() -> str:
    return date.today().isoformat()


def _load_json_store() -> Dict[str, Any]:
    if not FALLBACK_QUOTA_FILE.exists():
        return {}
    try:
        data = json.loads(FALLBACK_QUOTA_FILE.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def _save_json_store(data: Dict[str, Any]) -> None:
    FALLBACK_QUOTA_FILE.parent.mkdir(parents=True, exist_ok=True)
    FALLBACK_QUOTA_FILE.write_text(
        json.dumps(data, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )


def _try_pg_pool():
    if os.getenv("AGENTCAST_QUOTA_OFFLINE", "0") == "1":
        return None
    try:
        from src.db.postgres_store import check_db_alive, get_pool
        if not check_db_alive(timeout_sec=1):
            return None
        return get_pool()
    except Exception:
        return None


def init_quota_schema() -> bool:
    global _SCHEMA_READY
    if _SCHEMA_READY:
        return True
    pool = _try_pg_pool()
    if pool is None:
        return False
    try:
        with pool.connection() as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS provider_quota_daily (
                    usage_date DATE NOT NULL,
                    provider TEXT NOT NULL,
                    calls INTEGER NOT NULL DEFAULT 0,
                    tokens BIGINT NOT NULL DEFAULT 0,
                    cost_usd DOUBLE PRECISION NOT NULL DEFAULT 0.0,
                    exhausted BOOLEAN NOT NULL DEFAULT FALSE,
                    exhausted_reason TEXT NOT NULL DEFAULT '',
                    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
                    PRIMARY KEY (usage_date, provider)
                );
                """
            )
            conn.commit()
        _SCHEMA_READY = True
        return True
    except Exception:
        return False


class QuotaGuard:
    """Enforces daily provider budgets before dispatching external API requests."""

    def __init__(self, limits: Optional[Dict[str, int]] = None) -> None:
        self.limits = dict(DEFAULT_DAILY_LIMITS)
        if limits:
            self.limits.update(limits)

    def get_limit(self, provider: str) -> int:
        return int(self.limits.get(provider, 1000))

    def _get_record(self, provider: str, day_s: Optional[str] = None) -> Dict[str, Any]:
        day_s = day_s or _today_str()
        pool = _try_pg_pool()
        if pool is not None and init_quota_schema():
            try:
                with pool.connection() as conn:
                    row = conn.execute(
                        """
                        SELECT calls, tokens, cost_usd, exhausted, exhausted_reason
                        FROM provider_quota_daily
                        WHERE usage_date = %s AND provider = %s
                        """,
                        (day_s, provider),
                    ).fetchone()
                if row:
                    if isinstance(row, dict):
                        return {
                            "calls": int(row["calls"]),
                            "tokens": int(row["tokens"]),
                            "cost_usd": float(row["cost_usd"]),
                            "exhausted": bool(row["exhausted"]),
                            "exhausted_reason": str(row["exhausted_reason"] or ""),
                        }
                    return {
                        "calls": int(row[0]),
                        "tokens": int(row[1]),
                        "cost_usd": float(row[2]),
                        "exhausted": bool(row[3]),
                        "exhausted_reason": str(row[4] or ""),
                    }
                return {"calls": 0, "tokens": 0, "cost_usd": 0.0, "exhausted": False, "exhausted_reason": ""}
            except Exception:
                logger.debug("Suppressed non-fatal exception", exc_info=True)

        store = _load_json_store()
        rec = (store.get(day_s) or {}).get(provider) or {}
        return {
            "calls": int(rec.get("calls", 0)),
            "tokens": int(rec.get("tokens", 0)),
            "cost_usd": float(rec.get("cost_usd", 0.0)),
            "exhausted": bool(rec.get("exhausted", False)),
            "exhausted_reason": str(rec.get("exhausted_reason", "")),
        }

    def can_use(self, provider: str, units: int = 1) -> tuple[bool, str]:
        limit = self.get_limit(provider)
        if limit <= 0:
            return False, f"{provider} disabled (limit=0)"
        rec = self._get_record(provider)
        if rec["exhausted"]:
            return False, f"{provider} marked exhausted today ({rec['exhausted_reason'] or '429 RPD'})"
        if rec["calls"] + units > limit:
            return False, f"{provider} daily quota reached ({rec['calls']}/{limit})"
        return True, f"ok ({rec['calls']}/{limit})"

    def consume(
        self,
        provider: str,
        units: int = 1,
        tokens: int = 0,
        cost_usd: float = 0.0,
    ) -> Dict[str, Any]:
        day_s = _today_str()
        with _LOCK:
            pool = _try_pg_pool()
            if pool is not None and init_quota_schema():
                try:
                    with pool.connection() as conn:
                        conn.execute(
                            """
                            INSERT INTO provider_quota_daily (usage_date, provider, calls, tokens, cost_usd, updated_at)
                            VALUES (%s, %s, %s, %s, %s, NOW())
                            ON CONFLICT (usage_date, provider) DO UPDATE
                            SET calls = provider_quota_daily.calls + EXCLUDED.calls,
                                tokens = provider_quota_daily.tokens + EXCLUDED.tokens,
                                cost_usd = provider_quota_daily.cost_usd + EXCLUDED.cost_usd,
                                updated_at = NOW()
                            """,
                            (day_s, provider, int(units), int(tokens), float(cost_usd)),
                        )
                        conn.commit()
                except Exception:
                    logger.debug("Suppressed non-fatal exception", exc_info=True)

            store = _load_json_store()
            day_map = store.setdefault(day_s, {})
            rec = day_map.setdefault(
                provider,
                {"calls": 0, "tokens": 0, "cost_usd": 0.0, "exhausted": False, "exhausted_reason": ""},
            )
            rec["calls"] = int(rec.get("calls", 0)) + int(units)
            rec["tokens"] = int(rec.get("tokens", 0)) + int(tokens)
            rec["cost_usd"] = round(float(rec.get("cost_usd", 0.0)) + float(cost_usd), 6)
            rec["updated_at"] = datetime.now(timezone.utc).isoformat()
            _save_json_store(store)
            return dict(rec)

    def mark_exhausted(self, provider: str, reason: str = "429 RPD") -> None:
        day_s = _today_str()
        reason_s = str(reason or "429 RPD")[:180]
        with _LOCK:
            pool = _try_pg_pool()
            if pool is not None and init_quota_schema():
                try:
                    with pool.connection() as conn:
                        conn.execute(
                            """
                            INSERT INTO provider_quota_daily (usage_date, provider, exhausted, exhausted_reason, updated_at)
                            VALUES (%s, %s, TRUE, %s, NOW())
                            ON CONFLICT (usage_date, provider) DO UPDATE
                            SET exhausted = TRUE,
                                exhausted_reason = EXCLUDED.exhausted_reason,
                                updated_at = NOW()
                            """,
                            (day_s, provider, reason_s),
                        )
                        conn.commit()
                except Exception:
                    logger.debug("Suppressed non-fatal exception", exc_info=True)

            store = _load_json_store()
            day_map = store.setdefault(day_s, {})
            rec = day_map.setdefault(
                provider,
                {"calls": 0, "tokens": 0, "cost_usd": 0.0, "exhausted": True, "exhausted_reason": reason_s},
            )
            rec["exhausted"] = True
            rec["exhausted_reason"] = reason_s
            rec["updated_at"] = datetime.now(timezone.utc).isoformat()
            _save_json_store(store)

    def reset_provider(self, provider: str) -> None:
        """Clears today's exhausted flag and counters (useful for tests or manual reset)."""
        day_s = _today_str()
        with _LOCK:
            pool = _try_pg_pool()
            if pool is not None and init_quota_schema():
                try:
                    with pool.connection() as conn:
                        conn.execute(
                            "DELETE FROM provider_quota_daily WHERE usage_date = %s AND provider = %s",
                            (day_s, provider),
                        )
                        conn.commit()
                except Exception:
                    logger.debug("Suppressed non-fatal exception", exc_info=True)
            store = _load_json_store()
            if day_s in store and provider in store[day_s]:
                del store[day_s][provider]
                _save_json_store(store)

    def get_daily_snapshot(self) -> Dict[str, Any]:
        day_s = _today_str()
        providers: Dict[str, Any] = {}
        for pname in sorted(self.limits.keys()):
            rec = self._get_record(pname, day_s)
            lim = self.get_limit(pname)
            pct = round((rec["calls"] / lim) * 100.0, 1) if lim > 0 else 100.0
            providers[pname] = {
                "calls": rec["calls"],
                "limit": lim,
                "usage_pct": pct,
                "tokens": rec["tokens"],
                "cost_usd": round(rec["cost_usd"], 5),
                "exhausted": rec["exhausted"] or (rec["calls"] >= lim),
                "exhausted_reason": rec["exhausted_reason"],
            }
        return {"date": day_s, "providers": providers}


quota_guard = QuotaGuard()
