from __future__ import annotations

import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from fastapi import HTTPException

from backend import main, state_store


ROOT_DIR = Path(__file__).resolve().parent.parent


class ResetSafetyTests(unittest.TestCase):
    def test_health_reports_reset_capability(self) -> None:
        with patch.dict(os.environ, {"LAZE_ALLOW_RESET": "0"}):
            self.assertFalse(main.health()["resetEnabled"])
        with patch.dict(os.environ, {"LAZE_ALLOW_RESET": "1"}):
            self.assertTrue(main.health()["resetEnabled"])

    def test_reset_is_disabled_by_default(self) -> None:
        with patch.dict(os.environ, {"LAZE_ALLOW_RESET": "0"}):
            with patch("backend.database.backup_database") as backup:
                with self.assertRaises(HTTPException) as blocked:
                    main.reset_state({"confirm": "RESET-ALL-DATA"})
        self.assertEqual(blocked.exception.status_code, 403)
        backup.assert_not_called()

    def test_reset_requires_confirmation_when_enabled(self) -> None:
        with patch.dict(os.environ, {"LAZE_ALLOW_RESET": "1"}):
            with patch("backend.database.backup_database") as backup:
                with self.assertRaises(HTTPException) as blocked:
                    main.reset_state({})
        self.assertEqual(blocked.exception.status_code, 403)
        backup.assert_not_called()

    def test_confirmed_reset_backups_before_replacing_state(self) -> None:
        events: list[str] = []
        with patch.dict(os.environ, {"LAZE_ALLOW_RESET": "1"}):
            with patch("backend.database.backup_database", side_effect=lambda _prefix: events.append("backup")):
                with patch.object(state_store, "replace_state", side_effect=lambda value: events.append("replace") or value):
                    main.reset_state({"confirm": "RESET-ALL-DATA"})
        self.assertEqual(events, ["backup", "replace"])


class AlembicSafetyTests(unittest.TestCase):
    def test_cli_uses_explicit_environment_database_path(self) -> None:
        with tempfile.TemporaryDirectory(prefix="laze-alembic-explicit-") as temp_dir:
            database_path = Path(temp_dir) / "cli.sqlite3"
            environment = os.environ.copy()
            environment["LAZE_DATABASE_PATH"] = str(database_path)
            environment["PYTHONPATH"] = str(ROOT_DIR) + os.pathsep + environment.get("PYTHONPATH", "")
            result = subprocess.run(
                [sys.executable, "-m", "alembic", "-c", str(ROOT_DIR / "alembic.ini"), "upgrade", "head"],
                cwd=temp_dir,
                env=environment,
                capture_output=True,
                text=True,
                timeout=15,
                check=False,
            )
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertTrue(database_path.is_file())

    def test_cli_refuses_to_run_without_an_explicit_database_url(self) -> None:
        environment = os.environ.copy()
        environment.pop("LAZE_DATABASE_PATH", None)
        environment["PYTHONPATH"] = str(ROOT_DIR) + os.pathsep + environment.get("PYTHONPATH", "")
        with tempfile.TemporaryDirectory(prefix="laze-alembic-no-url-") as temp_dir:
            result = subprocess.run(
                [sys.executable, "-m", "alembic", "-c", str(ROOT_DIR / "alembic.ini"), "upgrade", "head"],
                cwd=temp_dir,
                env=environment,
                capture_output=True,
                text=True,
                timeout=15,
                check=False,
            )
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("requires an explicit database URL", result.stderr)


if __name__ == "__main__":
    unittest.main()
