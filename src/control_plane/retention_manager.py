"""5-Day Automatic Asset Retention & Purge Policy for AgentCast Newsroom."""
from __future__ import annotations

import re
import shutil
import time
from datetime import date, datetime
from pathlib import Path
from typing import Any, Dict, List

from src.db.postgres_store import get_pool

ROOT = Path(__file__).resolve().parent.parent.parent
RELEASES_DIR = ROOT / "output/production_releases"
LONGFORM_DIR = ROOT / "output/longform"

_LAST_AUTO_PURGE_TS = 0.0


def _to_date(val: Any) -> date | None:
    if isinstance(val, datetime):
        return val.date()
    if isinstance(val, date):
        return val
    s = str(val or "").strip()[:10]
    try:
        return date.fromisoformat(s)
    except Exception:
        return None


def purge_old_newsroom_days(retention_days: int = 5) -> Dict[str, Any]:
    """Permanently deletes all videos, shorts, thumbnails & longform intermediates for runs strictly older than `retention_days`."""
    today = date.today()
    purged_runs: List[str] = []
    removed_paths: List[str] = []
    removed_outputs = 0

    with get_pool().connection() as conn:
        rows = conn.execute(
            "SELECT run_id, run_date, episode_num, release_dir, status FROM daily_runs ORDER BY run_date ASC"
        ).fetchall()

        for row in rows:
            r = dict(row)
            r_date = _to_date(r.get("run_date"))
            if r_date is None:
                continue
            age_days = (today - r_date).days
            if age_days <= retention_days:
                continue

            run_id = str(r["run_id"])
            ep_num = int(r.get("episode_num") or 0)
            rel_dir_str = str(r.get("release_dir") or f"output/production_releases/{run_id}")
            rel_path = ROOT / rel_dir_str

            if rel_path.exists() and rel_path.is_dir():
                shutil.rmtree(rel_path, ignore_errors=True)
                removed_paths.append(str(rel_path.relative_to(ROOT)))

            if ep_num > 0 and LONGFORM_DIR.exists():
                for lf in sorted(LONGFORM_DIR.glob(f"{ep_num:02d}_*")):
                    if lf.is_dir():
                        shutil.rmtree(lf, ignore_errors=True)
                        removed_paths.append(str(lf.relative_to(ROOT)))

            cur_del = conn.execute("DELETE FROM published_outputs WHERE run_id = %s", (run_id,))
            removed_outputs += int(cur_del.rowcount or 0)
            if r.get("status") != "purged":
                conn.execute("UPDATE daily_runs SET status = 'purged' WHERE run_id = %s", (run_id,))
                purged_runs.append(run_id)

    # Also clean any orphaned day_XX_YYYY-MM-DD directories older than retention_days
    if RELEASES_DIR.exists():
        for d in sorted(RELEASES_DIR.iterdir()):
            if not d.is_dir():
                continue
            m = re.search(r"(\d{4}-\d{2}-\d{2})$", d.name)
            if not m:
                continue
            dd = _to_date(m.group(1))
            if dd and (today - dd).days > retention_days:
                shutil.rmtree(d, ignore_errors=True)
                removed_paths.append(str(d.relative_to(ROOT)))

    return {
        "ok": True,
        "retention_days": retention_days,
        "today": today.isoformat(),
        "purged_runs": purged_runs,
        "removed_paths": removed_paths,
        "removed_outputs_rows": removed_outputs,
    }


def maybe_auto_purge_newsroom(retention_days: int = 5, interval_sec: int = 10800) -> None:
    """Runs 5-day auto-purge at most once every 3 hours so dashboard polling stays instant."""
    global _LAST_AUTO_PURGE_TS
    now = time.time()
    if (now - _LAST_AUTO_PURGE_TS) < interval_sec:
        return
    _LAST_AUTO_PURGE_TS = now
    try:
        res = purge_old_newsroom_days(retention_days=retention_days)
        if res["purged_runs"] or res["removed_paths"]:
            print(f"[RetentionManager] Auto-purged >{retention_days}d assets: {res}", flush=True)
    except Exception as exc:
        print(f"[RetentionManager] Auto-purge skipped: {str(exc)[:140]}", flush=True)
