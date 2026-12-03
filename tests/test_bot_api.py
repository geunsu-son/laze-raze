from __future__ import annotations

import hashlib
import tempfile
import unittest
from datetime import date
from pathlib import Path
from types import SimpleNamespace

from fastapi import HTTPException
from pydantic import ValidationError
from sqlalchemy import delete, select

from backend import database as db
from backend import bot_api
from backend.state_store import StaleStateVersion, import_planner_state, reset_expected_version, reset_request_actor, set_expected_version, set_request_actor, update_state


class FakeRequest:
    def __init__(self, method: str, path: str, headers: dict[str, str] | None = None) -> None:
        self.method = method
        self.url = SimpleNamespace(path=path)
        self.state = SimpleNamespace(request_id="test-request")
        self.headers = headers or {}


class FakeResponse:
    def __init__(self) -> None:
        self.status_code = 200
        self.headers: dict[str, str] = {}


class BotApiTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.temp_dir = tempfile.TemporaryDirectory(prefix="laze-bot-api-")
        db.configure_database(Path(cls.temp_dir.name) / "test.sqlite3")
        db.run_migrations()
        cls.seed_state = {
            "schemaVersion": 3,
            "events": [],
            "todos": [{"id": "todo_seed", "title": "기존 할 일", "date": "2026-12-03", "startTime": "09:00", "durationMin": 30, "done": False, "important": False, "memo": "초기 메모", "tagIds": ["tag_seed"], "primaryTagId": "tag_seed", "createdAt": "2026-12-02T09:00:00+09:00", "updatedAt": "2026-12-02T09:00:00+09:00"}],
            "tags": [{"id": "tag_seed", "name": "프로젝트", "memo": "", "color": "rose", "archived": False, "order": 0, "createdAt": "2026-12-02T09:00:00+09:00", "updatedAt": "2026-12-02T09:00:00+09:00"}],
            "routines": [{"id": "routine_seed", "name": "약 챙기기", "createdAt": "2026-12-02", "externalIdsByDate": {"2026-12-03": "notion-routine-log"}}],
            "routineLogs": {"2026-12-03": {"routine_seed": True}},
            "diaries": {"2026-12-03": [{"id": "diary_seed", "text": "기존 일기", "createdAt": "2026-12-02T09:00:00+09:00", "updatedAt": "2026-12-02T09:00:00+09:00"}]},
            "weeklyNotes": {"2026-W49": {"text": "기존 주간 메모", "updatedAt": "2026-12-02T09:00:00+09:00"}},
            "meals": [], "workouts": [], "inbody": [], "healthWeeks": {},
            "prefs": {"theme": "laze", "fontFamily": "noto-sans-kr", "view": "daily", "todoView": "list", "date": "2026-12-03", "kcalBaseline": 2200, "petals": True},
        }
        cls.principal = bot_api.BotPrincipal("bot_test", "health-coach", frozenset({"read:summary", "read:todos", "read:health", "write:todos", "write:meals", "write:workouts"}))
        from backend.main import app

        cls.openapi = app.openapi()

    def setUp(self) -> None:
        with db.SessionLocal.begin() as session:
            for model in (db.IdempotencyKey, db.AuditLog, db.TodoTag, db.Todo, db.Tag, db.RoutineLog, db.Routine, db.Diary, db.WeeklyNote, db.Meal, db.Workout, db.InBody, db.HealthWeek, db.Prefs, db.BotToken):
                session.execute(delete(model))
            import_planner_state(session, self.seed_state)
            token = "lz_test-token-for-bot-api"
            session.add(db.BotToken(
                id="bot_test", name="health-coach", token_prefix=token[:12],
                token_hash=hashlib.sha256(token.encode()).hexdigest(),
                scopes=["read:summary", "read:todos", "read:health", "write:todos", "write:meals", "write:workouts"],
                created_at=db.utc_now_ms(),
            ))
            session.add(db.BotToken(
                id="bot_readonly", name="briefing-reader", token_prefix="lz_read_only", token_hash=hashlib.sha256(b"lz_read_only_token").hexdigest(),
                scopes=["read:summary", "read:todos"], created_at=db.utc_now_ms(),
            ))

    @classmethod
    def tearDownClass(cls) -> None:
        db.engine.dispose()
        cls.temp_dir.cleanup()

    def test_token_required_and_scope_is_enforced(self) -> None:
        with self.assertRaises(HTTPException) as missing:
            bot_api.require_bot(None)
        self.assertEqual(missing.exception.status_code, 401)
        readonly = bot_api.BotPrincipal("bot_readonly", "briefing-reader", frozenset({"read:summary", "read:todos"}))
        with self.assertRaises(HTTPException) as denied:
            bot_api._scope(readonly, "write:meals")
        self.assertEqual(denied.exception.status_code, 403)
        authenticated = bot_api.require_bot("lz_test-token-for-bot-api")
        self.assertEqual(authenticated.name, "health-coach")

    def test_create_idempotency_and_external_id_conflict(self) -> None:
        payload = bot_api.MealCreate.model_validate({"date": "2026-12-03", "time": "08:10", "mealType": "아침", "title": "오트밀", "kcal": 380, "externalId": "coach:breakfast:2026-12-03"})
        values = bot_api._create_health_values("meals", payload, self.principal)
        request = FakeRequest("POST", "/api/bot/v1/meals")
        def operation(session):
            return bot_api._health_create(session, "meals", values, self.principal, request)
        first_response = FakeResponse()
        first = bot_api._write(request, first_response, self.principal, payload.model_dump(by_alias=True), operation, "breakfast-2026-12-03")
        self.assertEqual(first_response.status_code, 201)
        replay_response = FakeResponse()
        replay = bot_api._write(request, replay_response, self.principal, payload.model_dump(by_alias=True), operation, "breakfast-2026-12-03")
        self.assertEqual(replay_response.status_code, 201)
        self.assertEqual(replay, first)
        self.assertEqual(replay_response.headers["Idempotent-Replay"], "true")
        duplicate_response = FakeResponse()
        duplicate = bot_api._write(request, duplicate_response, self.principal, payload.model_dump(by_alias=True), operation, None)
        self.assertEqual(duplicate_response.status_code, 200)
        self.assertEqual(duplicate["id"], first["id"])
        changed_payload = bot_api.MealCreate.model_validate({"date": "2026-12-03", "time": "08:10", "mealType": "아침", "title": "오트밀", "kcal": 410, "externalId": "coach:breakfast:2026-12-03"})
        changed_values = bot_api._create_health_values("meals", changed_payload, self.principal)
        with self.assertRaises(HTTPException) as conflict:
            with db.SessionLocal() as session:
                session.connection().exec_driver_sql("BEGIN IMMEDIATE")
                bot_api._health_create(session, "meals", changed_values, self.principal, request)
        self.assertEqual(conflict.exception.status_code, 409)
        self.assertEqual(conflict.exception.detail["code"], "EXTERNAL_ID_CONFLICT")

    def test_patch_requires_current_etag_and_changes_only_supplied_fields(self) -> None:
        with db.SessionLocal() as session:
            row = session.get(db.Todo, "todo_seed")
            current = bot_api._todo(row)
        with self.assertRaises(HTTPException) as missing:
            bot_api._require_match(None, current["id"], current["version"])
        self.assertEqual(missing.exception.status_code, 428)
        payload = bot_api.TodoPatch.model_validate({"memo": "봇 메모"})
        with db.SessionLocal() as session:
            session.connection().exec_driver_sql("BEGIN IMMEDIATE")
            row = session.get(db.Todo, "todo_seed")
            bot_api._require_match(bot_api._etag(row.id, row.version), row.id, row.version)
            updated = bot_api._apply_todo_patch(session, row, payload, self.principal, FakeRequest("PATCH", "/api/bot/v1/todos/todo_seed"))
            session.commit()
        self.assertEqual(updated["title"], "기존 할 일")
        self.assertEqual(updated["startTime"], "09:00")
        self.assertEqual(updated["memo"], "봇 메모")
        self.assertEqual(updated["version"], 2)
        with self.assertRaises(HTTPException) as stale:
            bot_api._require_match(bot_api._etag("todo_seed", 1), "todo_seed", updated["version"])
        self.assertEqual(stale.exception.status_code, 412)

    def test_unknown_fields_are_rejected_and_audit_is_written(self) -> None:
        with self.assertRaises(ValidationError):
            bot_api.TodoCreate.model_validate({"title": "할 일", "unknown": True})
        with db.SessionLocal() as session:
            session.connection().exec_driver_sql("BEGIN IMMEDIATE")
            row = session.get(db.Todo, "todo_seed")
            bot_api._apply_todo_patch(session, row, bot_api.TodoPatch.model_validate({"memo": "봇 메모"}), self.principal, FakeRequest("PATCH", "/api/bot/v1/todos/todo_seed"))
            session.commit()
        with db.SessionLocal() as session:
            audit = session.scalar(select(db.AuditLog).where(db.AuditLog.entity_id == "todo_seed"))
            self.assertIsNotNone(audit)
            self.assertEqual(audit.actor_name, "health-coach")
            self.assertIn("memo", audit.changed_fields)

    def test_ui_version_guard_checks_again_inside_write_transaction(self) -> None:
        from backend.main import legacy_version_guard

        with db.SessionLocal.begin() as session:
            row = session.get(db.Todo, "todo_seed")
            row.version = 2
        stale = FakeRequest("PATCH", "/api/todos/todo_seed", {"If-Match": '"todo_seed-v1"'})
        error, _ = legacy_version_guard(stale)
        self.assertEqual(error.status_code, 412)
        current = FakeRequest("PATCH", "/api/todos/todo_seed", {"If-Match": '"todo_seed-v2"'})
        error, expected_token = legacy_version_guard(current)
        self.assertIsNone(error)
        try:
            with db.SessionLocal.begin() as session:
                row = session.get(db.Todo, "todo_seed")
                row.memo = "changed between guard and write"
                row.version += 1
                row.updated_at = db.utc_now_ms()
            race_token = set_expected_version("todos", "todo_seed", 2)
            try:
                with self.assertRaises(StaleStateVersion):
                    update_state(lambda state: state["todos"][0].update({"memo": "stale UI edit"}))
            finally:
                reset_expected_version(race_token)
        finally:
            reset_expected_version(expected_token)

    def test_day_summary_and_openapi_paths(self) -> None:
        payload = bot_api.MealCreate.model_validate({"date": "2026-12-03", "title": "오트밀", "kcal": 380})
        values = bot_api._create_health_values("meals", payload, self.principal)
        with db.SessionLocal() as session:
            session.connection().exec_driver_sql("BEGIN IMMEDIATE")
            bot_api._health_create(session, "meals", values, self.principal, FakeRequest("POST", "/api/bot/v1/meals"))
            session.commit()
        response = bot_api.day_summary(date(2026, 12, 3), self.principal)
        self.assertEqual(response["todos"]["open"], 1)
        self.assertEqual(response["health"]["meals"], 1)
        self.assertEqual(response["health"]["kcal"], 380)
        self.assertIn("/api/bot/v1/meals", self.openapi["paths"])
        self.assertIn("/api/bot/v1/week", self.openapi["paths"])
        from backend.main import app

        route_paths = {route.path for route in app.routes if hasattr(route, "path")}
        self.assertTrue({"/docs", "/redoc", "/openapi.json"}.issubset(route_paths))

    def test_legacy_ui_adapter_persists_only_changed_fields(self) -> None:
        with db.SessionLocal() as session:
            initial_tag_version = session.get(db.Tag, "tag_seed").version
            initial_routine_version = session.get(db.Routine, "routine_seed").version
            initial_diary_version = session.get(db.Diary, "diary_seed").version
            initial_weekly_note_version = session.get(db.WeeklyNote, "2026-W49").version
        actor = set_request_actor("ui", "web", "ui-test-request")
        try:
            result = update_state(lambda state: state["todos"][0].update({"memo": "UI에서 수정"}))
        finally:
            reset_request_actor(actor)
        self.assertEqual(result["todos"][0]["memo"], "UI에서 수정")
        with db.SessionLocal() as session:
            audits = list(session.scalars(select(db.AuditLog).where(db.AuditLog.entity_id == "todo_seed").order_by(db.AuditLog.occurred_at)))
            self.assertEqual(session.get(db.Tag, "tag_seed").version, initial_tag_version)
            self.assertEqual(session.get(db.Routine, "routine_seed").version, initial_routine_version)
            diary = session.get(db.Diary, "diary_seed")
            weekly_note = session.get(db.WeeklyNote, "2026-W49")
            self.assertEqual((diary.text, diary.version), ("기존 일기", initial_diary_version))
            self.assertEqual((weekly_note.text, weekly_note.version), ("기존 주간 메모", initial_weekly_note_version))
        self.assertEqual(audits[-1].actor_type, "ui")
        self.assertEqual(audits[-1].changed_fields, ["memo"])


if __name__ == "__main__":
    unittest.main()
