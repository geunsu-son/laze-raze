from __future__ import annotations

import json
import sqlite3
import tempfile
from contextlib import closing
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from sqlalchemy.engine import URL


ROOT = Path(__file__).resolve().parents[1]
PRODUCTION_DB = Path(r"C:\dev\laze-raze\data\planner.sqlite3")


@pytest.mark.skipif(not PRODUCTION_DB.is_file(), reason="production SQLite source is unavailable")
def test_todo_kind_migration_on_sqlite_backup_only() -> None:
    with tempfile.TemporaryDirectory(prefix="laze-trash-migration-") as temp_dir:
        copy_path = Path(temp_dir) / "planner.sqlite3"
        source_uri = PRODUCTION_DB.as_uri() + "?mode=ro"
        with closing(sqlite3.connect(source_uri, uri=True)) as source, closing(sqlite3.connect(copy_path)) as destination:
            source.backup(destination)

        with closing(sqlite3.connect(copy_path)) as connection:
            columns = {row[1] for row in connection.execute("PRAGMA table_info(todos)")}
            if "kind" in columns:
                pytest.skip("production copy already has the todo kind migration")
            before_rows = {
                row[0]: (row[1], row[2])
                for row in connection.execute("SELECT id, updated_at, version FROM todos")
            }
            metadata_rows = connection.execute("SELECT source_metadata FROM todos").fetchall()
            expected_schedule = sum(json.loads(row[0] or "{}").get("notionKind") == "일정" for row in metadata_rows)

        config = Config(str(ROOT / "alembic.ini"))
        config.set_main_option("script_location", str(ROOT / "alembic"))
        config.set_main_option("sqlalchemy.url", URL.create("sqlite", database=str(copy_path)).render_as_string(hide_password=False).replace("%", "%%"))
        command.upgrade(config, "head")

        with closing(sqlite3.connect(copy_path)) as connection:
            kind_counts = dict(connection.execute("SELECT kind, COUNT(*) FROM todos GROUP BY kind"))
            after_rows = {
                row[0]: (row[1], row[2])
                for row in connection.execute("SELECT id, updated_at, version FROM todos")
            }
        schedule_count = int(kind_counts.get("schedule", 0))
        task_count = int(kind_counts.get("task", 0))
        assert schedule_count == expected_schedule
        assert task_count == len(before_rows) - expected_schedule
        assert after_rows == before_rows
        print(f"copy backfill counts: schedule={schedule_count}, task={task_count}")
