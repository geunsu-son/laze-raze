from __future__ import annotations

import copy
import json
import os
import re
import tempfile
import threading
import uuid
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

from fastapi import FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse


ROOT_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = ROOT_DIR / "data"
STATE_PATH = DATA_DIR / "planner.json"
DIST_DIR = ROOT_DIR / "frontend" / "dist"
KST = ZoneInfo("Asia/Seoul")
_lock = threading.RLock()
DEFAULT_CATEGORIES = ["공부", "부동산", "업무", "개인", "기타", "건강", "이동", "약속"]
LEGACY_CATEGORY_ALIASES = {"할일", "생각/메모", "백로그"}
TODO_PRIORITIES = {"높음", "중간", "낮음"}
RAZE_PRESETS = {"neon-city", "teal-night", "amber-navy"}
RAZE_COLOR_KEYS = {"bg", "card", "border", "primary", "secondary", "tertiary", "text"}
RAZE_HEX_RE = re.compile(r"^#[0-9A-Fa-f]{6}$")


def now_kst() -> str:
    return datetime.now(KST).isoformat(timespec="seconds")


def sample_state() -> dict[str, Any]:
    todos = [
        ["t1", "아침 약 챙겨 먹기", "2026-11-30", "개인", True, "중간"],
        ["t2", "왕숙 한신더휴 센텀 청약 접수", "2026-11-30", "부동산", False, "높음"],
        ["t3", "행복주택 LH수서1 접수 확인", "2026-11-30", "부동산", False, "높음"],
        ["t4", "Laze/Raze 시안 리뷰", "2026-11-30", "공부", False, "높음"],
        ["t5", "주간 리뷰 초안", "2026-11-30", "개인", False, "중간"],
        ["t6", "장보기", "2026-11-30", "개인", False, "낮음"],
        ["t7", "책 30분 읽기", "2026-11-30", "공부", False, "중간"],
        ["t10", "11월 지출 메모 정리", "2026-11-29", "개인", True, "낮음"],
        ["t11", "주간 식단 가볍게 계획하기", "2026-12-01", "개인", False, "중간"],
        ["t12", "도서관 책 반납", "2026-12-02", "개인", False, "낮음"],
        ["t13", "기획 메모 다시 읽기", "2026-12-03", "공부", False, "중간"],
        ["t14", "친구에게 안부 연락", "2026-12-05", "개인", False, "낮음"],
        ["t15", "겨울 옷 정리", "2026-12-06", "기타", False, "낮음"],
        ["t16", "월간 계획 돌아보기", "2026-12-01", "개인", False, "중간"],
        ["t17", "동네 마트 들르기", "2026-11-24", "개인", True, "낮음"],
        ["t18", "산책 코스 사진 정리", "2026-11-18", "기타", False, "낮음"],
        ["t19", "책상 위 서류 정리", "2026-11-12", "개인", True, "중간"],
        ["t20", "12월 첫 주 루틴 점검", "2026-12-07", "개인", False, "중간"],
    ]
    todos = [
        {
            "id": item_id,
            "title": title,
            "date": item_date,
            "category": category,
            "done": done,
            "priority": priority,
            "memo": "",
            **({"completedAt": "2026-11-30T08:30:00+09:00"} if done else {}),
            "createdAt": "2026-11-29T20:00:00+09:00",
            "updatedAt": "2026-11-30T08:30:00+09:00",
        }
        for item_id, title, item_date, category, done, priority in todos
    ]

    event_rows = [
        ["e1", "아침 천천히 시작하기", "2026-11-30", "08:30", "09:00", "개인"],
        ["e2", "청약 공고 다시 확인", "2026-11-30", "08:00", "10:30", "업무"],
        ["e3", "점심 산책", "2026-11-30", "12:30", "13:10", "건강"],
        ["e4", "Laze/Raze 시안 리뷰", "2026-11-30", "15:00", "16:00", "업무"],
        ["e5", "저녁 운동", "2026-11-30", "19:00", "20:00", "건강"],
        ["e6", "주간 일정 살펴보기", "2026-12-01", "09:30", "10:00", "개인"],
        ["e7", "도서관 들르기", "2026-12-02", "17:00", "17:40", "기타"],
        ["e8", "친구와 저녁 약속", "2026-12-04", "18:30", "20:00", "기타"],
        ["e9", "가벼운 스트레칭 클래스", "2026-12-06", "10:00", "11:00", "건강"],
        ["e10", "동네 산책", "2026-11-27", "16:30", "17:10", "건강"],
        ["e11", "주말 장보기", "2026-11-21", "11:00", "12:00", "기타"],
        ["e12", "월말 정리 시간", "2026-11-30", "21:00", "21:30", "개인"],
        ["e13", "새 달 계획 노트", "2026-12-10", "09:00", "09:45", "개인"],
        ["e14", "따뜻한 차 마시기", "2026-11-14", "15:00", "15:30", "개인"],
    ]
    for item_id, title, item_date, start, end, tag in event_rows:
        start_minute = int(start[:2]) * 60 + int(start[3:])
        end_minute = int(end[:2]) * 60 + int(end[3:])
        todos.append({
            "id": item_id, "title": title, "date": item_date, "startTime": start,
            "durationMin": max(1, end_minute - start_minute), "category": tag,
            "priority": "중간", "memo": "", "done": False,
            "createdAt": "2026-11-29T20:00:00+09:00", "updatedAt": "2026-11-30T08:30:00+09:00",
        })

    routines = [
        {"id": "r1", "name": "고지혈증 약 먹기", "createdAt": "2026-11-01"},
        {"id": "r2", "name": "비타민", "createdAt": "2026-11-01"},
        {"id": "r3", "name": "오메가3", "createdAt": "2026-11-01"},
        {"id": "r4", "name": "물 2L 마시기", "createdAt": "2026-11-01"},
        {"id": "r5", "name": "스트레칭 10분", "createdAt": "2026-11-01"},
    ]
    routine_logs: dict[str, dict[str, bool]] = {}
    for offset in range(29, -1, -1):
        log_date = (date(2026, 11, 30) - timedelta(days=offset)).isoformat()
        routine_logs[log_date] = {}
        for index, routine in enumerate(routines):
            missed = ((offset * 7 + index * 11) % (6 if index == 3 else 8)) == 2
            if not missed and not (log_date == "2026-11-30" and index == 4):
                routine_logs[log_date][routine["id"]] = True
    routine_logs["2026-11-30"].update({"r1": True, "r2": True, "r3": True, "r4": False})

    return {
        "todos": todos,
        "categories": DEFAULT_CATEGORIES.copy(),
        "routines": routines,
        "routineLogs": routine_logs,
        "diaries": {
            "2026-11-30": {"text": "월요일이라 천천히 시동을 걸었다. 청약 일정을 확인하고, 오후에는 시안 리뷰를 마무리할 생각이다. 점심 산책은 꼭 다녀오기.", "updatedAt": "2026-11-30T08:34:00+09:00"},
            "2026-11-29": {"text": "집에서 커피를 내려 마시며 다음 주 일정을 정리했다. 해야 할 일을 조금 적어두니 마음이 가벼워졌다.", "updatedAt": "2026-11-29T18:20:00+09:00"},
            "2026-11-26": {"text": "바람이 차가워져서 산책 뒤 따뜻한 차를 마셨다. 저녁은 간단하게 먹고 일찍 쉬었다.", "updatedAt": "2026-11-26T21:08:00+09:00"},
        },
        "weeklyNotes": {
            "2026-W49": {"text": "이번 주에는 꼭 필요한 일부터 차분히 처리하고, 저녁 산책 시간을 지켜보기.", "updatedAt": "2026-11-30T08:40:00+09:00"}
        },
        "prefs": {"theme": "laze", "view": "daily", "todoView": "list", "date": "2026-11-30", "petals": True},
    }


def valid_state(value: Any) -> bool:
    if not isinstance(value, dict):
        return False
    if not isinstance(value.get("todos"), list) or not isinstance(value.get("routines"), list):
        return False
    if "events" in value and not isinstance(value["events"], list):
        return False
    if not isinstance(value.get("prefs"), dict):
        return False
    if not all(isinstance(value.get(key), dict) for key in ("routineLogs", "diaries", "weeklyNotes")):
        return False
    if not all(isinstance(row, dict) and {"id", "title"}.issubset(row) for row in value["todos"]):
        return False
    if not all(isinstance(row, dict) and {"id", "name", "createdAt"}.issubset(row) for row in value["routines"]):
        return False
    return all(key in value["prefs"] for key in ("theme", "view", "todoView", "date"))


def category_fallback(categories: list[str]) -> str:
    return "기타" if "기타" in categories else categories[0]


def normalize_todo_category(category: Any, title: str, categories: list[str]) -> str:
    if category == "일정":
        category = "개인"
    if category == "할일":
        category = "부동산" if any(keyword in title for keyword in ("청약", "행복주택", "부동산", "LH")) else "개인"
    elif category == "생각/메모":
        category = "개인"
    elif category == "백로그":
        category = "기타"
    return category if isinstance(category, str) and category in categories else category_fallback(categories)


def normalize_priority(priority: Any) -> str:
    if priority == "보통":
        return "중간"
    return priority if isinstance(priority, str) and priority in TODO_PRIORITIES else "중간"


def normalize_state(value: dict[str, Any]) -> dict[str, Any]:
    normalized = copy.deepcopy(value)
    prefs = normalized.get("prefs")
    if isinstance(prefs, dict):
        if not isinstance(prefs.get("razePreset"), str) or prefs.get("razePreset") not in RAZE_PRESETS:
            prefs["razePreset"] = "neon-city"
        colors = prefs.get("razeColors", {})
        if isinstance(colors, dict):
            prefs["razeColors"] = {
                key: color.upper()
                for key, color in colors.items()
                if key in RAZE_COLOR_KEYS and isinstance(color, str) and RAZE_HEX_RE.fullmatch(color)
            }
        else:
            prefs["razeColors"] = {}
    todos = normalized.get("todos", [])
    events = normalized.get("events", [])
    categories = DEFAULT_CATEGORIES.copy()
    for source in (normalized.get("categories"), normalized.get("todoCategories"), normalized.get("scheduleCategories")):
        if isinstance(source, list):
            for item in source:
                if isinstance(item, str) and item.strip() and item not in LEGACY_CATEGORY_ALIASES and item not in categories:
                    categories.append(item)
    for item in [*(todo.get("category") for todo in todos if isinstance(todo, dict)), *(event.get("tag") for event in events if isinstance(event, dict))]:
        if isinstance(item, str) and item.strip() and item not in LEGACY_CATEGORY_ALIASES and item not in categories:
            categories.append(item)

    normalized_todos = []
    for todo in todos:
        if not isinstance(todo, dict):
            continue
        done = todo.get("status") == "완료" if "status" in todo else bool(todo.get("done", False))
        todo["done"] = done
        if done and not todo.get("completedAt"):
            todo["completedAt"] = todo.get("updatedAt") or now_kst()
        elif not done:
            todo.pop("completedAt", None)
        todo["memo"] = todo.get("memo", todo.get("notes", ""))
        todo.pop("status", None)
        todo.pop("notes", None)
        todo["category"] = normalize_todo_category(todo.get("category"), str(todo.get("title", "")), categories)
        todo["priority"] = normalize_priority(todo.get("priority"))
        todo.setdefault("date", None)
        todo.setdefault("createdAt", now_kst())
        todo.setdefault("updatedAt", todo["createdAt"])
        if "startTime" in todo and todo.get("startTime") in ("", None):
            todo["startTime"] = None
            todo["durationMin"] = None
        elif todo.get("startTime") and not todo.get("durationMin"):
            todo["durationMin"] = 30
        elif not todo.get("startTime"):
            todo.pop("durationMin", None)
        normalized_todos.append(todo)

    todo_ids = {todo.get("id") for todo in normalized_todos}
    legacy_ids = {todo.get("legacyScheduleId") for todo in normalized_todos}
    remaining_events = []
    for event in events:
        if not isinstance(event, dict) or not {"id", "title"}.issubset(event):
            remaining_events.append(event)
            continue
        event_id = event["id"]
        if event_id in legacy_ids:
            continue
        if event_id in todo_ids:
            remaining_events.append(event)
            continue
        start = event.get("start")
        end = event.get("end")
        if not isinstance(start, str) or not re.fullmatch(r"(?:[01]\d|2[0-3]):[0-5]\d", start):
            remaining_events.append(event)
            continue
        start_minute = int(start[:2]) * 60 + int(start[3:])
        if not isinstance(end, str) or not re.fullmatch(r"(?:[01]\d|2[0-3]):[0-5]\d|24:00", end):
            duration = 30
        else:
            end_minute = 24 * 60 if end == "24:00" else int(end[:2]) * 60 + int(end[3:])
            if end_minute == start_minute:
                duration = 30
            else:
                if end_minute < start_minute:
                    end_minute += 24 * 60
                duration = end_minute - start_minute
                if not 1 <= duration <= 24 * 60:
                    duration = 30
        stamp = now_kst()
        done = bool(event.get("done", False))
        todo = {
            "id": event_id,
            "legacyScheduleId": event_id,
            "title": str(event["title"]),
            "category": normalize_todo_category(event.get("tag"), str(event["title"]), categories),
            "priority": "중간",
            "date": event.get("date"),
            "startTime": start,
            "durationMin": duration,
            "memo": event.get("notes", ""),
            "done": done,
            "createdAt": event.get("createdAt") or stamp,
            "updatedAt": event.get("updatedAt") or stamp,
        }
        if done:
            todo["completedAt"] = event.get("updatedAt") or stamp
        normalized_todos.append(todo)
        todo_ids.add(event_id)
        legacy_ids.add(event_id)

    normalized["todos"] = normalized_todos
    normalized["categories"] = categories
    normalized["events"] = remaining_events
    normalized.pop("todoCategories", None)
    normalized.pop("scheduleCategories", None)
    return normalized


def public_state(value: dict[str, Any]) -> dict[str, Any]:
    return {
        "todos": copy.deepcopy(value["todos"]),
        "categories": copy.deepcopy(value["categories"]),
        "events": [],
        "routines": copy.deepcopy(value["routines"]),
        "routineLogs": copy.deepcopy(value["routineLogs"]),
        "diaries": copy.deepcopy(value["diaries"]),
        "weeklyNotes": copy.deepcopy(value["weeklyNotes"]),
        "prefs": copy.deepcopy(value["prefs"]),
    }


def write_state(value: dict[str, Any]) -> None:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    temp_name: str | None = None
    try:
        with tempfile.NamedTemporaryFile("w", encoding="utf-8", dir=DATA_DIR, suffix=".tmp", delete=False) as file:
            temp_name = file.name
            json.dump(value, file, ensure_ascii=False, indent=2)
            file.write("\n")
            file.flush()
            os.fsync(file.fileno())
        os.replace(temp_name, STATE_PATH)
    finally:
        if temp_name and os.path.exists(temp_name):
            os.unlink(temp_name)


def read_initial_state() -> dict[str, Any]:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    try:
        value = json.loads(STATE_PATH.read_text(encoding="utf-8"))
        if valid_state(value):
            normalized = normalize_state(value)
            if normalized != value:
                write_state(normalized)
            return normalized
    except (OSError, json.JSONDecodeError):
        pass
    value = sample_state()
    write_state(value)
    return value


state: dict[str, Any] = read_initial_state()
app = FastAPI(title="Laze/Raze Planner API", version="1.0.0")
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://127.0.0.1:5173", "http://localhost:5173"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.middleware("http")
async def no_store_api(request: Request, call_next):
    response = await call_next(request)
    if request.url.path.startswith("/api/"):
        response.headers["Cache-Control"] = "no-store"
    return response


def state_copy() -> dict[str, Any]:
    with _lock:
        return copy.deepcopy(state)


def require_date(value: str) -> str:
    if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", value):
        raise HTTPException(status_code=422, detail="날짜는 YYYY-MM-DD 형식이어야 합니다.")
    try:
        date.fromisoformat(value)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail="유효하지 않은 날짜입니다.") from exc
    return value


def update_state(change) -> dict[str, Any]:
    global state
    with _lock:
        next_state = copy.deepcopy(state)
        change(next_state)
        write_state(next_state)
        state = next_state
        return copy.deepcopy(state)


def new_id(prefix: str) -> str:
    return f"{prefix}_{uuid.uuid4().hex}"


def patch_item(item_id: str, payload: dict[str, Any]) -> dict[str, Any]:
    if not isinstance(payload, dict):
        raise HTTPException(status_code=422, detail="JSON 객체가 필요합니다.")
    allowed = {"title", "date", "category", "priority", "memo", "done", "startTime", "durationMin"}

    def change(data: dict[str, Any]) -> dict[str, Any]:
        item = next((row for row in data["todos"] if row.get("id") == item_id), None)
        if item is None:
            raise HTTPException(status_code=404, detail="할 일을 찾을 수 없습니다.")
        changes = {key: value for key, value in payload.items() if key in allowed}
        if "date" in changes:
            changes["date"] = require_date(str(changes["date"])) if changes["date"] else None
        if "startTime" in changes and changes["startTime"] not in (None, ""):
            if not isinstance(changes["startTime"], str) or not re.fullmatch(r"(?:[01]\d|2[0-3]):[0-5]\d", changes["startTime"]):
                raise HTTPException(status_code=422, detail="시작 시간은 HH:MM 형식이어야 합니다.")
        if "durationMin" in changes and changes["durationMin"] is not None:
            duration = changes["durationMin"]
            if isinstance(duration, bool) or not isinstance(duration, int) or not 1 <= duration <= 24 * 60:
                raise HTTPException(status_code=422, detail="소요 시간은 1분 이상이어야 합니다.")
        if "memo" in changes and not isinstance(changes["memo"], str):
            raise HTTPException(status_code=422, detail="메모는 문자열이어야 합니다.")
        if "done" in changes and not isinstance(changes["done"], bool):
            raise HTTPException(status_code=422, detail="완료 여부는 true 또는 false여야 합니다.")
        item.update(changes)
        if item.get("date") in ("", None):
            item["date"] = None
        if item.get("startTime") in ("", None):
            if "startTime" in changes or ("startTime" in item and item.get("startTime") is None):
                item["startTime"] = None
                item["durationMin"] = None
            else:
                item.pop("startTime", None)
                item.pop("durationMin", None)
        elif item.get("startTime") and not item.get("durationMin"):
            item["durationMin"] = 30
        item["category"] = normalize_todo_category(item.get("category"), str(item.get("title", "")), data["categories"])
        item["priority"] = normalize_priority(item.get("priority"))
        if "done" in changes:
            if item["done"]:
                item["completedAt"] = now_kst()
            else:
                item.pop("completedAt", None)
        item["updatedAt"] = now_kst()
        return copy.deepcopy(item)

    result = update_state(change)
    return next(item for item in result["todos"] if item.get("id") == item_id)


@app.get("/api/health")
def health() -> dict[str, bool]:
    return {"ok": True}


@app.get("/api/state")
def get_state() -> dict[str, Any]:
    return public_state(state_copy())


@app.put("/api/state")
def put_state(payload: dict[str, Any]) -> dict[str, Any]:
    if not valid_state(payload):
        raise HTTPException(status_code=422, detail="planner 상태의 기본 구조가 올바르지 않습니다.")
    global state
    with _lock:
        incoming = copy.deepcopy(payload)
        incoming_events = incoming.get("events", [])
        existing_events = state.get("events", [])
        incoming["events"] = incoming_events + [event for event in existing_events if event not in incoming_events]
        next_state = normalize_state(incoming)
        write_state(next_state)
        state = next_state
        return public_state(state)


def mutate_categories(category_key: str, collection: str, item_key: str, action: str, payload: dict[str, Any]) -> dict[str, Any]:
    if action == "rename":
        old_name = payload.get("from")
        new_name = payload.get("to")
        if not isinstance(old_name, str):
            raise HTTPException(status_code=422, detail="변경할 카테고리를 선택해 주세요.")
        if not isinstance(new_name, str) or not new_name.strip():
            raise HTTPException(status_code=422, detail="카테고리 이름은 비워 둘 수 없습니다.")
        new_name = new_name.strip()
    else:
        old_name = None
        new_name = payload.get("name")
        if not isinstance(new_name, str) or not new_name.strip():
            raise HTTPException(status_code=422, detail="카테고리 이름은 비워 둘 수 없습니다.")
        new_name = new_name.strip()

    def change(data: dict[str, Any]) -> None:
        categories = data[category_key]
        if action == "add":
            if new_name in categories:
                raise HTTPException(status_code=409, detail="이미 존재하는 카테고리입니다.")
            categories.append(new_name)
        elif action == "rename":
            if old_name not in categories:
                raise HTTPException(status_code=404, detail="변경할 카테고리를 찾을 수 없습니다.")
            if new_name != old_name and new_name in categories:
                raise HTTPException(status_code=409, detail="이미 존재하는 카테고리입니다.")
            categories[categories.index(old_name)] = new_name
            for item in data[collection]:
                if item.get(item_key) == old_name:
                    item[item_key] = new_name
        else:
            if new_name not in categories:
                raise HTTPException(status_code=404, detail="삭제할 카테고리를 찾을 수 없습니다.")
            if len(categories) == 1:
                raise HTTPException(status_code=422, detail="카테고리는 하나 이상 유지해야 합니다.")
            categories.remove(new_name)
            fallback = category_fallback(categories)
            for item in data[collection]:
                if item.get(item_key) == new_name:
                    item[item_key] = fallback

    return update_state(change)


@app.post("/api/todo-categories")
@app.post("/api/categories")
@app.post("/api/schedule-categories")
def add_todo_category(payload: dict[str, Any]) -> dict[str, Any]:
    return public_state(mutate_categories("categories", "todos", "category", "add", payload))


@app.patch("/api/todo-categories")
@app.patch("/api/categories")
@app.patch("/api/schedule-categories")
def rename_todo_category(payload: dict[str, Any]) -> dict[str, Any]:
    return public_state(mutate_categories("categories", "todos", "category", "rename", payload))


@app.delete("/api/todo-categories")
@app.delete("/api/categories")
@app.delete("/api/schedule-categories")
def delete_todo_category(payload: dict[str, Any]) -> dict[str, Any]:
    return public_state(mutate_categories("categories", "todos", "category", "delete", payload))


@app.post("/api/todos", status_code=201)
def create_todo(payload: dict[str, Any]) -> dict[str, Any]:
    if not isinstance(payload.get("title"), str) or not payload["title"].strip():
        raise HTTPException(status_code=422, detail="할 일 제목이 필요합니다.")
    item_date = payload.get("date")
    if item_date:
        item_date = require_date(str(item_date))
    start_time = payload.get("startTime")
    if start_time not in (None, "") and (not isinstance(start_time, str) or not re.fullmatch(r"(?:[01]\d|2[0-3]):[0-5]\d", start_time)):
        raise HTTPException(status_code=422, detail="시작 시간은 HH:MM 형식이어야 합니다.")
    duration = payload.get("durationMin", 30 if start_time else None)
    if start_time and (isinstance(duration, bool) or not isinstance(duration, int) or not 1 <= duration <= 24 * 60):
        raise HTTPException(status_code=422, detail="소요 시간은 1분 이상이어야 합니다.")
    if not start_time:
        duration = None
    done = payload.get("done", False)
    if not isinstance(done, bool):
        raise HTTPException(status_code=422, detail="완료 여부는 true 또는 false여야 합니다.")
    stamp = now_kst()
    todo = {
        "id": new_id("todo"), "title": payload["title"].strip(), "date": item_date,
        "startTime": start_time or None, "durationMin": duration,
        "category": payload.get("category", "개인"),
        "priority": normalize_priority(payload.get("priority", "중간")),
        "memo": payload.get("memo", "") if isinstance(payload.get("memo", ""), str) else "",
        "done": done,
        "createdAt": stamp, "updatedAt": stamp,
    }
    if done:
        todo["completedAt"] = stamp
    def change(data: dict[str, Any]) -> None:
        todo["category"] = normalize_todo_category(todo["category"], todo["title"], data["categories"])
        data["todos"].append(todo)
    update_state(change)
    return todo


@app.patch("/api/todos/{item_id}")
def edit_todo(item_id: str, payload: dict[str, Any]) -> dict[str, Any]:
    return patch_item(item_id, payload)


@app.delete("/api/todos/{item_id}")
def delete_todo(item_id: str) -> dict[str, bool]:
    def change(data: dict[str, Any]) -> None:
        before = len(data["todos"])
        data["todos"] = [item for item in data["todos"] if item.get("id") != item_id]
        if len(data["todos"]) == before:
            raise HTTPException(status_code=404, detail="할 일을 찾을 수 없습니다.")
    update_state(change)
    return {"ok": True}

@app.post("/api/routines", status_code=201)
def create_routine(payload: dict[str, Any]) -> dict[str, str]:
    name = payload.get("name")
    if not isinstance(name, str) or not name.strip():
        raise HTTPException(status_code=422, detail="루틴 이름이 필요합니다.")
    routine = {"id": new_id("routine"), "name": name.strip(), "createdAt": datetime.now(KST).date().isoformat()}
    update_state(lambda data: data["routines"].append(routine))
    return routine


@app.post("/api/routines/{routine_id}/toggle")
def toggle_routine(routine_id: str, payload: dict[str, Any]) -> dict[str, bool]:
    item_date = require_date(str(payload.get("date", "")))
    def change(data: dict[str, Any]) -> None:
        if not any(item.get("id") == routine_id for item in data["routines"]):
            raise HTTPException(status_code=404, detail="루틴을 찾을 수 없습니다.")
        logs = data["routineLogs"].setdefault(item_date, {})
        logs[routine_id] = not bool(logs.get(routine_id, False))
    result = update_state(change)
    return {"done": bool(result["routineLogs"][item_date][routine_id])}


@app.delete("/api/routines/{routine_id}")
def delete_routine(routine_id: str) -> dict[str, bool]:
    def change(data: dict[str, Any]) -> None:
        before = len(data["routines"])
        data["routines"] = [item for item in data["routines"] if item.get("id") != routine_id]
        if len(data["routines"]) == before:
            raise HTTPException(status_code=404, detail="루틴을 찾을 수 없습니다.")
        for logs in data["routineLogs"].values():
            logs.pop(routine_id, None)
    update_state(change)
    return {"ok": True}


@app.put("/api/diary/{item_date}")
def put_diary(item_date: str, payload: dict[str, Any]) -> dict[str, Any]:
    require_date(item_date)
    content = payload.get("content")
    if not isinstance(content, str):
        raise HTTPException(status_code=422, detail="content 문자열이 필요합니다.")
    record = {"text": content, "updatedAt": now_kst()}
    update_state(lambda data: data["diaries"].__setitem__(item_date, record))
    return {"content": record["text"], "updatedAt": record["updatedAt"]}


@app.put("/api/weekly-notes/{week}")
def put_weekly_note(week: str, payload: dict[str, Any]) -> dict[str, Any]:
    if not re.fullmatch(r"\d{4}-W\d{2}", week):
        raise HTTPException(status_code=422, detail="주차는 YYYY-Www 형식이어야 합니다.")
    content = payload.get("content")
    if not isinstance(content, str):
        raise HTTPException(status_code=422, detail="content 문자열이 필요합니다.")
    record = {"text": content, "updatedAt": now_kst()}
    update_state(lambda data: data["weeklyNotes"].__setitem__(week, record))
    return {"content": record["text"], "updatedAt": record["updatedAt"]}


@app.put("/api/prefs")
def put_prefs(payload: dict[str, Any]) -> dict[str, Any]:
    allowed = {"theme", "view", "todoView", "date", "petals", "razePreset", "razeColors"}
    values = {key: value for key, value in payload.items() if key in allowed}
    if "theme" in values and values["theme"] not in {"laze", "raze"}:
        raise HTTPException(status_code=422, detail="theme 값은 laze 또는 raze여야 합니다.")
    if "view" in values and values["view"] not in {"daily", "weekly", "monthly", "components"}:
        raise HTTPException(status_code=422, detail="지원하지 않는 view입니다.")
    if "todoView" in values and values["todoView"] not in {"list", "board"}:
        raise HTTPException(status_code=422, detail="todoView 값은 list 또는 board여야 합니다.")
    if "date" in values:
        require_date(str(values["date"]))
    if "razePreset" in values and (not isinstance(values["razePreset"], str) or values["razePreset"] not in RAZE_PRESETS):
        raise HTTPException(status_code=422, detail="지원하지 않는 razePreset입니다.")
    if "razeColors" in values:
        colors = values["razeColors"]
        if not isinstance(colors, dict) or any(key not in RAZE_COLOR_KEYS or not isinstance(color, str) or not RAZE_HEX_RE.fullmatch(color) for key, color in colors.items()):
            raise HTTPException(status_code=422, detail="razeColors에는 지원하는 키와 #RRGGBB 색상만 사용할 수 있습니다.")
        values["razeColors"] = {key: color.upper() for key, color in colors.items()}
    result = update_state(lambda data: data["prefs"].update(values))
    return result["prefs"]


@app.post("/api/reset")
def reset_state() -> dict[str, Any]:
    global state
    with _lock:
        next_state = normalize_state(sample_state())
        write_state(next_state)
        state = next_state
        return public_state(state)


@app.get("/{path:path}", include_in_schema=False)
def frontend_fallback(path: str):
    normalized = path.strip("/")
    if normalized == "api" or normalized.startswith("api/"):
        raise HTTPException(status_code=404, detail="API 경로를 찾을 수 없습니다.")
    if normalized in {"docs", "docs/oauth2-redirect", "openapi.json", "redoc"}:
        raise HTTPException(status_code=404, detail="경로를 찾을 수 없습니다.")

    index_path = DIST_DIR / "index.html"
    if not index_path.is_file():
        raise HTTPException(status_code=503, detail="frontend/dist/index.html이 아직 없습니다.")
    requested = (DIST_DIR / normalized).resolve() if normalized else index_path.resolve()
    try:
        requested.relative_to(DIST_DIR.resolve())
    except ValueError:
        raise HTTPException(status_code=404, detail="파일을 찾을 수 없습니다.")
    if requested.is_file():
        if requested.name.lower() == "index.html":
            return FileResponse(requested, headers={"Cache-Control": "no-store"})
        return FileResponse(requested)
    return FileResponse(index_path, headers={"Cache-Control": "no-store"})


@app.exception_handler(HTTPException)
async def no_store_http_exception(request: Request, exc: HTTPException):
    return JSONResponse(status_code=exc.status_code, content={"detail": exc.detail}, headers={"Cache-Control": "no-store"})
