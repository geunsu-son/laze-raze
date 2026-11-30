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
DEFAULT_TODO_CATEGORIES = ["공부", "부동산", "업무", "개인", "기타"]
DEFAULT_SCHEDULE_CATEGORIES = ["업무", "개인", "건강", "기타"]
LEGACY_CATEGORY_ALIASES = {"할일", "생각/메모", "백로그"}
TODO_PRIORITIES = {"높음", "중간", "낮음"}


def now_kst() -> str:
    return datetime.now(KST).isoformat(timespec="seconds")


def sample_state() -> dict[str, Any]:
    todos = [
        ["t1", "아침 약 챙겨 먹기", "2026-11-30", "개인", "완료", "중간"],
        ["t2", "왕숙 한신더휴 센텀 청약 접수", "2026-11-30", "부동산", "진행 중", "높음"],
        ["t3", "행복주택 LH수서1 접수 확인", "2026-11-30", "부동산", "시작 전", "높음"],
        ["t4", "Laze/Raze 시안 리뷰", "2026-11-30", "공부", "진행 중", "높음"],
        ["t5", "주간 리뷰 초안", "2026-11-30", "개인", "시작 전", "중간"],
        ["t6", "장보기", "2026-11-30", "개인", "시작 전", "낮음"],
        ["t7", "책 30분 읽기", "2026-11-30", "공부", "시작 전", "중간"],
        ["t10", "11월 지출 메모 정리", "2026-11-29", "개인", "완료", "낮음"],
        ["t11", "주간 식단 가볍게 계획하기", "2026-12-01", "개인", "시작 전", "중간"],
        ["t12", "도서관 책 반납", "2026-12-02", "개인", "시작 전", "낮음"],
        ["t13", "기획 메모 다시 읽기", "2026-12-03", "공부", "시작 전", "중간"],
        ["t14", "친구에게 안부 연락", "2026-12-05", "개인", "시작 전", "낮음"],
        ["t15", "겨울 옷 정리", "2026-12-06", "기타", "시작 전", "낮음"],
        ["t16", "월간 계획 돌아보기", "2026-12-01", "개인", "시작 전", "중간"],
        ["t17", "동네 마트 들르기", "2026-11-24", "개인", "완료", "낮음"],
        ["t18", "산책 코스 사진 정리", "2026-11-18", "기타", "시작 전", "낮음"],
        ["t19", "책상 위 서류 정리", "2026-11-12", "개인", "완료", "중간"],
        ["t20", "12월 첫 주 루틴 점검", "2026-12-07", "개인", "시작 전", "중간"],
    ]
    todos = [
        {
            "id": item_id,
            "title": title,
            "date": item_date,
            "category": category,
            "status": status,
            "priority": priority,
            "notes": "",
            "createdAt": "2026-11-29T20:00:00+09:00",
            "updatedAt": "2026-11-30T08:30:00+09:00",
        }
        for item_id, title, item_date, category, status, priority in todos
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
    events = [
        {"id": item_id, "title": title, "date": item_date, "start": start, "end": end, "tag": tag, "notes": "", "done": False}
        for item_id, title, item_date, start, end, tag in event_rows
    ]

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
        "events": events,
        "todoCategories": DEFAULT_TODO_CATEGORIES.copy(),
        "scheduleCategories": DEFAULT_SCHEDULE_CATEGORIES.copy(),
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
    if not all(isinstance(value.get(key), list) for key in ("todos", "events", "routines")):
        return False
    if not isinstance(value.get("prefs"), dict):
        return False
    if not all(isinstance(value.get(key), dict) for key in ("routineLogs", "diaries", "weeklyNotes")):
        return False
    required = {
        "todos": {"id", "title", "date", "category", "status", "priority"},
        "events": {"id", "title", "date", "start", "end", "tag", "done"},
        "routines": {"id", "name", "createdAt"},
    }
    for collection, fields in required.items():
        if not all(isinstance(row, dict) and fields.issubset(row) for row in value[collection]):
            return False
    prefs = value["prefs"]
    if not all(key in prefs for key in ("theme", "view", "todoView", "date")):
        return False
    return True


def category_fallback(categories: list[str]) -> str:
    return "기타" if "기타" in categories else categories[0]


def normalize_category_list(value: Any, defaults: list[str], in_use: list[Any] | None = None) -> list[str]:
    if isinstance(value, list):
        categories = list(dict.fromkeys(item.strip() for item in value if isinstance(item, str) and item.strip()))
    else:
        categories = []
    if not categories:
        categories = defaults.copy()
    for item in in_use or []:
        if isinstance(item, str) and item.strip() and item not in LEGACY_CATEGORY_ALIASES and item not in categories:
            categories.append(item)
    return categories


def normalize_todo_category(category: Any, title: str, categories: list[str]) -> str:
    if category == "할일":
        category = "부동산" if any(keyword in title for keyword in ("청약", "행복주택", "부동산", "LH")) else "개인"
    elif category == "생각/메모":
        category = "개인"
    elif category == "백로그":
        category = "기타"
    return category if isinstance(category, str) and category in categories else category_fallback(categories)


def normalize_schedule_tag(tag: Any, categories: list[str]) -> str:
    if not isinstance(tag, str) or not tag.strip() or tag in LEGACY_CATEGORY_ALIASES:
        return category_fallback(categories)
    return tag if tag in categories else category_fallback(categories)


def normalize_priority(priority: Any) -> str:
    if priority == "보통":
        return "중간"
    return priority if isinstance(priority, str) and priority in TODO_PRIORITIES else "중간"


def normalize_state(value: dict[str, Any]) -> dict[str, Any]:
    normalized = copy.deepcopy(value)
    todo_rows = normalized["todos"]
    event_rows = normalized["events"]
    todo_categories_in_use = [todo.get("category") for todo in todo_rows if todo.get("category") != "일정"]
    schedule_tags_in_use = [event.get("tag") for event in event_rows]
    schedule_tags_in_use.extend(todo.get("tag", "개인") for todo in todo_rows if todo.get("category") == "일정")
    normalized["todoCategories"] = normalize_category_list(normalized.get("todoCategories"), DEFAULT_TODO_CATEGORIES, todo_categories_in_use)
    normalized["scheduleCategories"] = normalize_category_list(normalized.get("scheduleCategories"), DEFAULT_SCHEDULE_CATEGORIES, schedule_tags_in_use)
    todo_categories = normalized["todoCategories"]
    schedule_categories = normalized["scheduleCategories"]
    events = normalized["events"]
    for event in events:
        event["tag"] = normalize_schedule_tag(event.get("tag"), schedule_categories)
    todos = []

    for todo in normalized["todos"]:
        if todo.get("category") == "일정":
            if any(event.get("title") == todo.get("title") and event.get("date") == todo.get("date") for event in events):
                continue
            start = todo.get("start")
            if not isinstance(start, str) or not re.fullmatch(r"(?:[01]\d|2[0-3]):[0-5]\d", start):
                start = "09:00"
            end = todo.get("end")
            if not isinstance(end, str) or not re.fullmatch(r"(?:[01]\d|2[0-3]):[0-5]\d", end):
                start_hour, start_minute = (int(part) for part in start.split(":"))
                end_minute = start_hour * 60 + start_minute + 30
                if end_minute >= 24 * 60:
                    start = "23:00"
                    end = "23:30"
                else:
                    end = f"{end_minute // 60:02d}:{end_minute % 60:02d}"
            event_id = f"migrated_{todo['id']}"
            while any(event.get("id") == event_id for event in events):
                event_id = f"{event_id}_1"
            events.append({
                "id": event_id,
                "title": todo["title"],
                "date": todo["date"],
                "start": start,
                "end": end,
                "tag": normalize_schedule_tag(todo.get("tag", "개인"), schedule_categories),
                "notes": todo.get("notes", ""),
                "done": todo.get("status") == "완료",
            })
            continue

        todo["category"] = normalize_todo_category(todo.get("category"), str(todo.get("title", "")), todo_categories)
        todo["priority"] = normalize_priority(todo.get("priority"))
        todos.append(todo)

    normalized["todos"] = todos
    return normalized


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


def patch_item(collection: str, item_id: str, payload: dict[str, Any]) -> dict[str, Any]:
    if not isinstance(payload, dict):
        raise HTTPException(status_code=422, detail="JSON 객체가 필요합니다.")
    allowed = {
        "todos": {"title", "date", "category", "status", "priority", "notes"},
        "events": {"title", "date", "start", "end", "tag", "notes", "done"},
    }[collection]

    def change(data: dict[str, Any]) -> None:
        item = next((row for row in data[collection] if row.get("id") == item_id), None)
        if item is None:
            raise HTTPException(status_code=404, detail="항목을 찾을 수 없습니다.")
        item.update({key: value for key, value in payload.items() if key in allowed})
        if collection == "todos":
            item["category"] = normalize_todo_category(item.get("category"), str(item.get("title", "")), data["todoCategories"])
            item["updatedAt"] = now_kst()
        else:
            item["tag"] = normalize_schedule_tag(item.get("tag"), data["scheduleCategories"])

    update_state(change)
    return {"ok": True}


@app.get("/api/health")
def health() -> dict[str, bool]:
    return {"ok": True}


@app.get("/api/state")
def get_state() -> dict[str, Any]:
    return state_copy()


@app.put("/api/state")
def put_state(payload: dict[str, Any]) -> dict[str, Any]:
    if not valid_state(payload):
        raise HTTPException(status_code=422, detail="planner 상태의 기본 구조가 올바르지 않습니다.")
    global state
    with _lock:
        next_state = normalize_state(payload)
        write_state(next_state)
        state = next_state
        return copy.deepcopy(state)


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
def add_todo_category(payload: dict[str, Any]) -> dict[str, Any]:
    return mutate_categories("todoCategories", "todos", "category", "add", payload)


@app.patch("/api/todo-categories")
def rename_todo_category(payload: dict[str, Any]) -> dict[str, Any]:
    return mutate_categories("todoCategories", "todos", "category", "rename", payload)


@app.delete("/api/todo-categories")
def delete_todo_category(payload: dict[str, Any]) -> dict[str, Any]:
    return mutate_categories("todoCategories", "todos", "category", "delete", payload)


@app.post("/api/schedule-categories")
def add_schedule_category(payload: dict[str, Any]) -> dict[str, Any]:
    return mutate_categories("scheduleCategories", "events", "tag", "add", payload)


@app.patch("/api/schedule-categories")
def rename_schedule_category(payload: dict[str, Any]) -> dict[str, Any]:
    return mutate_categories("scheduleCategories", "events", "tag", "rename", payload)


@app.delete("/api/schedule-categories")
def delete_schedule_category(payload: dict[str, Any]) -> dict[str, Any]:
    return mutate_categories("scheduleCategories", "events", "tag", "delete", payload)


@app.post("/api/todos", status_code=201)
def create_todo(payload: dict[str, Any]) -> dict[str, Any]:
    if not isinstance(payload.get("title"), str) or not payload["title"].strip():
        raise HTTPException(status_code=422, detail="할 일 제목이 필요합니다.")
    category = payload.get("category", "개인")
    if category == "일정":
        raise HTTPException(status_code=422, detail="할 일 분류에 일정을 사용할 수 없습니다.")
    stamp = now_kst()
    todo = {
        "id": new_id("todo"), "title": payload["title"].strip(), "date": require_date(str(payload.get("date", ""))),
        "category": category, "status": payload.get("status", "시작 전"),
        "priority": normalize_priority(payload.get("priority", "중간")), "notes": payload.get("notes", ""),
        "createdAt": stamp, "updatedAt": stamp,
    }
    def change(data: dict[str, Any]) -> None:
        todo["category"] = normalize_todo_category(category, todo["title"], data["todoCategories"])
        data["todos"].append(todo)
    update_state(change)
    return todo


@app.patch("/api/todos/{item_id}")
def edit_todo(item_id: str, payload: dict[str, Any]) -> dict[str, bool]:
    if "date" in payload:
        require_date(str(payload["date"]))
    changes = dict(payload)
    if "category" in changes:
        if changes["category"] == "일정":
            raise HTTPException(status_code=422, detail="할 일 분류에 일정을 사용할 수 없습니다.")
    if "priority" in changes:
        changes["priority"] = normalize_priority(changes["priority"])
    return patch_item("todos", item_id, changes)


@app.delete("/api/todos/{item_id}")
def delete_todo(item_id: str) -> dict[str, bool]:
    def change(data: dict[str, Any]) -> None:
        before = len(data["todos"])
        data["todos"] = [item for item in data["todos"] if item.get("id") != item_id]
        if len(data["todos"]) == before:
            raise HTTPException(status_code=404, detail="할 일을 찾을 수 없습니다.")
    update_state(change)
    return {"ok": True}


@app.post("/api/schedule", status_code=201)
def create_event(payload: dict[str, Any]) -> dict[str, Any]:
    if not isinstance(payload.get("title"), str) or not payload["title"].strip():
        raise HTTPException(status_code=422, detail="일정 제목이 필요합니다.")
    event = {
        "id": new_id("event"), "title": payload["title"].strip(), "date": require_date(str(payload.get("date", ""))),
        "start": payload.get("start", "09:00"), "end": payload.get("end", "10:00"), "tag": payload.get("tag", "개인"),
        "notes": payload.get("notes", ""), "done": bool(payload.get("done", False)),
    }
    def change(data: dict[str, Any]) -> None:
        event["tag"] = normalize_schedule_tag(event["tag"], data["scheduleCategories"])
        data["events"].append(event)
    update_state(change)
    return event


@app.patch("/api/schedule/{item_id}")
def edit_event(item_id: str, payload: dict[str, Any]) -> dict[str, bool]:
    if "date" in payload:
        require_date(str(payload["date"]))
    return patch_item("events", item_id, payload)


@app.delete("/api/schedule/{item_id}")
def delete_event(item_id: str) -> dict[str, bool]:
    def change(data: dict[str, Any]) -> None:
        before = len(data["events"])
        data["events"] = [item for item in data["events"] if item.get("id") != item_id]
        if len(data["events"]) == before:
            raise HTTPException(status_code=404, detail="일정을 찾을 수 없습니다.")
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
    allowed = {"theme", "view", "todoView", "date", "petals"}
    values = {key: value for key, value in payload.items() if key in allowed}
    if "theme" in values and values["theme"] not in {"laze", "raze"}:
        raise HTTPException(status_code=422, detail="theme 값은 laze 또는 raze여야 합니다.")
    if "view" in values and values["view"] not in {"daily", "weekly", "monthly", "components"}:
        raise HTTPException(status_code=422, detail="지원하지 않는 view입니다.")
    if "todoView" in values and values["todoView"] not in {"list", "board"}:
        raise HTTPException(status_code=422, detail="todoView 값은 list 또는 board여야 합니다.")
    if "date" in values:
        require_date(str(values["date"]))
    result = update_state(lambda data: data["prefs"].update(values))
    return result["prefs"]


@app.post("/api/reset")
def reset_state() -> dict[str, Any]:
    global state
    with _lock:
        next_state = sample_state()
        write_state(next_state)
        state = next_state
        return copy.deepcopy(state)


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
