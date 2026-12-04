from __future__ import annotations

import hashlib
import json as jsonlib
import socket
import threading
import tempfile
import time
import unittest
from datetime import date
from pathlib import Path
from types import SimpleNamespace
from urllib import error as urlerror
from urllib import request as urlrequest

from fastapi import HTTPException
from pydantic import ValidationError
from sqlalchemy import delete, select
import uvicorn

from backend import database as db
from backend import bot_api
from backend.state_store import StaleStateVersion, import_planner_state, read_state, reset_expected_version, reset_request_actor, set_expected_version, set_request_actor, update_state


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


class HttpResult:
    def __init__(self, status_code: int, headers: Any, body: bytes) -> None:
        self.status_code = status_code
        self.headers = headers
        self.text = body.decode("utf-8")

    def json(self) -> Any:
        return jsonlib.loads(self.text)


ALL_SCOPES = {
    "read:summary", "read:todos", "read:health", "read:routines", "read:inbody", "read:diary",
    "write:todos", "write:meals", "write:workouts", "write:routines", "write:inbody",
    "write:health_weeks", "write:weekly_notes", "write:diary",
}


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
        cls.principal = bot_api.BotPrincipal("bot_test", "health-coach", frozenset(ALL_SCOPES))
        from backend.main import app

        cls.app = app
        cls.openapi = app.openapi()
        cls._test_socket = socket.socket()
        cls._test_socket.bind(("127.0.0.1", 0))
        cls._test_socket.listen(16)
        cls.server_port = cls._test_socket.getsockname()[1]
        cls.server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=cls.server_port, log_level="critical", access_log=False))
        cls.server_thread = threading.Thread(target=cls.server.run, kwargs={"sockets": [cls._test_socket]}, daemon=True)
        cls.server_thread.start()
        for _ in range(100):
            if cls.server.started:
                break
            time.sleep(0.05)
        if not cls.server.started:
            raise RuntimeError("test API server did not start")

    def setUp(self) -> None:
        with db.SessionLocal.begin() as session:
            for model in (db.IdempotencyKey, db.AuditLog, db.TodoTag, db.Todo, db.Tag, db.RoutineLog, db.Routine, db.Diary, db.WeeklyNote, db.Meal, db.Workout, db.InBody, db.HealthWeek, db.Prefs, db.BotToken):
                session.execute(delete(model))
            import_planner_state(session, self.seed_state)
            token = "lz_test-token-for-bot-api"
            session.add(db.BotToken(
                id="bot_test", name="health-coach", token_prefix=token[:12],
                token_hash=hashlib.sha256(token.encode()).hexdigest(),
                scopes=sorted(ALL_SCOPES),
                created_at=db.utc_now_ms(),
            ))
            session.add(db.BotToken(
                id="bot_readonly", name="briefing-reader", token_prefix="lz_read_only", token_hash=hashlib.sha256(b"lz_read_only_token").hexdigest(),
                scopes=["read:summary", "read:todos"], created_at=db.utc_now_ms(),
            ))
            no_scope_token = "lz_no_scope-token"
            session.add(db.BotToken(
                id="bot_no_scope", name="no-scope", token_prefix=no_scope_token[:12],
                token_hash=hashlib.sha256(no_scope_token.encode()).hexdigest(),
                scopes=[], created_at=db.utc_now_ms(),
            ))
            session.add(db.BotToken(
                id="bot_revoked", name="retired-bot", token_prefix="lz_retired_to",
                token_hash=hashlib.sha256(b"lz_retired_token_secret").hexdigest(),
                scopes=["read:summary"], created_at=db.utc_now_ms(), revoked_at=db.utc_now_ms(),
            ))

    @classmethod
    def tearDownClass(cls) -> None:
        cls.server.should_exit = True
        cls.server_thread.join(timeout=5)
        cls._test_socket.close()
        db.engine.dispose()
        cls.temp_dir.cleanup()

    def __enter__(self) -> BotApiTests:
        return self

    def __exit__(self, *_args: Any) -> None:
        return None

    def request(self, method: str, path: str, json: Any = None, headers: dict[str, str] | None = None) -> HttpResult:
        data = jsonlib.dumps(json).encode("utf-8") if json is not None else None
        request_headers = dict(headers or {})
        if data is not None:
            request_headers.setdefault("Content-Type", "application/json")
        request = urlrequest.Request(f"http://127.0.0.1:{self.server_port}{path}", data=data, headers=request_headers, method=method)
        try:
            with urlrequest.urlopen(request, timeout=5) as response:
                return HttpResult(response.status, response.headers, response.read())
        except urlerror.HTTPError as response:
            return HttpResult(response.code, response.headers, response.read())

    def get(self, path: str, headers: dict[str, str] | None = None) -> HttpResult:
        return self.request("GET", path, headers=headers)

    def post(self, path: str, json: Any = None, headers: dict[str, str] | None = None) -> HttpResult:
        return self.request("POST", path, json=json, headers=headers)

    def put(self, path: str, json: Any = None, headers: dict[str, str] | None = None) -> HttpResult:
        return self.request("PUT", path, json=json, headers=headers)

    def patch(self, path: str, json: Any = None, headers: dict[str, str] | None = None) -> HttpResult:
        return self.request("PATCH", path, json=json, headers=headers)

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

    def test_each_new_bot_route_checks_authentication_and_scope(self) -> None:
        routes = [
            ("GET", "/api/bot/v1/routines", None),
            ("GET", "/api/bot/v1/routine-logs?from=2026-12-03&to=2026-12-03", None),
            ("PUT", "/api/bot/v1/routines/routine_seed/logs/2026-12-03", {"done": True}),
            ("GET", "/api/bot/v1/inbody", None),
            ("GET", "/api/bot/v1/inbody/missing", None),
            ("POST", "/api/bot/v1/inbody", {"date": "2026-12-03", "title": "checkup"}),
            ("PATCH", "/api/bot/v1/inbody/missing", {"comment": "updated"}),
            ("GET", "/api/bot/v1/health-weeks?from=2026-W49&to=2026-W49", None),
            ("GET", "/api/bot/v1/health-weeks/2026-W49", None),
            ("PUT", "/api/bot/v1/health-weeks/2026-W49", {"summary": "summary", "comment": "comment"}),
            ("GET", "/api/bot/v1/weekly-notes/2026-W49", None),
            ("PUT", "/api/bot/v1/weekly-notes/2026-W49", {"content": "note"}),
            ("GET", "/api/bot/v1/diary?from=2026-12-03&to=2026-12-03", None),
            ("GET", "/api/bot/v1/diary/2026-12-03", None),
            ("PUT", "/api/bot/v1/diary/2026-12-03", {"content": "entry"}),
            ("PATCH", "/api/bot/v1/diary/2026-12-03", {"content": "entry"}),
        ]
        with self as client:
            for method, path, body in routes:
                missing = client.request(method, path, json=body)
                self.assertEqual(missing.status_code, 401, f"{method} {path}: {missing.text}")
                denied = client.request(
                    method,
                    path,
                    json=body,
                    headers={"X-Laze-Token": "lz_no_scope-token"},
                )
                self.assertEqual(denied.status_code, 403, f"{method} {path}: {denied.text}")

    def test_new_routes_round_trip_idempotency_audit_and_ui_state(self) -> None:
        headers = {"X-Laze-Token": "lz_test-token-for-bot-api"}
        with self as client:
            routines = client.get("/api/bot/v1/routines", headers=headers)
            self.assertEqual(routines.status_code, 200)
            self.assertEqual(routines.json()[0]["order"], 0)
            self.assertEqual(routines.json()[0]["id"], "routine_seed")

            logs = client.get("/api/bot/v1/routine-logs?from=2026-12-03&to=2026-12-03", headers=headers)
            self.assertTrue(logs.json()[0]["done"])
            routine_etag = logs.json()[0]["etag"]
            missing_match = client.put(
                "/api/bot/v1/routines/routine_seed/logs/2026-12-03",
                json={"done": False},
                headers=headers,
            )
            self.assertEqual(missing_match.status_code, 428)
            check = client.put(
                "/api/bot/v1/routines/routine_seed/logs/2026-12-03",
                json={"done": False},
                headers=headers | {"If-Match": routine_etag, "Idempotency-Key": "routine-log-update"},
            )
            self.assertEqual(check.status_code, 200)
            self.assertFalse(check.json()["done"])
            replay = client.put(
                "/api/bot/v1/routines/routine_seed/logs/2026-12-03",
                json={"done": False},
                headers=headers | {"If-Match": routine_etag, "Idempotency-Key": "routine-log-update"},
            )
            self.assertEqual(replay.headers["Idempotent-Replay"], "true")
            self.assertEqual(replay.json(), check.json())
            stale = client.put(
                "/api/bot/v1/routines/routine_seed/logs/2026-12-03",
                json={"done": True},
                headers=headers | {"If-Match": routine_etag},
            )
            self.assertEqual(stale.status_code, 412)
            day = client.get("/api/bot/v1/day?date=2026-12-03", headers=headers).json()
            self.assertEqual(day["routines"]["done"], 0)
            self.assertFalse(day["routines"]["items"][0]["done"])

            inbody_payload = {
                "date": "2026-12-03",
                "title": "checkup",
                "metrics": {"weightKg": 70.4, "fatPct": 21.2},
                "externalId": "health-coach:inbody:one",
            }
            created = client.post(
                "/api/bot/v1/inbody",
                json=inbody_payload,
                headers=headers | {"Idempotency-Key": "inbody-create"},
            )
            self.assertEqual(created.status_code, 201)
            self.assertEqual(created.json()["metrics"]["weightKg"], 70.4)
            replay = client.post(
                "/api/bot/v1/inbody",
                json=inbody_payload,
                headers=headers | {"Idempotency-Key": "inbody-create"},
            )
            self.assertEqual(replay.headers["Idempotent-Replay"], "true")
            self.assertEqual(replay.json(), created.json())
            self.assertEqual(len(client.get("/api/bot/v1/inbody?from=2026-12-03&to=2026-12-03", headers=headers).json()), 1)
            self.assertEqual(client.get(f"/api/bot/v1/inbody/{created.json()['id']}", headers=headers).status_code, 200)
            conflict = client.post(
                "/api/bot/v1/inbody",
                json=inbody_payload | {"title": "different"},
                headers=headers | {"Idempotency-Key": "inbody-conflict"},
            )
            self.assertEqual(conflict.status_code, 409)
            patched = client.patch(
                f"/api/bot/v1/inbody/{created.json()['id']}",
                json={"comment": "weekly check", "metrics": {"muscleKg": 31.1}},
                headers=headers | {"If-Match": created.headers["ETag"], "Idempotency-Key": "inbody-patch"},
            )
            self.assertEqual(patched.status_code, 200)
            patch_replay = client.patch(
                f"/api/bot/v1/inbody/{created.json()['id']}",
                json={"comment": "weekly check", "metrics": {"muscleKg": 31.1}},
                headers=headers | {"If-Match": created.headers["ETag"], "Idempotency-Key": "inbody-patch"},
            )
            self.assertEqual(patch_replay.headers["Idempotent-Replay"], "true")
            self.assertEqual(patch_replay.json(), patched.json())
            stale = client.patch(
                f"/api/bot/v1/inbody/{created.json()['id']}",
                json={"comment": "stale"},
                headers=headers | {"If-Match": created.headers["ETag"]},
            )
            self.assertEqual(stale.status_code, 412)

            self.assertEqual(client.get("/api/bot/v1/health-weeks?from=2026-W49&to=2026-W49", headers=headers).json(), [])
            missing_week = client.get("/api/bot/v1/health-weeks/2026-W49", headers=headers)
            self.assertEqual(missing_week.json()["version"], 0)
            health_week = client.put(
                "/api/bot/v1/health-weeks/2026-W49",
                json={"summary": "walked regularly", "comment": "rested well"},
                headers=headers | {"Idempotency-Key": "health-week-create"},
            )
            self.assertEqual(health_week.status_code, 201)
            health_week_replay = client.put(
                "/api/bot/v1/health-weeks/2026-W49",
                json={"summary": "walked regularly", "comment": "rested well"},
                headers=headers | {"Idempotency-Key": "health-week-create"},
            )
            self.assertEqual(health_week_replay.headers["Idempotent-Replay"], "true")
            self.assertEqual(health_week_replay.json(), health_week.json())
            self.assertEqual(client.get("/api/bot/v1/health-weeks/2026-W49", headers=headers).json()["summary"], "walked regularly")
            current_week = client.get("/api/bot/v1/health-weeks/2026-W49", headers=headers)
            updated_week = client.put(
                "/api/bot/v1/health-weeks/2026-W49",
                json={"summary": "more movement", "comment": "rested well"},
                headers=headers | {"If-Match": current_week.headers["ETag"], "Idempotency-Key": "health-week-update"},
            )
            week_replay = client.put(
                "/api/bot/v1/health-weeks/2026-W49",
                json={"summary": "more movement", "comment": "rested well"},
                headers=headers | {"If-Match": current_week.headers["ETag"], "Idempotency-Key": "health-week-update"},
            )
            self.assertEqual(week_replay.headers["Idempotent-Replay"], "true")
            self.assertEqual(week_replay.json(), updated_week.json())
            stale = client.put(
                "/api/bot/v1/health-weeks/2026-W49",
                json={"summary": "stale", "comment": "rested well"},
                headers=headers | {"If-Match": missing_week.headers["ETag"]},
            )
            self.assertEqual(stale.status_code, 412)

            note = client.get("/api/bot/v1/weekly-notes/2026-W49", headers=headers)
            self.assertEqual(note.json()["content"], "기존 주간 메모")
            self.assertEqual(client.get("/api/bot/v1/week?week=2026-W49", headers=headers).json()["weeklyNote"]["content"], "기존 주간 메모")
            saved_note = client.put(
                "/api/bot/v1/weekly-notes/2026-W49",
                json={"content": "bot weekly note"},
                headers=headers | {"If-Match": note.headers["ETag"], "Idempotency-Key": "weekly-note-update"},
            )
            note_replay = client.put(
                "/api/bot/v1/weekly-notes/2026-W49",
                json={"content": "bot weekly note"},
                headers=headers | {"If-Match": note.headers["ETag"], "Idempotency-Key": "weekly-note-update"},
            )
            self.assertEqual(note_replay.headers["Idempotent-Replay"], "true")
            self.assertEqual(note_replay.json(), saved_note.json())
            stale = client.put(
                "/api/bot/v1/weekly-notes/2026-W49",
                json={"content": "stale note"},
                headers=headers | {"If-Match": note.headers["ETag"]},
            )
            self.assertEqual(stale.status_code, 412)

            diary_day = client.get("/api/bot/v1/diary/2026-12-03", headers=headers)
            self.assertEqual(len(diary_day.json()["entries"]), 1)
            diary = client.put(
                "/api/bot/v1/diary/2026-12-03",
                json={"content": "**bot** diary"},
                headers=headers | {"Idempotency-Key": "diary-create"},
            )
            self.assertEqual(diary.status_code, 201)
            diary_replay = client.put(
                "/api/bot/v1/diary/2026-12-03",
                json={"content": "**bot** diary"},
                headers=headers | {"Idempotency-Key": "diary-create"},
            )
            self.assertEqual(diary_replay.headers["Idempotent-Replay"], "true")
            self.assertEqual(diary_replay.json(), diary.json())
            diary_day = client.get("/api/bot/v1/diary/2026-12-03", headers=headers).json()
            self.assertEqual(len(diary_day["entries"]), 2)
            self.assertEqual(diary_day["entries"][0]["content"], "기존 일기")
            self.assertEqual(len(client.get("/api/bot/v1/diary?from=2026-12-03&to=2026-12-03", headers=headers).json()), 2)
            replaced = client.put(
                "/api/bot/v1/diary/2026-12-03",
                json={"content": "**updated** diary"},
                headers=headers | {"If-Match": diary.headers["ETag"], "Idempotency-Key": "diary-replace"},
            )
            replace_replay = client.put(
                "/api/bot/v1/diary/2026-12-03",
                json={"content": "**updated** diary"},
                headers=headers | {"If-Match": diary.headers["ETag"], "Idempotency-Key": "diary-replace"},
            )
            self.assertEqual(replace_replay.headers["Idempotent-Replay"], "true")
            self.assertEqual(replace_replay.json(), replaced.json())
            stale = client.put(
                "/api/bot/v1/diary/2026-12-03",
                json={"content": "stale"},
                headers=headers | {"If-Match": diary.headers["ETag"]},
            )
            self.assertEqual(stale.status_code, 412)
            patched_diary = client.patch(
                "/api/bot/v1/diary/2026-12-03",
                json={"content": "**patched** diary"},
                headers=headers | {"If-Match": replaced.headers["ETag"], "Idempotency-Key": "diary-patch"},
            )
            patch_replay = client.patch(
                "/api/bot/v1/diary/2026-12-03",
                json={"content": "**patched** diary"},
                headers=headers | {"If-Match": replaced.headers["ETag"], "Idempotency-Key": "diary-patch"},
            )
            self.assertEqual(patch_replay.headers["Idempotent-Replay"], "true")
            self.assertEqual(patch_replay.json(), patched_diary.json())
            stale = client.patch(
                "/api/bot/v1/diary/2026-12-03",
                json={"content": "stale"},
                headers=headers | {"If-Match": replaced.headers["ETag"]},
            )
            self.assertEqual(stale.status_code, 412)

        state = read_state()
        self.assertFalse(state["routineLogs"]["2026-12-03"]["routine_seed"])
        self.assertEqual(state["healthWeeks"]["2026-W49"]["summary"], "more movement")
        self.assertEqual(state["weeklyNotes"]["2026-W49"]["text"], "bot weekly note")
        self.assertEqual(len(state["diaries"]["2026-12-03"]), 2)
        self.assertEqual(state["inbody"][0]["metrics"]["weightKg"], 70.4)
        with db.SessionLocal() as session:
            audits = list(session.scalars(select(db.AuditLog).where(db.AuditLog.actor_name == "health-coach")))
            for entity_type in ("routine_log", "inbody", "health_week", "weekly_note", "diary"):
                entry = next(row for row in audits if row.entity_type == entity_type)
                self.assertEqual(entry.actor_type, "bot")
                self.assertTrue(entry.changed_fields)
                self.assertTrue(all(isinstance(field, str) for field in entry.changed_fields))
                self.assertNotIn("**bot** diary", str(entry.changed_fields))

    def test_bot_token_listing_is_read_only_and_contains_no_secret_fields(self) -> None:
        from scripts.manage_bot_tokens import AVAILABLE_SCOPES

        self.assertTrue(ALL_SCOPES.issubset(AVAILABLE_SCOPES))
        with self as client:
            response = client.get("/api/bot-tokens")
        self.assertEqual(response.status_code, 200)
        tokens = response.json()
        self.assertEqual({row["name"] for row in tokens}, {"health-coach", "briefing-reader", "no-scope", "retired-bot"})
        self.assertTrue(all(row["expires_at"] is None for row in tokens))
        self.assertFalse(next(row for row in tokens if row["name"] == "health-coach")["revoked"])
        self.assertTrue(next(row for row in tokens if row["name"] == "retired-bot")["revoked"])
        expected_fields = {"name", "scopes", "created_at", "last_used_at", "expires_at", "revoked", "revoked_at"}
        self.assertTrue(all(set(row) == expected_fields for row in tokens))
        serialized = response.text
        for secret_field in ("token_hash", "token_prefix", "token_secret", "lz_test-token-for-bot-api", "lz_retired_token_secret"):
            self.assertNotIn(secret_field, serialized)

    def test_new_route_range_and_iso_week_validation(self) -> None:
        headers = {"X-Laze-Token": "lz_test-token-for-bot-api"}
        with self as client:
            long_range = client.get(
                "/api/bot/v1/routine-logs?from=2026-01-01&to=2026-04-04",
                headers=headers,
            )
            self.assertEqual(long_range.status_code, 422)
            invalid_week = client.get("/api/bot/v1/health-weeks/2026-W54", headers=headers)
            self.assertEqual(invalid_week.status_code, 422)


if __name__ == "__main__":
    unittest.main()
