from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from alembic import command
from alembic.config import Config

from backend import database as db
from scripts.migrate_planner_json import migrate


class PlannerJsonMigrationTests(unittest.TestCase):
    def test_current_planner_json_migrates_and_round_trips_in_temporary_database(self) -> None:
        from backend.main import normalize_state, sample_state

        source_bytes = json.dumps(normalize_state(sample_state()), ensure_ascii=False).encode("utf-8")
        with tempfile.TemporaryDirectory(prefix="laze-json-migration-") as temp_dir:
            temp_data = Path(temp_dir) / "data"
            temp_data.mkdir()
            source_copy = temp_data / "planner.json"
            source_copy.write_bytes(source_bytes)
            target = temp_data / "planner.sqlite3"
            report = migrate(source_copy, target, temp_data / "media")
            self.assertEqual(report["status"], "verified")
            self.assertTrue(target.is_file())
            self.assertEqual(source_copy.read_bytes(), source_bytes)
            self.assertTrue(Path(report["backup"]).is_file())
            self.assertEqual(report["actualCounts"], report["expectedCounts"])
            try:
                db.configure_database(target)
                db.ensure_database_ready()
                config = Config(str(Path(__file__).resolve().parent.parent / "alembic.ini"))
                config.set_main_option("script_location", str(Path(__file__).resolve().parent.parent / "alembic"))
                config.set_main_option("sqlalchemy.url", str(db.engine.url).replace("%", "%%"))
                command.check(config)
            finally:
                db.engine.dispose()

    def test_existing_json_refuses_unmarked_empty_database(self) -> None:
        with tempfile.TemporaryDirectory(prefix="laze-unmarked-db-") as temp_dir:
            original_source = db.STATE_PATH
            try:
                db.STATE_PATH = Path(temp_dir) / "planner.json"
                db.STATE_PATH.write_text("{}", encoding="utf-8")
                db.configure_database(Path(temp_dir) / "empty.sqlite3")
                db.run_migrations()
                with self.assertRaisesRegex(RuntimeError, "이관 완료 기록"):
                    db.ensure_database_ready()
            finally:
                db.engine.dispose()
                db.STATE_PATH = original_source


if __name__ == "__main__":
    unittest.main()
