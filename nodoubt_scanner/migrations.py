"""SQLite migrations and the first-launch-after-update backup.

``SCHEMA_MIGRATIONS`` is empty on purpose. Later releases append a
``(version, sql)`` step and never edit an older step. ``Database.open`` applies
the list. ``open_app_database`` backs up the file first when the stored
last-run version is older than this build.

An existing database with no stored version is treated as ``0.0.0`` (the
unversioned Milestone 1 file). A dev build (``0.0.0-dev``) is older than that,
so it does not rewrite the file.
"""

from __future__ import annotations

import logging
import shutil
import sqlite3
from datetime import datetime, timezone
from pathlib import Path

from nodoubt_scanner.version import Version, current_version, parse_version

logger = logging.getLogger(__name__)

LAST_RUN_VERSION = "last_run_version"

# Append-only. Each entry is (integer version, SQL script). Empty SQL still
# records the version so a later release can see that the step ran.
SCHEMA_MIGRATIONS: list[tuple[int, str]] = []


def apply_migrations(
    conn: sqlite3.Connection,
    steps: list[tuple[int, str]] | None = None,
) -> list[int]:
    """Apply any migration steps that are not already recorded. Returns new ids."""
    plan = SCHEMA_MIGRATIONS if steps is None else steps
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS schema_migrations (
            version INTEGER PRIMARY KEY,
            applied_at TEXT NOT NULL
        )
        """
    )
    have = {
        int(row[0])
        for row in conn.execute("SELECT version FROM schema_migrations")
    }
    applied: list[int] = []
    stamp = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    for version, script in plan:
        if version in have:
            continue
        if script.strip():
            conn.executescript(script)
        conn.execute(
            "INSERT INTO schema_migrations (version, applied_at) VALUES (?, ?)",
            (version, stamp),
        )
        have.add(version)
        applied.append(version)
    conn.commit()
    return applied


def read_last_run_version(path: Path) -> str | None:
    """Read the stored version. None when the file or the row is absent."""
    if not path.is_file():
        return None
    conn = sqlite3.connect(path)
    try:
        try:
            row = conn.execute(
                "SELECT value FROM app_settings WHERE key = ?",
                (LAST_RUN_VERSION,),
            ).fetchone()
        except sqlite3.OperationalError:
            return None
    finally:
        conn.close()
    if row is None or row[0] is None or not str(row[0]).strip():
        return None
    return str(row[0]).strip()


def backup_database(path: Path) -> Path:
    """Write a consistent timestamped copy next to the live database."""
    dest = _backup_destination(path)
    try:
        source = sqlite3.connect(path)
        try:
            target = sqlite3.connect(dest)
            try:
                source.backup(target)
            finally:
                target.close()
        finally:
            source.close()
    except sqlite3.Error:
        if dest.exists():
            dest.unlink()
        shutil.copy2(path, dest)
    logger.info("Backed up the database to %s", dest)
    return dest


def open_app_database(path: Path, *, current: str | None = None):
    """Back up when this build is newer, then open and stamp the version."""
    from nodoubt_scanner.db import Database

    current_text = current if current is not None else current_version()
    current_version_parsed = parse_version(current_text)
    existed = path.is_file()
    baseline = _baseline(path) if existed else None
    if existed and _needs_upgrade(baseline, current_version_parsed):
        backup_database(path)
    database = Database.open(path)
    if not existed or _needs_upgrade(baseline, current_version_parsed):
        _write_version(database, current_text)
    return database


def _baseline(path: Path) -> Version | None:
    """Comparable version already stored, or 0.0.0 for an unversioned file.

    None means the stored text is not semver. Callers treat that as older.
    """
    raw = read_last_run_version(path)
    if raw is None:
        return parse_version("0.0.0")
    try:
        return parse_version(raw)
    except ValueError:
        return None


def _needs_upgrade(baseline: Version | None, current: Version) -> bool:
    if baseline is None:
        return True
    return baseline < current


def _write_version(database, version: str) -> None:
    with database.lock:
        database.conn.execute(
            """
            INSERT INTO app_settings (key, value) VALUES (?, ?)
            ON CONFLICT(key) DO UPDATE SET value = excluded.value
            """,
            (LAST_RUN_VERSION, version),
        )
        database.conn.commit()


def _backup_destination(path: Path) -> Path:
    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    candidate = path.parent / f"nodoubt-{stamp}.db"
    index = 1
    while candidate.exists():
        candidate = path.parent / f"nodoubt-{stamp}-{index}.db"
        index += 1
    return candidate
