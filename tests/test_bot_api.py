from __future__ import annotations

import hashlib
import asyncio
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
from urllib import parse as urlparse
from urllib import request as urlrequest
from unittest.mock import patch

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
        cls.original_state_path = db.STATE_PATH
        db.configure_database(Path(cls.temp_dir.name) / "test.sqlite3")
        db.STATE_PATH = Path(cls.temp_dir.name) / "planner.json"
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
        db.STATE_PATH = cls.original_state_path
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

    def test_ui_multiday_dates_persist_across_reads(self) -> None:
        response = self.patch("/api/todos/todo_seed", {"date": "2027-01-09", "startTime": None, "endDate": "2027-01-10", "endTime": None}, {"If-Match": '"todo_seed-v1"'})
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(response.json()["endDate"], "2027-01-10")
        state = self.get("/api/state").json()
        todo = next(item for item in state["todos"] if item["id"] == "todo_seed")
        self.assertEqual((todo["date"], todo["endDate"]), ("2027-01-09", "2027-01-10"))
        headers = {"X-Laze-Token": "lz_test-token-for-bot-api"}
        entries = self.get("/api/bot/v1/todos?from=2027-01-10&to=2027-01-10", headers=headers).json()
        self.assertEqual(next(item for item in entries if item["id"] == "todo_seed")["endDate"], "2027-01-10")
        summary = self.get("/api/bot/v1/day?date=2027-01-10", headers=headers).json()
        self.assertTrue(any(item["id"] == "todo_seed" for item in summary["todos"]["items"]))
        response = self.patch("/api/todos/todo_seed", {"startTime": "19:00", "endTime": "00:00"}, {"If-Match": '"todo_seed-v2"'})
        self.assertEqual(response.status_code, 200, response.text)
        entries = self.get("/api/bot/v1/todos?from=2027-01-10&to=2027-01-10", headers=headers).json()
        self.assertFalse(any(item["id"] == "todo_seed" for item in entries))
        summary = self.get("/api/bot/v1/day?date=2027-01-09", headers=headers).json()
        self.assertTrue(any(item["id"] == "todo_seed" for item in summary["todos"]["items"]))
        changed = self.patch("/api/bot/v1/todos/todo_seed", {"startTime": "20:00", "durationMin": 60}, headers | {"If-Match": '"todo_seed-v3"'})
        self.assertEqual(changed.status_code, 200, changed.text)
        self.assertIsNone(changed.json()["endDate"])
        self.assertIsNone(changed.json()["endTime"])

    def test_meal_items_round_trip(self) -> None:
        headers = {"X-Laze-Token": "lz_test-token-for-bot-api"}
        path = "/api/bot/v1/meals"
        items = [{"name": "불고기", "kcal": 600, "kind": "food"},
                 {"name": "밥", "kcal": 250, "kind": "food"},
                 {"name": None, "kcal": 100, "kind": "adjustment"}]
        payload = {"date": "2026-12-03", "mealType": "저녁", "title": "한우리 세트", "kcal": 950, "items": items, "externalId": "meal-items-test"}
        created = self.post(path, payload, headers | {"Idempotency-Key": "meal-items"})
        self.assertEqual(created.status_code, 201, created.text)
        meal = created.json()
        self.assertEqual(meal["kcal"], 950)
        self.assertEqual([(item["name"], item["kcal"], item["kind"]) for item in meal["items"]],
                         [(item["name"], item["kcal"], item["kind"]) for item in items])
        replay = self.post(path, payload, headers | {"Idempotency-Key": "meal-items"})
        self.assertEqual(replay.json(), meal)
        self.assertEqual(replay.headers["Idempotent-Replay"], "true")
        self.assertEqual(self.post(path, payload, headers).status_code, 200)
        changed_items = [items[0] | {"kcal": 599}, items[1], items[2] | {"kcal": 101}]
        self.assertEqual(self.post(path, payload | {"items": changed_items}, headers).status_code, 409)
        schemas = self.openapi["components"]["schemas"]
        self.assertIn("items", schemas["MealCreate"]["properties"])
        self.assertIn("items", schemas["MealPatch"]["properties"])
        url = f"{path}/{meal['id']}"
        self.assertEqual(self.get(url, headers).json()["items"], meal["items"])
        self.assertEqual(self.get(path, headers).json()[0]["items"], meal["items"])
        self.assertEqual(self.get("/api/meals?date=2026-12-03").json()[0]["items"], meal["items"])
        updated = self.patch(url, {"comment": "메모"}, headers | {"If-Match": created.headers["ETag"]})
        self.assertEqual(updated.json()["items"], meal["items"])
        self.assertEqual(self.patch(url, {"items": []}, headers | {"If-Match": created.headers["ETag"]}).status_code, 412)
        replacement = [{"name": "김밥", "kcal": 400, "kind": "food"}]
        updated = self.patch(url, {"items": replacement}, headers | {"If-Match": updated.headers["ETag"]})
        self.assertEqual(updated.status_code, 200, updated.text)
        self.assertEqual(updated.json()["items"][0]["name"], "김밥")
        self.assertEqual(updated.json()["kcal"], 400)
        invalid = self.patch(url, {"items": [{"name": "김밥", "kcal": 400, "kind": "invalid"}]}, headers | {"If-Match": updated.headers["ETag"]})
        self.assertEqual(invalid.status_code, 422)
        cleared = self.patch(url, {"items": []}, headers | {"If-Match": updated.headers["ETag"]})
        self.assertEqual(cleared.status_code, 200, cleared.text)
        self.assertEqual(cleared.json()["items"], [])
        self.assertEqual(self.get("/api/meals?date=2026-12-03").json()[0]["items"], [])
        deleted = self.request("DELETE", url, headers=headers | {"If-Match": cleared.headers["ETag"]})
        self.assertEqual(deleted.status_code, 200)
        self.assertEqual(self.get(url + "?includeDeleted=true", headers).json()["items"], [])
        self.assertEqual(self.get(path + "?includeDeleted=true", headers).json()[0]["items"], [])
        with db.SessionLocal() as session:
            logs = list(session.scalars(select(db.AuditLog).where(db.AuditLog.entity_id == meal["id"])))
            self.assertTrue(any("items" in log.changed_fields for log in logs))

        legacy = self.post(path, {"date": "2026-12-04", "title": "간식", "kcal": 120}, headers)
        self.assertEqual(legacy.status_code, 201, legacy.text)
        self.assertEqual(legacy.json()["items"], [])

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
        self.assertIn("/api/bot/v1/tags", self.openapi["paths"])
        self.assertIn("/api/bot/v1/tags/{tag_id}", self.openapi["paths"])
        from backend.main import app

        route_paths = {route.path for route in app.routes if hasattr(route, "path")}
        self.assertTrue({"/docs", "/redoc", "/openapi.json"}.issubset(route_paths))

    def test_tag_create_filter_and_delete_keeps_todos(self) -> None:
        headers = {"X-Laze-Token": "lz_test-token-for-bot-api"}
        with self as client:
            created = client.post(
                "/api/bot/v1/tags",
                {"name": "LH하남", "color": "sky", "memo": "공고", "externalId": "tag:lh-hanam"},
                headers | {"Idempotency-Key": "create-lh-hanam"},
            )
            self.assertEqual(created.status_code, 201, created.text)
            tag = created.json()
            self.assertEqual(tag["name"], "LH하남")
            self.assertEqual(tag["color"], "sky")
            self.assertFalse(tag["archived"])
            self.assertEqual(tag["order"], 1)
            replay = client.post(
                "/api/bot/v1/tags",
                {"name": "LH하남", "color": "sky", "memo": "공고", "externalId": "tag:lh-hanam"},
                headers | {"Idempotency-Key": "create-lh-hanam"},
            )
            self.assertEqual(replay.headers.get("Idempotent-Replay"), "true")
            self.assertEqual(replay.json(), tag)
            conflict = client.post("/api/bot/v1/tags", {"name": "LH하남", "color": "rose"}, headers)
            self.assertEqual(conflict.status_code, 409, conflict.text)

            todo = client.post(
                "/api/bot/v1/todos",
                {"title": "서류 제출", "date": "2026-12-21", "tagIds": [tag["id"]], "externalId": "todo:lh-docs"},
                headers | {"Idempotency-Key": "todo-lh-docs"},
            )
            self.assertEqual(todo.status_code, 201, todo.text)
            by_name = client.get("/api/bot/v1/todos?" + urlparse.urlencode({"tagName": "LH하남", "done": "false"}), headers)
            self.assertEqual(by_name.status_code, 200, by_name.text)
            self.assertEqual({row["id"] for row in by_name.json()}, {todo.json()["id"]})
            by_id = client.get(f"/api/bot/v1/todos?tagId={tag['id']}", headers)
            self.assertEqual({row["id"] for row in by_id.json()}, {todo.json()["id"]})
            seed_only = client.get("/api/bot/v1/todos?" + urlparse.urlencode({"tagName": "프로젝트"}), headers)
            self.assertEqual({row["id"] for row in seed_only.json()}, {"todo_seed"})
            missing = client.get("/api/bot/v1/todos?" + urlparse.urlencode({"tagName": "없는태그"}), headers)
            self.assertEqual(missing.status_code, 404)
            mismatch = client.get("/api/bot/v1/todos?" + urlparse.urlencode({"tagId": tag["id"], "tagName": "프로젝트"}), headers)
            self.assertEqual(mismatch.status_code, 422)

            multi_tag_todo = client.post(
                "/api/bot/v1/todos",
                {"title": "공통 일정", "date": "2026-12-21", "tagIds": [tag["id"], "tag_seed"], "primaryTagId": tag["id"]},
                headers,
            )
            self.assertEqual(multi_tag_todo.status_code, 201, multi_tag_todo.text)
            listed = client.get("/api/bot/v1/tags", headers)
            self.assertEqual(listed.status_code, 200)
            self.assertTrue(any(row["id"] == tag["id"] for row in listed.json()))
            fetched = client.get(f"/api/bot/v1/tags/{tag['id']}", headers)
            self.assertEqual(fetched.status_code, 200)
            etag = fetched.headers["ETag"]
            denied_match = client.request("DELETE", f"/api/bot/v1/tags/{tag['id']}", headers=headers)
            self.assertEqual(denied_match.status_code, 428)
            stale_match = client.request("DELETE", f"/api/bot/v1/tags/{tag['id']}", headers=headers | {"If-Match": '"stale"'})
            self.assertEqual(stale_match.status_code, 412)
            deleted = client.request(
                "DELETE",
                f"/api/bot/v1/tags/{tag['id']}",
                headers=headers | {"If-Match": etag, "Idempotency-Key": "delete-lh-hanam"},
            )
            self.assertEqual(deleted.status_code, 200, deleted.text)
            self.assertEqual(deleted.json(), {"ok": True, "id": tag["id"]})
            replay_delete = client.request(
                "DELETE",
                f"/api/bot/v1/tags/{tag['id']}",
                headers=headers | {"If-Match": etag, "Idempotency-Key": "delete-lh-hanam"},
            )
            self.assertEqual(replay_delete.headers.get("Idempotent-Replay"), "true")
            self.assertEqual(replay_delete.json(), deleted.json())

            kept = client.get(f"/api/bot/v1/todos/{todo.json()['id']}", headers)
            self.assertEqual(kept.status_code, 200, kept.text)
            self.assertEqual(kept.json()["tagIds"], [])
            self.assertIsNone(kept.json()["primaryTagId"])
            multi_tag_kept = client.get(f"/api/bot/v1/todos/{multi_tag_todo.json()['id']}", headers)
            self.assertEqual(multi_tag_kept.status_code, 200, multi_tag_kept.text)
            self.assertEqual(multi_tag_kept.json()["tagIds"], ["tag_seed"])
            self.assertEqual(multi_tag_kept.json()["primaryTagId"], "tag_seed")
            self.assertEqual(multi_tag_kept.json()["version"], multi_tag_todo.json()["version"] + 1)
            self.assertEqual(client.get(f"/api/bot/v1/tags/{tag['id']}", headers).status_code, 404)
            seed = client.get("/api/bot/v1/todos/todo_seed", headers)
            self.assertEqual(seed.json()["tagIds"], ["tag_seed"])
            self.assertEqual(seed.json()["primaryTagId"], "tag_seed")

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
            ("GET", "/api/bot/v1/tags", None),
            ("GET", "/api/bot/v1/tags/tag_seed", None),
            ("POST", "/api/bot/v1/tags", {"name": "새태그"}),
            ("DELETE", "/api/bot/v1/tags/tag_seed", None),
            ("GET", "/api/bot/v1/todos?tagName=%ED%94%84%EB%A1%9C%EC%A0%9D%ED%8A%B8", None),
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

    def _insert_trash_records(self) -> None:
        item_date = date(2026, 12, 3)
        with db.SessionLocal.begin() as session:
            session.add_all([
                db.Meal(id="meal_trash", date=item_date, title="식단 기록", meal_type="점심", source="ui"),
                db.Workout(id="workout_trash", date=item_date, title="운동 기록", source="ui"),
                db.InBody(id="inbody_trash", date=item_date, title="인바디 기록", source="ui"),
                db.Diary(id="diary_trash", date=item_date, text="다이어리 기록", created_at=db.utc_now_ms(), updated_at=db.utc_now_ms(), version=1),
            ])

    def test_bot_trash_delete_restore_round_trip_for_every_resource(self) -> None:
        self._insert_trash_records()
        headers = {"X-Laze-Token": "lz_test-token-for-bot-api"}
        resources = [
            ("todos", "todo", "todo_seed", "/api/bot/v1/todos", "/api/bot/v1/todos/todo_seed", "write:todos"),
            ("meals", "meal", "meal_trash", "/api/bot/v1/meals", "/api/bot/v1/meals/meal_trash", "write:meals"),
            ("workouts", "workout", "workout_trash", "/api/bot/v1/workouts", "/api/bot/v1/workouts/workout_trash", "write:workouts"),
            ("inbody", "inbody", "inbody_trash", "/api/bot/v1/inbody", "/api/bot/v1/inbody/inbody_trash", "write:inbody"),
            ("diary", "diary", "diary_trash", "/api/bot/v1/diary", "/api/bot/v1/diary/diary_trash", "write:diary"),
        ]
        with self as client:
            for resource, entity, item_id, list_path, item_path, _scope in resources:
                current = client.get(item_path, headers=headers)
                self.assertEqual(current.status_code, 200, current.text)
                current_etag = current.headers.get("ETag") or current.json()["etag"]
                deleted = client.request("DELETE", item_path, headers=headers | {"If-Match": current_etag, "Idempotency-Key": f"delete-{entity}"})
                self.assertEqual(deleted.status_code, 200, deleted.text)
                self.assertIsNotNone(deleted.json()["deletedAt"])
                self.assertEqual(deleted.headers["ETag"], f'"{item_id}-v2"')
                self.assertNotIn(item_id, {row.get("id") for row in client.get(list_path, headers=headers).json() if isinstance(row, dict)})
                listed_deleted = client.get(list_path + "?includeDeleted=true", headers=headers)
                self.assertIn(item_id, {row["id"] for row in listed_deleted.json()})
                self.assertEqual(client.get(item_path, headers=headers).status_code, 404)
                visible_deleted = client.get(item_path + "?includeDeleted=true", headers=headers)
                self.assertEqual(visible_deleted.status_code, 200)
                self.assertIsNotNone(visible_deleted.json()["deletedAt"])
                restored = client.post(item_path + "/restore", headers=headers | {"If-Match": deleted.headers["ETag"], "Idempotency-Key": f"restore-{entity}"})
                self.assertEqual(restored.status_code, 200, restored.text)
                self.assertNotIn("deletedAt", restored.json())
                self.assertIn(item_id, {row["id"] for row in client.get(list_path, headers=headers).json()})
                with db.SessionLocal() as session:
                    audit_rows = list(session.scalars(select(db.AuditLog).where(db.AuditLog.entity_type == entity, db.AuditLog.entity_id == item_id).order_by(db.AuditLog.occurred_at)))
                self.assertEqual(sorted(row.action for row in audit_rows), ["delete", "restore"])
                self.assertTrue(all(row.actor_type == "bot" and row.actor_name == "health-coach" for row in audit_rows))

    def test_bot_trash_auth_scope_stale_match_and_idempotent_replay(self) -> None:
        paths = [
            "/api/bot/v1/todos/todo_seed", "/api/bot/v1/meals/meal_trash",
            "/api/bot/v1/workouts/workout_trash", "/api/bot/v1/inbody/inbody_trash",
            "/api/bot/v1/diary/diary_trash",
        ]
        self._insert_trash_records()
        with self as client:
            for path in paths:
                for method, target in (("DELETE", path), ("POST", path + "/restore")):
                    self.assertEqual(client.request(method, target).status_code, 401)
                    self.assertEqual(client.request(method, target, headers={"X-Laze-Token": "lz_no_scope-token"}).status_code, 403)

            headers = {"X-Laze-Token": "lz_test-token-for-bot-api"}
            stale_delete = client.request("DELETE", paths[0], headers=headers | {"If-Match": '"todo_seed-v0"'})
            self.assertEqual(stale_delete.status_code, 412)
            deleted = client.request("DELETE", paths[0], headers=headers | {"If-Match": '"todo_seed-v1"', "Idempotency-Key": "trash-delete-replay"})
            replay = client.request("DELETE", paths[0], headers=headers | {"If-Match": '"todo_seed-v1"', "Idempotency-Key": "trash-delete-replay"})
            self.assertEqual(deleted.status_code, 200)
            self.assertEqual(replay.headers["Idempotent-Replay"], "true")
            self.assertEqual(replay.json(), deleted.json())
            stale_restore = client.post(paths[0] + "/restore", headers=headers | {"If-Match": '"todo_seed-v1"'})
            self.assertEqual(stale_restore.status_code, 412)
            restored = client.post(paths[0] + "/restore", headers=headers | {"If-Match": deleted.headers["ETag"], "Idempotency-Key": "trash-restore-replay"})
            restore_replay = client.post(paths[0] + "/restore", headers=headers | {"If-Match": deleted.headers["ETag"], "Idempotency-Key": "trash-restore-replay"})
            self.assertEqual(restored.status_code, 200)
            self.assertEqual(restore_replay.headers["Idempotent-Replay"], "true")
            self.assertEqual(restore_replay.json(), restored.json())
            with db.SessionLocal() as session:
                audits = list(session.scalars(select(db.AuditLog).where(db.AuditLog.entity_type == "todo", db.AuditLog.entity_id == "todo_seed")))
            self.assertEqual(sorted(row.action for row in audits), ["delete", "restore"])

    def test_bot_trash_is_excluded_from_day_and_week_summaries(self) -> None:
        self._insert_trash_records()
        headers = {"X-Laze-Token": "lz_test-token-for-bot-api"}
        with self as client:
            todo_etag = client.get("/api/bot/v1/todos/todo_seed", headers=headers).headers["ETag"]
            client.request("DELETE", "/api/bot/v1/todos/todo_seed", headers=headers | {"If-Match": todo_etag})
            meal_etag = client.get("/api/bot/v1/meals/meal_trash", headers=headers).headers["ETag"]
            client.request("DELETE", "/api/bot/v1/meals/meal_trash", headers=headers | {"If-Match": meal_etag})
            day = client.get("/api/bot/v1/day?date=2026-12-03", headers=headers).json()
            week = client.get("/api/bot/v1/week?week=2026-W49", headers=headers).json()
        self.assertEqual(day["todos"]["open"], 0)
        self.assertEqual(day["health"]["meals"], 0)
        self.assertEqual(next(row for row in week["days"] if row["date"] == "2026-12-03")["openTodos"], 0)
        self.assertEqual(next(row for row in week["days"] if row["date"] == "2026-12-03")["kcal"], 0)

    def test_ui_purge_requires_current_trash_item(self) -> None:
        self._insert_trash_records()
        models = {"todo": db.Todo, "meal": db.Meal, "workout": db.Workout, "inbody": db.InBody, "diary": db.Diary}
        with self as client:
            path = "/api/trash/todo/todo_seed"
            self.assertEqual(client.request("DELETE", path, headers={"If-Match": '"todo_seed-v1"'}).status_code, 404)
            with db.SessionLocal.begin() as session:
                for kind, model in models.items():
                    item = session.get(model, "todo_seed" if kind == "todo" else kind + "_trash")
                    item.deleted_at = db.utc_now_ms()
                    item.version += 1
            self.assertEqual(client.request("DELETE", path).status_code, 428)
            self.assertEqual(client.request("DELETE", path, headers={"If-Match": '"todo_seed-v1"'}).status_code, 412)
            entries = client.get("/api/trash").json()
            self.assertEqual(len(entries), 5)
            for entry in entries:
                url = f"/api/trash/{entry['type']}/{entry['id']}"
                headers = {"If-Match": f'"{entry["id"]}-v{entry["version"]}"'}
                self.assertEqual(client.request("DELETE", url, headers=headers).status_code, 200)
                self.assertEqual(client.post(url + "/restore").status_code, 404)
            self.assertEqual(client.get("/api/trash").json(), [])
            with db.SessionLocal() as session:
                self.assertIsNotNone(session.get(db.Tag, "tag_seed"))
                self.assertEqual(len(session.scalars(select(db.AuditLog).where(db.AuditLog.action == "purge")).all()), 5)

    def test_purge_deletes_unshared_photos_and_preserves_shared_photos(self) -> None:
        self._insert_trash_records()
        with tempfile.TemporaryDirectory() as media_dir, patch("backend.main.MEDIA_DIR", Path(media_dir)):
            unique = "a" * 32 + ".png"
            shared = "b" * 32 + ".jpg"
            for name in (unique, shared):
                (Path(media_dir) / name).write_bytes(b"photo")
            with db.SessionLocal.begin() as session:
                meal = session.get(db.Meal, "meal_trash")
                meal.photos = [{"url": "/media/" + unique}, {"url": "/media/" + shared}]
                meal.deleted_at = db.utc_now_ms()
                workout = session.get(db.Workout, "workout_trash")
                workout.photos = [{"url": "/media/" + shared}]
            with self as client:
                path = "/api/trash/meal/meal_trash"
                with patch.object(Path, "unlink", side_effect=PermissionError("locked")):
                    self.assertEqual(client.request("DELETE", path, headers={"If-Match": '"meal_trash-v1"'}).status_code, 500)
                with db.SessionLocal() as session:
                    self.assertIsNotNone(session.get(db.Meal, "meal_trash"))
                self.assertEqual(client.request("DELETE", path, headers={"If-Match": '"meal_trash-v1"'}).status_code, 200)
                self.assertFalse((Path(media_dir) / unique).exists())
                self.assertTrue((Path(media_dir) / shared).exists())
                self.assertEqual(client.get("/media/" + shared).status_code, 200)

    def test_purge_restores_all_photos_if_second_delete_fails(self) -> None:
        self._insert_trash_records()
        with tempfile.TemporaryDirectory() as media_dir, patch("backend.main.MEDIA_DIR", Path(media_dir)):
            names = ["a" * 32 + ".png", "b" * 32 + ".jpg"]
            for name in names:
                (Path(media_dir) / name).write_bytes(name.encode())
            with db.SessionLocal.begin() as session:
                meal = session.get(db.Meal, "meal_trash")
                meal.photos = [{"url": "/media/" + name} for name in names]
                meal.deleted_at = db.utc_now_ms()
            original_unlink = Path.unlink

            def fail_second(path: Path, *args: Any, **kwargs: Any) -> None:
                if path.name == names[1]:
                    raise PermissionError("locked")
                original_unlink(path, *args, **kwargs)

            with self as client:
                url = "/api/trash/meal/meal_trash"
                headers = {"If-Match": '"meal_trash-v1"'}
                with patch.object(Path, "unlink", fail_second):
                    self.assertEqual(client.request("DELETE", url, headers=headers).status_code, 500)
                for name in names:
                    self.assertEqual((Path(media_dir) / name).read_bytes(), name.encode())
                    self.assertEqual(client.get("/media/" + name).status_code, 200)
                with db.SessionLocal() as session:
                    self.assertIsNotNone(session.get(db.Meal, "meal_trash"))
                self.assertEqual(client.request("DELETE", url, headers=headers).status_code, 200)
                self.assertTrue(all(not (Path(media_dir) / name).exists() for name in names))

    def test_startup_recovers_interrupted_purge_and_retries_failed_recovery(self) -> None:
        from backend.main import lifespan

        self._insert_trash_records()
        with tempfile.TemporaryDirectory() as media_dir, patch("backend.main.MEDIA_DIR", Path(media_dir)), patch("backend.main.database.ensure_database_ready"):
            name = "a" * 32 + ".png"
            removed_name = "b" * 32 + ".jpg"
            incomplete_name = "c" * 32 + ".png"
            with db.SessionLocal.begin() as session:
                meal = session.get(db.Meal, "meal_trash")
                meal.photos = [{"url": "/media/" + name}, {"url": "/media/" + incomplete_name}]
                meal.deleted_at = db.utc_now_ms()
            ready = Path(media_dir) / "purge-v2-ready"
            ready.mkdir()
            (ready / "ready").touch()
            (ready / name).write_bytes(b"original")
            (ready / removed_name).write_bytes(b"deleted")
            incomplete = Path(media_dir) / "purge-v2-incomplete"
            incomplete.mkdir()
            (incomplete / incomplete_name).write_bytes(b"partial")
            (Path(media_dir) / incomplete_name).write_bytes(b"intact")

            async def start() -> None:
                async with lifespan(self.app):
                    pass

            with patch("backend.main.shutil.copy2", side_effect=PermissionError("locked")):
                with self.assertRaises(PermissionError):
                    asyncio.run(start())
            self.assertTrue((ready / name).exists())
            asyncio.run(start())
            self.assertEqual((Path(media_dir) / name).read_bytes(), b"original")
            self.assertEqual((Path(media_dir) / incomplete_name).read_bytes(), b"intact")
            self.assertFalse((Path(media_dir) / removed_name).exists())
            self.assertFalse(ready.exists())
            self.assertFalse(incomplete.exists())

    def test_todo_create_rejects_kind_and_ui_trash_routes(self) -> None:
        headers = {"X-Laze-Token": "lz_test-token-for-bot-api"}
        self._insert_trash_records()
        with self as client:
            created = client.post("/api/bot/v1/todos", json={"title": "정리", "date": "2026-12-05"}, headers=headers)
            rejected = client.post("/api/bot/v1/todos", json={"title": "행사", "kind": "schedule", "date": "2026-12-05"}, headers=headers)
            self.assertEqual(created.status_code, 201, created.text)
            self.assertNotIn("kind", created.json())
            self.assertEqual(created.json()["title"], "정리")
            self.assertEqual(created.json()["date"], "2026-12-05")
            self.assertEqual(rejected.status_code, 422)
            current = client.get(f"/api/bot/v1/todos/{created.json()['id']}", headers=headers)
            self.assertEqual(current.status_code, 200, current.text)
            self.assertNotIn("kind", current.json())
            rejected_patch = client.patch(
                f"/api/bot/v1/todos/{created.json()['id']}",
                json={"kind": "task"},
                headers=headers | {"If-Match": current.headers["ETag"]},
            )
            self.assertEqual(rejected_patch.status_code, 422)

            ui_delete = client.request("DELETE", "/api/todos/todo_seed", headers={"If-Match": '"todo_seed-v1"'})
            self.assertEqual(ui_delete.status_code, 200)
            ui_ids = [("todo", "todo_seed"), ("meal", "meal_trash"), ("workout", "workout_trash"), ("inbody", "inbody_trash"), ("diary", "diary_trash")]
            for collection, item_id in (("meals", "meal_trash"), ("workouts", "workout_trash"), ("inbody", "inbody_trash")):
                record = next(row for row in client.get(f"/api/{collection}").json() if row["id"] == item_id)
                deleted = client.request("DELETE", f"/api/{collection}/{item_id}", headers={"If-Match": f'"{item_id}-v{record["version"]}"'})
                self.assertEqual(deleted.status_code, 200, deleted.text)
            daily_notes = client.get("/api/state").json()["diaries"].get("2026-12-03", [])
            diary_delete = client.put("/api/diary/2026-12-03", json={"notes": [row for row in daily_notes if row["id"] != "diary_trash"]})
            self.assertEqual(diary_delete.status_code, 200, diary_delete.text)
            trash = client.get("/api/trash")
            self.assertTrue(all(any(row["id"] == item_id and row["type"] == item_type for row in trash.json()) for item_type, item_id in ui_ids))
            for item_type, item_id in ui_ids:
                ui_restore = client.post(f"/api/trash/{item_type}/{item_id}/restore")
                self.assertEqual(ui_restore.status_code, 200, ui_restore.text)
            restored_trash = client.get("/api/trash").json()
            self.assertFalse(any(row["id"] in {item_id for _, item_id in ui_ids} for row in restored_trash))
            active = client.get("/api/state").json()
            self.assertIn("todo_seed", {row["id"] for row in active["todos"]})
            for collection, item_id in (("meals", "meal_trash"), ("workouts", "workout_trash"), ("inbody", "inbody_trash")):
                self.assertIn(item_id, {row["id"] for row in active[collection]})
            self.assertIn("diary_trash", {row["id"] for row in active["diaries"]["2026-12-03"]})
        with db.SessionLocal() as session:
            audit_rows = list(session.scalars(select(db.AuditLog).where(db.AuditLog.entity_id.in_([item_id for _, item_id in ui_ids])).order_by(db.AuditLog.occurred_at)))
        for _, item_id in ui_ids:
            item_audits = [row for row in audit_rows if row.entity_id == item_id]
            self.assertEqual(sorted(row.action for row in item_audits), ["delete", "restore"])
            self.assertTrue(all(row.actor_type == "ui" for row in item_audits))


if __name__ == "__main__":
    unittest.main()
