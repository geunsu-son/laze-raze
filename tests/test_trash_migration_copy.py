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
HEAD_REVISION = "d934a6b10f2c"


@pytest.mark.skipif(not PRODUCTION_DB.is_file(), reason="production SQLite source is unavailable")
def test_todo_kind_removal_on_sqlite_backup_only() -> None:
    with tempfile.TemporaryDirectory(prefix="laze-trash-migration-") as temp_dir:
        copy_path = Path(temp_dir) / "planner.sqlite3"
        source_uri = PRODUCTION_DB.as_uri() + "?mode=ro"
        with closing(sqlite3.connect(source_uri, uri=True)) as source, closing(sqlite3.connect(copy_path)) as destination:
            source.backup(destination)

        with closing(sqlite3.connect(copy_path)) as connection:
            columns = {row[1] for row in connection.execute("PRAGMA table_info(todos)")}
            before_rows = {
                row[0]: (row[1], row[2])
                for row in connection.execute("SELECT id, updated_at, version FROM todos")
            }
            notion_kind_before = sum(
                1
                for (raw,) in connection.execute("SELECT source_metadata FROM todos")
                if "notionKind" in json.loads(raw or "{}")
            )

        config = Config(str(ROOT / "alembic.ini"))
        config.set_main_option("script_location", str(ROOT / "alembic"))
        config.set_main_option(
            "sqlalchemy.url",
            URL.create("sqlite", database=str(copy_path)).render_as_string(hide_password=False).replace("%", "%%"),
        )
        command.upgrade(config, "head")

        with closing(sqlite3.connect(copy_path)) as connection:
            columns_after = {row[1] for row in connection.execute("PRAGMA table_info(todos)")}
            after_rows = {
                row[0]: (row[1], row[2])
                for row in connection.execute("SELECT id, updated_at, version FROM todos")
            }
            notion_kind_after = sum(
                1
                for (raw,) in connection.execute("SELECT source_metadata FROM todos")
                if "notionKind" in json.loads(raw or "{}")
            )
            version = connection.execute("SELECT version_num FROM alembic_version").fetchone()[0]

        assert "kind" not in columns_after
        assert notion_kind_after == 0
        assert version == HEAD_REVISION
        assert after_rows == before_rows
        if "kind" not in columns:
            assert notion_kind_before == 0
        print(
            "copy kind-removal checks: "
            f"had_kind_before={('kind' in columns)}, "
            f"notionKind_before={notion_kind_before}, "
            f"rows={len(after_rows)}"
        )
