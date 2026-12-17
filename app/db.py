from __future__ import annotations

import sqlite3
import threading
from pathlib import Path

from . import config

_local = threading.local()

SCHEMA = """
CREATE TABLE IF NOT EXISTS api_keys (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    api_key TEXT NOT NULL,
    label TEXT DEFAULT '',
    rpm_limit INTEGER NOT NULL DEFAULT 10,
    active INTEGER NOT NULL DEFAULT 1,
    created_at TEXT NOT NULL DEFAULT (datetime('now'))
);
CREATE TABLE IF NOT EXISTS key_stats (
    key_id INTEGER PRIMARY KEY,
    requests_total INTEGER NOT NULL DEFAULT 0,
    requests_ok INTEGER NOT NULL DEFAULT 0,
    requests_fail INTEGER NOT NULL DEFAULT 0,
    tokens_total INTEGER NOT NULL DEFAULT 0,
    last_used TEXT
);
CREATE TABLE IF NOT EXISTS missions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    question TEXT NOT NULL,
    context TEXT NOT NULL DEFAULT '',
    question_claire TEXT,
    sous_questions TEXT,
    options TEXT NOT NULL DEFAULT '{}',
    status TEXT NOT NULL DEFAULT 'queued',
    phase TEXT NOT NULL DEFAULT 'analyse',
    master_json TEXT,
    workflow TEXT,
    article TEXT,
    article_html TEXT,
    article_edited TEXT,
    rapport TEXT,
    animation TEXT,
    animation_export TEXT,
    created_at TEXT NOT NULL DEFAULT (datetime('now')),
    finished_at TEXT
);
CREATE TABLE IF NOT EXISTS agents (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    mission_id INTEGER NOT NULL REFERENCES missions(id),
    name TEXT NOT NULL,
    domain TEXT NOT NULL,
    role TEXT NOT NULL DEFAULT 'expert',
    angle TEXT NOT NULL DEFAULT '',
    justification TEXT NOT NULL DEFAULT ''
);
CREATE TABLE IF NOT EXISTS parts (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    mission_id INTEGER NOT NULL REFERENCES missions(id),
    n INTEGER NOT NULL,
    title TEXT NOT NULL DEFAULT '',
    agent TEXT NOT NULL DEFAULT '',
    section_type TEXT NOT NULL DEFAULT '',
    angle TEXT NOT NULL DEFAULT '',
    content TEXT,
    summary TEXT,
    score REAL,
    note TEXT NOT NULL DEFAULT '',
    status TEXT NOT NULL DEFAULT 'pending',
    created_at TEXT NOT NULL DEFAULT (datetime('now'))
);
CREATE TABLE IF NOT EXISTS events (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    mission_id INTEGER NOT NULL REFERENCES missions(id),
    ts TEXT NOT NULL DEFAULT (datetime('now')),
    who TEXT NOT NULL,
    msg TEXT NOT NULL,
    kind TEXT NOT NULL DEFAULT 'info'
);
CREATE TABLE IF NOT EXISTS qcm (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    mission_id INTEGER NOT NULL REFERENCES missions(id),
    questions TEXT NOT NULL DEFAULT '[]',
    answers TEXT,
    created_at TEXT NOT NULL DEFAULT (datetime('now'))
);
CREATE TABLE IF NOT EXISTS images (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    mission_id INTEGER NOT NULL REFERENCES missions(id),
    section TEXT NOT NULL DEFAULT 'couverture',
    path TEXT NOT NULL,
    prompt TEXT NOT NULL DEFAULT '',
    artiste TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL DEFAULT (datetime('now'))
);
CREATE TABLE IF NOT EXISTS sources (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    mission_id INTEGER NOT NULL REFERENCES missions(id),
    kind TEXT NOT NULL,
    title TEXT NOT NULL DEFAULT '',
    url TEXT NOT NULL DEFAULT '',
    body TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL DEFAULT (datetime('now'))
);
CREATE TABLE IF NOT EXISTS engines (
    name TEXT PRIMARY KEY,
    ok INTEGER NOT NULL DEFAULT 0,
    fail INTEGER NOT NULL DEFAULT 0,
    last_ok TEXT,
    last_fail TEXT
);
CREATE TABLE IF NOT EXISTS settings (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL DEFAULT ''
);
CREATE TABLE IF NOT EXISTS search_keys (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    provider TEXT NOT NULL,
    api_key TEXT NOT NULL,
    rpm_limit INTEGER NOT NULL DEFAULT 60,
    active INTEGER NOT NULL DEFAULT 1,
    created_at TEXT NOT NULL DEFAULT (datetime('now'))
);
CREATE TABLE IF NOT EXISTS searches (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    mission_id INTEGER NOT NULL REFERENCES missions(id),
    agent TEXT NOT NULL DEFAULT '',
    query TEXT NOT NULL DEFAULT '',
    engine TEXT NOT NULL DEFAULT '',
    n_results INTEGER NOT NULL DEFAULT 0,
    created_at TEXT NOT NULL DEFAULT (datetime('now'))
);
CREATE TABLE IF NOT EXISTS charts (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    mission_id INTEGER NOT NULL REFERENCES missions(id),
    titre TEXT NOT NULL DEFAULT '',
    type TEXT NOT NULL DEFAULT 'bar',
    labels TEXT NOT NULL DEFAULT '[]',
    datasets TEXT NOT NULL DEFAULT '[]',
    note TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL DEFAULT (datetime('now'))
);
"""

MISSION_COLUMNS = {
    "question_claire": "TEXT",
    "sous_questions": "TEXT",
    "article_edited": "TEXT",
    "animation": "TEXT",
    "animation_export": "TEXT",
    "cast": "TEXT",
    "emission_prompt": "TEXT",
    "code_manifest": "TEXT",
}


def db() -> sqlite3.Connection:
    conn = getattr(_local, "conn", None)
    if conn is None:
        Path(config.DB_PATH).parent.mkdir(parents=True, exist_ok=True)
        conn = sqlite3.connect(config.DB_PATH, timeout=30)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA journal_mode=WAL")
        conn.execute("PRAGMA foreign_keys=ON")
        conn.executescript(SCHEMA)
        cols = {r[1] for r in conn.execute("PRAGMA table_info(missions)").fetchall()}
        for name, kind in MISSION_COLUMNS.items():
            if name not in cols:
                conn.execute(f'ALTER TABLE missions ADD COLUMN "{name}" {kind}')
        _local.conn = conn
    return conn


def log_event(mission_id: int, who: str, msg: str, kind: str = "info") -> None:
    db().execute("INSERT INTO events(mission_id, who, msg, kind) VALUES (?, ?, ?, ?)",
                 (mission_id, who, msg[:400], kind))
    db().commit()


def setting(key: str, default: str = "") -> str:
    row = db().execute("SELECT value FROM settings WHERE key = ?",
                       (key,)).fetchone()
    return row["value"] if row else default


def set_setting(key: str, value: str) -> None:
    db().execute(
        "INSERT INTO settings(key, value) VALUES (?, ?)"
        " ON CONFLICT(key) DO UPDATE SET value = excluded.value", (key, value))
    db().commit()
