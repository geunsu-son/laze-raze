from __future__ import annotations

import io
import json
import time
import unittest
from unittest.mock import patch
from urllib.error import HTTPError
from urllib.parse import parse_qs

from fastapi import HTTPException
from starlette.requests import Request

from backend import kakao_calendar


class KakaoCalendarTests(unittest.TestCase):
    def setUp(self):
        kakao_calendar.sessions.clear()
        kakao_calendar.sessions["session"] = {"account_id": "42", "expires": time.monotonic() + 1000, "tokens": {"access_token": "token"}}
        self.request = Request({"type": "http", "method": "POST", "path": "/api/kakao/todos/a", "headers": [(b"origin", b"https://planner.example"), (b"cookie", b"kakao_session=session")]})
        self.todo = {"id": "a", "title": "회의", "date": "2026-12-08", "startTime": "15:00", "durationMin": 30, "memo": "메모"}

    def test_create_then_update_same_event(self):
        sent = []
        def api(request, timeout):
            sent.append(request)
            return io.BytesIO(json.dumps({"event_id": "event-1"}).encode())
        def save(change):
            change({"todos": [self.todo]})
        with patch.object(kakao_calendar, "redirect_uri", "https://planner.example/api/kakao/callback"), patch.object(kakao_calendar.state_store, "read_state", return_value={"todos": [self.todo]}), patch.object(kakao_calendar.state_store, "update_state", side_effect=save), patch.object(kakao_calendar, "urlopen", side_effect=api):
            self.assertFalse(kakao_calendar.send_todo("a", self.request)["updated"])
            self.assertTrue(kakao_calendar.send_todo("a", self.request)["updated"])
        self.assertTrue(sent[0].full_url.endswith("/create/event"))
        self.assertTrue(sent[1].full_url.endswith("/update/event/host"))
        from urllib.parse import parse_qs
        event = json.loads(parse_qs(sent[0].data.decode())["event"][0])
        self.assertEqual(event["time"]["start_at"], "2026-12-08T06:00:00Z")
        self.assertEqual(event["time"]["end_at"], "2026-12-08T06:30:00Z")

    def test_missing_event_is_recreated_and_link_replaced(self):
        self.todo["kakaoCalendarEvents"] = {"42": "old-event", "other": "other-event"}
        sent = []
        def api(request, timeout):
            sent.append(request)
            if len(sent) == 1:
                raise HTTPError(request.full_url, 400, "Bad Request", {}, io.BytesIO(b'{"code":-520,"msg":"Invalid calendar_id or event_id. Event or calendar is not found"}'))
            return io.BytesIO(b'{"event_id":"new-event"}')
        def save(change):
            change({"todos": [self.todo]})
        with patch.object(kakao_calendar, "redirect_uri", "https://planner.example/api/kakao/callback"), patch.object(kakao_calendar.state_store, "read_state", return_value={"todos": [self.todo]}), patch.object(kakao_calendar.state_store, "update_state", side_effect=save), patch.object(kakao_calendar, "urlopen", side_effect=api):
            self.assertFalse(kakao_calendar.send_todo("a", self.request)["updated"])
        self.assertTrue(sent[0].full_url.endswith("/update/event/host"))
        self.assertTrue(sent[1].full_url.endswith("/create/event"))
        self.assertNotIn("event_id", parse_qs(sent[1].data.decode()))
        self.assertEqual(self.todo["kakaoCalendarEvents"], {"42": "new-event", "other": "other-event"})

    def test_other_errors_do_not_recreate_or_replace_link(self):
        self.todo["kakaoCalendarEvents"] = {"42": "old-event"}
        for status, body in [(400, b'{"code":-2}'), (403, b'{"code":-5}'), (400, b'not json'), (400, b'[]')]:
            with self.subTest(status=status, body=body):
                error = HTTPError("https://example.com", status, "error", {}, io.BytesIO(body))
                with patch.object(kakao_calendar, "redirect_uri", "https://planner.example/api/kakao/callback"), patch.object(kakao_calendar.state_store, "read_state", return_value={"todos": [self.todo]}), patch.object(kakao_calendar.state_store, "update_state") as save, patch.object(kakao_calendar, "urlopen", side_effect=error) as api:
                    with self.assertRaises(HTTPException):
                        kakao_calendar.send_todo("a", self.request)
                    self.assertEqual(api.call_count, 1)
                    save.assert_not_called()
        self.assertEqual(self.todo["kakaoCalendarEvents"]["42"], "old-event")

    def test_invalid_time_and_cross_origin_are_rejected(self):
        self.todo["startTime"] = "15:01"
        with patch.object(kakao_calendar, "redirect_uri", "https://planner.example/api/kakao/callback"), patch.object(kakao_calendar.state_store, "read_state", return_value={"todos": [self.todo]}), patch.object(kakao_calendar, "urlopen") as api:
            with self.assertRaises(HTTPException) as failure:
                kakao_calendar.send_todo("a", self.request)
            self.assertEqual(failure.exception.status_code, 422)
            api.assert_not_called()
            self.request.scope["headers"] = [(b"origin", b"https://evil.example"), (b"cookie", b"kakao_session=session")]
            other = Request(self.request.scope)
            with self.assertRaises(HTTPException) as failure:
                kakao_calendar.send_todo("a", other)
            self.assertEqual(failure.exception.status_code, 403)

    def test_multiday_all_day_event_includes_end_date(self):
        from urllib.parse import parse_qs
        self.todo.update(date="2027-01-09", startTime=None, durationMin=None, endDate="2027-01-10", endTime=None)
        sent = []
        def api(request, timeout):
            sent.append(request)
            return io.BytesIO(b'{"event_id":"event-1"}')
        with patch.object(kakao_calendar, "redirect_uri", "https://planner.example/api/kakao/callback"), patch.object(kakao_calendar.state_store, "read_state", return_value={"todos": [self.todo]}), patch.object(kakao_calendar.state_store, "update_state"), patch.object(kakao_calendar, "urlopen", side_effect=api):
            kakao_calendar.send_todo("a", self.request)
        event = json.loads(parse_qs(sent[0].data.decode())["event"][0])
        self.assertEqual(event["time"]["start_at"], "2027-01-09T00:00:00Z")
        self.assertEqual(event["time"]["end_at"], "2027-01-11T00:00:00Z")
        self.assertTrue(event["time"]["all_day"])

    def test_multiday_timed_event_uses_end_datetime(self):
        from urllib.parse import parse_qs
        self.todo.update(date="2027-01-09", startTime="19:00", durationMin=None, endDate="2027-01-11", endTime="10:00")
        sent = []
        def api(request, timeout):
            sent.append(request)
            return io.BytesIO(b'{"event_id":"event-1"}')
        with patch.object(kakao_calendar, "redirect_uri", "https://planner.example/api/kakao/callback"), patch.object(kakao_calendar.state_store, "read_state", return_value={"todos": [self.todo]}), patch.object(kakao_calendar.state_store, "update_state"), patch.object(kakao_calendar, "urlopen", side_effect=api):
            kakao_calendar.send_todo("a", self.request)
        event = json.loads(parse_qs(sent[0].data.decode())["event"][0])
        self.assertEqual(event["time"]["end_at"], "2027-01-11T01:00:00Z")

