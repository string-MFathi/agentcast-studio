import json
import sqlite3
from datetime import datetime
from pathlib import Path
from typing import Any
from src.core.config import DB_PATH

def get_conn(db_path: Path = DB_PATH) -> sqlite3.Connection:
    db_path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(db_path))
    conn.row_factory = sqlite3.Row
    return conn

def init_db() -> None:
    with get_conn() as conn:
        conn.executescript("""
        CREATE TABLE IF NOT EXISTS episodes (
            episode_id TEXT PRIMARY KEY,
            input_dir TEXT NOT NULL,
            output_dir TEXT NOT NULL,
            title_ar TEXT,
            status TEXT DEFAULT 'ingested',
            total_duration_sec REAL DEFAULT 0,
            edl_json TEXT,
            created_at TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS media_assets (
            asset_id TEXT PRIMARY KEY,
            episode_id TEXT NOT NULL,
            file_path TEXT NOT NULL,
            media_type TEXT NOT NULL,          -- 'video' or 'photo'
            captured_at TEXT,
            duration_sec REAL DEFAULT 0,
            width INTEGER,
            height INTEGER,
            fps REAL DEFAULT 0,
            sharpness_score REAL DEFAULT 0,
            is_usable INTEGER DEFAULT 1,
            FOREIGN KEY (episode_id) REFERENCES episodes(episode_id)
        );

        CREATE TABLE IF NOT EXISTS scenes (
            scene_id TEXT PRIMARY KEY,
            episode_id TEXT NOT NULL,
            asset_id TEXT NOT NULL,
            start_sec REAL NOT NULL,
            end_sec REAL NOT NULL,
            duration_sec REAL NOT NULL,
            audio_mode TEXT,                   -- RAW_AMBIENT_ONLY | CINEMATIC_MUSIC_BED | DIALOGUE_PRIORITY
            ambient_score REAL DEFAULT 0,      -- Wind / Waves / Ship acoustics strength
            speech_ratio REAL DEFAULT 0,       -- Voice presence ratio
            rms_db REAL DEFAULT -60,
            visual_score REAL DEFAULT 0,       -- 1 to 10 from Vision Director
            hook_candidate INTEGER DEFAULT 0,
            time_of_day TEXT,                  -- morning | noon | sunset | night
            scene_summary TEXT,
            keyframe_path TEXT,
            FOREIGN KEY (episode_id) REFERENCES episodes(episode_id),
            FOREIGN KEY (asset_id) REFERENCES media_assets(asset_id)
        );

        CREATE TABLE IF NOT EXISTS music_usage_history (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            episode_id TEXT NOT NULL,
            track_name TEXT NOT NULL,
            mood TEXT,
            used_at TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS thumbnails (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            episode_id TEXT NOT NULL,
            style_id TEXT NOT NULL,
            file_path TEXT NOT NULL,
            iteration INTEGER DEFAULT 1,
            critic_score REAL DEFAULT 0,
            critic_notes TEXT,
            created_at TEXT NOT NULL
        );
        """)

def upsert_episode(episode_id: str, input_dir: str, output_dir: str, status: str = "ingested") -> None:
    with get_conn() as conn:
        conn.execute(
            """
            INSERT INTO episodes (episode_id, input_dir, output_dir, status, created_at)
            VALUES (?, ?, ?, ?, ?)
            ON CONFLICT(episode_id) DO UPDATE SET
                input_dir=excluded.input_dir,
                output_dir=excluded.output_dir,
                status=excluded.status
            """,
            (episode_id, input_dir, output_dir, status, datetime.utcnow().isoformat()),
        )

def get_recently_used_tracks(limit: int = 10) -> list[str]:
    with get_conn() as conn:
        rows = conn.execute(
            "SELECT track_name FROM music_usage_history ORDER BY id DESC LIMIT ?", (limit,)
        ).fetchall()
    return [r["track_name"] for r in rows]

if __name__ == "__main__":
    init_db()
    print(f"OK -> SQLite memory initialized at {DB_PATH}")
