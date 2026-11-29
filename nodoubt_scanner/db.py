"""SQLite database under the app data directory."""

from __future__ import annotations

import sqlite3
import threading
from pathlib import Path

SCHEMA = """
CREATE TABLE IF NOT EXISTS scryfall_meta (
    id INTEGER PRIMARY KEY CHECK (id = 1),
    downloaded_at TEXT NOT NULL,
    bulk_updated_at TEXT,
    source_uri TEXT
);

CREATE TABLE IF NOT EXISTS cards (
    scryfall_id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    set_code TEXT NOT NULL,
    set_name TEXT NOT NULL DEFAULT '',
    collector_number TEXT NOT NULL DEFAULT '',
    lang TEXT NOT NULL DEFAULT '',
    finishes_json TEXT NOT NULL DEFAULT '[]',
    rarity TEXT NOT NULL DEFAULT '',
    tcgplayer_id TEXT,
    tcgplayer_etched_id TEXT,
    image_uris_json TEXT NOT NULL DEFAULT '{}',
    card_faces_json TEXT NOT NULL DEFAULT '[]',
    usd TEXT,
    usd_foil TEXT,
    usd_etched TEXT,
    type_line TEXT NOT NULL DEFAULT ''
);

CREATE INDEX IF NOT EXISTS idx_cards_name ON cards(name);
CREATE INDEX IF NOT EXISTS idx_cards_set_num ON cards(set_code, collector_number);
CREATE INDEX IF NOT EXISTS idx_cards_set_name_num ON cards(set_name, collector_number);
CREATE INDEX IF NOT EXISTS idx_cards_tcgplayer ON cards(tcgplayer_id);

CREATE TABLE IF NOT EXISTS sku_map (
    product_id TEXT NOT NULL,
    condition TEXT NOT NULL,
    foil INTEGER NOT NULL,
    sku TEXT NOT NULL,
    PRIMARY KEY (product_id, condition, foil)
);

CREATE TABLE IF NOT EXISTS bins (
    name TEXT PRIMARY KEY
);

CREATE TABLE IF NOT EXISTS camera_settings (
    camera_id TEXT PRIMARY KEY,
    width INTEGER NOT NULL,
    height INTEGER NOT NULL,
    exposure REAL NOT NULL,
    exposure_auto INTEGER NOT NULL,
    focus REAL NOT NULL,
    focus_auto INTEGER NOT NULL
);

CREATE TABLE IF NOT EXISTS app_settings (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL
);
"""


class Database:
    """One SQLite connection shared by the cache, SKU map, and camera settings."""

    def __init__(self, conn: sqlite3.Connection):
        self.conn = conn
        self.lock = threading.RLock()

    @classmethod
    def open(cls, path: Path) -> Database:
        path.parent.mkdir(parents=True, exist_ok=True)
        conn = sqlite3.connect(path, check_same_thread=False)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA journal_mode=WAL")
        conn.execute("PRAGMA foreign_keys=ON")
        conn.execute("PRAGMA busy_timeout=5000")
        conn.executescript(SCHEMA)
        from nodoubt_scanner.migrations import apply_migrations

        apply_migrations(conn)
        conn.commit()
        return cls(conn)

    def close(self) -> None:
        self.conn.close()
