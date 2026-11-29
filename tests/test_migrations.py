"""Database backup on upgrade, and the migration list."""

from nodoubt_scanner.db import Database
from nodoubt_scanner.migrations import (
    apply_migrations,
    open_app_database,
    read_last_run_version,
)


def _backups(parent):
    return list(parent.glob("nodoubt-*.db"))


def test_new_database_is_stamped_without_a_backup(tmp_path):
    path = tmp_path / "nodoubt.db"
    database = open_app_database(path, current="0.1.1")
    try:
        assert read_last_run_version(path) == "0.1.1"
        assert _backups(tmp_path) == []
        rows = database.conn.execute("SELECT version FROM schema_migrations").fetchall()
        assert rows == []
    finally:
        database.close()


def test_upgrade_backs_up_then_keeps_existing_rows(tmp_path):
    path = tmp_path / "nodoubt.db"
    first = open_app_database(path, current="0.1.0")
    first.conn.execute("INSERT INTO bins (name) VALUES ('A')")
    first.conn.commit()
    first.close()

    second = open_app_database(path, current="0.1.1")
    try:
        row = second.conn.execute("SELECT name FROM bins").fetchone()
        assert row[0] == "A"
        assert read_last_run_version(path) == "0.1.1"
    finally:
        second.close()
    backups = _backups(tmp_path)
    assert len(backups) == 1
    assert read_last_run_version(backups[0]) == "0.1.0"
    saved = Database.open(backups[0])
    try:
        assert saved.conn.execute("SELECT name FROM bins").fetchone()[0] == "A"
    finally:
        saved.close()

    third = open_app_database(path, current="0.1.1")
    third.close()
    assert len(_backups(tmp_path)) == 1


def test_unversioned_database_is_treated_as_0_0_0(tmp_path):
    path = tmp_path / "nodoubt.db"
    existing = Database.open(path)
    existing.conn.execute("INSERT INTO bins (name) VALUES ('M1')")
    existing.conn.commit()
    existing.close()
    assert read_last_run_version(path) is None

    upgraded = open_app_database(path, current="0.1.1")
    upgraded.close()
    assert read_last_run_version(path) == "0.1.1"
    assert len(_backups(tmp_path)) == 1

    before = _backups(tmp_path)
    dev_path = tmp_path / "dev.db"
    dev = Database.open(dev_path)
    dev.close()
    opened = open_app_database(dev_path, current="0.0.0-dev")
    opened.close()
    assert read_last_run_version(dev_path) is None
    assert _backups(tmp_path) == before


def test_migration_steps_run_once(tmp_path):
    database = Database.open(tmp_path / "nodoubt.db")
    try:
        first = apply_migrations(
            database.conn,
            [(1, "CREATE TABLE migration_probe (id INTEGER PRIMARY KEY)")],
        )
        second = apply_migrations(
            database.conn,
            [(1, "CREATE TABLE migration_probe (id INTEGER PRIMARY KEY)")],
        )
        assert first == [1]
        assert second == []
        database.conn.execute("INSERT INTO migration_probe (id) VALUES (1)")
        database.conn.commit()
        assert database.conn.execute("SELECT COUNT(*) FROM migration_probe").fetchone()[0] == 1
        versions = database.conn.execute("SELECT version FROM schema_migrations").fetchall()
        assert [row[0] for row in versions] == [1]
    finally:
        database.close()
