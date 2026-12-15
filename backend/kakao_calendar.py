from __future__ import annotations

import json
import os
import secrets
import threading
import time
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request as URLRequest, urlopen
from zoneinfo import ZoneInfo

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import RedirectResponse

from backend import state_store


router = APIRouter(prefix="/api/kakao")
pending: dict[str, float] = {}
sessions: dict[str, dict] = {}
lock = threading.Lock()
try:
    config = json.loads((Path(__file__).resolve().parent.parent / "data" / "kakao.json").read_text(encoding="utf-8"))
except (OSError, ValueError):
    config = {}
client_id = os.environ.get("LAZE_KAKAO_CLIENT_ID") or config.get("client_id", "")
client_secret = os.environ.get("LAZE_KAKAO_CLIENT_SECRET") or config.get("client_secret", "")
redirect_uri = os.environ.get("LAZE_KAKAO_REDIRECT_URI") or config.get("redirect_uri", "")


@router.get("/connect")
def connect():
    if not client_id or not redirect_uri or not client_secret:
        raise HTTPException(503, "카카오 연결 설정이 필요합니다.")
    state = secrets.token_urlsafe(32)
    pending[state] = time.monotonic() + 600
    params = urlencode({"client_id": client_id, "redirect_uri": redirect_uri, "response_type": "code", "scope": "talk_calendar", "state": state})
    response = RedirectResponse("https://kauth.kakao.com/oauth/authorize?" + params)
    response.set_cookie("kakao_state", state, httponly=True, secure=redirect_uri.startswith("https://"), samesite="lax", max_age=600)
    return response


@router.get("/callback")
def callback(request: Request, code: str = "", state: str = ""):
    expiry = pending.pop(state, 0)
    if not code or not state or not secrets.compare_digest(state, request.cookies.get("kakao_state", "")) or expiry < time.monotonic():
        raise HTTPException(400, "카카오 로그인 요청이 만료되었거나 올바르지 않습니다.")
    form = urlencode({"grant_type": "authorization_code", "client_id": client_id, "client_secret": client_secret, "redirect_uri": redirect_uri, "code": code}).encode()
    try:
        with urlopen(URLRequest("https://kauth.kakao.com/oauth/token", data=form), timeout=15) as result:
            tokens = json.load(result)
        with urlopen(URLRequest("https://kapi.kakao.com/v2/user/me", headers={"Authorization": "Bearer " + tokens["access_token"]}), timeout=15) as result:
            account_id = str(json.load(result)["id"])
    except (HTTPError, URLError, TimeoutError, KeyError, ValueError):
        raise HTTPException(502, "카카오 연결에 실패했습니다. 다시 시도해 주세요.")
    session_id = secrets.token_urlsafe(32)
    sessions[session_id] = {"tokens": tokens, "account_id": account_id, "expires": time.monotonic() + tokens["expires_in"] - 60}
    response = RedirectResponse("/?kakao=connected", status_code=303)
    response.delete_cookie("kakao_state")
    response.set_cookie("kakao_session", session_id, httponly=True, secure=redirect_uri.startswith("https://"), samesite="lax")
    return response


@router.get("/status")
def status(request: Request):
    return {"connected": request.cookies.get("kakao_session") in sessions}


@router.post("/todos/{item_id}")
def send_todo(item_id: str, request: Request):
    session = sessions.get(request.cookies.get("kakao_session", ""))
    if not session:
        raise HTTPException(401, "카카오 계정을 먼저 연결해 주세요.")
    origin = request.headers.get("origin")
    from urllib.parse import urlsplit
    target = urlsplit(redirect_uri)
    if not origin or origin != f"{target.scheme}://{target.netloc}":
        raise HTTPException(403, "허용되지 않은 요청입니다.")
    with lock:
        if session["expires"] <= time.monotonic():
            form = urlencode({"grant_type": "refresh_token", "client_id": client_id, "client_secret": client_secret, "refresh_token": session["tokens"]["refresh_token"]}).encode()
            try:
                with urlopen(URLRequest("https://kauth.kakao.com/oauth/token", data=form), timeout=15) as result:
                    refreshed = json.load(result)
                session["tokens"].update(refreshed)
                session["expires"] = time.monotonic() + refreshed["expires_in"] - 60
            except (HTTPError, URLError, TimeoutError, KeyError, ValueError):
                raise HTTPException(401, "카카오 연결이 만료되었습니다. 다시 연결해 주세요.")
        todo = next((item for item in state_store.read_state()["todos"] if item["id"] == item_id), None)
        if not todo:
            raise HTTPException(404, "일정을 찾을 수 없습니다.")
        if not todo.get("date"):
            raise HTTPException(422, "일정 날짜를 먼저 설정해 주세요.")
        if len(todo["title"]) > 50 or len(todo.get("memo", "")) > 5000:
            raise HTTPException(422, "카카오 일정은 제목 50자, 메모 5000자까지 지원합니다.")
        day = date.fromisoformat(todo["date"])
        start_time = todo.get("startTime")
        if start_time:
            start = datetime.fromisoformat(todo["date"] + "T" + start_time).replace(tzinfo=ZoneInfo("Asia/Seoul"))
            end = datetime.fromisoformat((todo.get("endDate") or todo["date"]) + "T" + todo["endTime"]).replace(tzinfo=ZoneInfo("Asia/Seoul")) if todo.get("endTime") else start + timedelta(minutes=todo.get("durationMin") or 30)
            if start.minute % 5 or end.minute % 5:
                raise HTTPException(422, "카카오 일정의 시작과 종료 시간은 5분 간격이어야 합니다.")
            start_at = start.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
            end_at = end.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
        else:
            start_at = day.isoformat() + "T00:00:00Z"
            end_at = (date.fromisoformat(todo.get("endDate") or todo["date"]) + timedelta(days=1)).isoformat() + "T00:00:00Z"
        event = {"title": todo["title"], "description": todo.get("memo", ""), "time": {"start_at": start_at, "end_at": end_at, "time_zone": "Asia/Seoul", "all_day": not bool(start_time)}}
        links = todo.get("kakaoCalendarEvents", {})
        event_id = links.get(session["account_id"])
        payload = {"event": json.dumps(event, ensure_ascii=False)}
        path = "update/event/host" if event_id else "create/event"
        if event_id:
            payload["event_id"] = event_id
        try:
            api = URLRequest("https://kapi.kakao.com/v2/api/calendar/" + path, data=urlencode(payload).encode(), headers={"Authorization": "Bearer " + session["tokens"]["access_token"]})
            try:
                with urlopen(api, timeout=15) as result:
                    result_id = json.load(result)["event_id"]
            except HTTPError as error:
                try:
                    error_body = json.load(error)
                except (ValueError, UnicodeDecodeError):
                    raise error
                if not event_id or error.code != 400 or not isinstance(error_body, dict) or error_body.get("code") != -520 or error_body.get("msg") != "Invalid calendar_id or event_id. Event or calendar is not found":
                    raise error
                payload.pop("event_id")
                api = URLRequest("https://kapi.kakao.com/v2/api/calendar/create/event", data=urlencode(payload).encode(), headers={"Authorization": "Bearer " + session["tokens"]["access_token"]})
                with urlopen(api, timeout=15) as result:
                    result_id = json.load(result)["event_id"]
                event_id = None
        except (HTTPError, URLError, TimeoutError, KeyError, ValueError):
            raise HTTPException(502, "카카오 일정 전송 결과를 확인하지 못했습니다. 캘린더를 확인한 뒤 다시 시도해 주세요.")
        def save_link(data):
            row = next((item for item in data["todos"] if item["id"] == item_id), None)
            if row is not None:
                row.setdefault("kakaoCalendarEvents", {})[session["account_id"]] = result_id
        state_store.update_state(save_link)
    return {"ok": True, "updated": bool(event_id)}
