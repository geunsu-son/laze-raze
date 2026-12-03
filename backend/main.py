from __future__ import annotations

import copy
import hmac
import ipaddress
import json
import math
import os
import re
import shutil
import tempfile
import threading
import uuid
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

from fastapi import FastAPI, File, HTTPException, Query, Request, Response, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse


ROOT_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = ROOT_DIR / "data"
STATE_PATH = DATA_DIR / "planner.json"
MEDIA_DIR = DATA_DIR / "media"
MAX_MEDIA_BYTES = 10 * 1024 * 1024
DIST_DIR = ROOT_DIR / "frontend" / "dist"
KST = ZoneInfo("Asia/Seoul")
_lock = threading.RLock()
DEFAULT_CATEGORIES = ["공부", "부동산", "업무", "개인", "기타", "건강", "이동", "약속"]
LEGACY_IMPORTANT_PRIORITIES = {"높음", "high"}
RAZE_PRESETS = {
    "neon-city": {"border": "#2E2A66"},
    "teal-night": {"border": "#1A4D5C"},
    "amber-navy": {"border": "#46578A"},
}
RAZE_COLOR_KEYS = {"bg", "card", "border", "primary", "secondary", "tertiary", "text"}
RAZE_HEX_RE = re.compile(r"^#[0-9A-Fa-f]{6}$")
TAG_COLORS = ("rose", "sage", "sky", "amber", "violet", "slate", "coral", "teal")
TAG_COLOR_SET = set(TAG_COLORS)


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
            "important": priority == "높음",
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
            "important": False, "memo": "", "done": False,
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
            "2026-11-30": [{"id": "diary_20261130_1", "text": "월요일이라 천천히 시동을 걸었다. 청약 일정을 확인하고, 오후에는 시안 리뷰를 마무리할 생각이다. 점심 산책은 꼭 다녀오기.", "createdAt": "2026-11-30T08:34:00+09:00", "updatedAt": "2026-11-30T08:34:00+09:00"}],
            "2026-11-29": [{"id": "diary_20261129_1", "text": "집에서 커피를 내려 마시며 다음 주 일정을 정리했다. 해야 할 일을 조금 적어두니 마음이 가벼워졌다.", "createdAt": "2026-11-29T18:20:00+09:00", "updatedAt": "2026-11-29T18:20:00+09:00"}],
            "2026-11-26": [{"id": "diary_20261126_1", "text": "바람이 차가워져서 산책 뒤 따뜻한 차를 마셨다. 저녁은 간단하게 먹고 일찍 쉬었다.", "createdAt": "2026-11-26T21:08:00+09:00", "updatedAt": "2026-11-26T21:08:00+09:00"}],
        },
        "weeklyNotes": {
            "2026-W49": {"text": "이번 주에는 꼭 필요한 일부터 차분히 처리하고, 저녁 산책 시간을 지켜보기.", "updatedAt": "2026-11-30T08:40:00+09:00"}
        },
        "prefs": {"theme": "laze", "fontFamily": "noto-sans-kr", "view": "daily", "todoView": "list", "date": "2026-11-30", "petals": True},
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


def normalize_important(important: Any = None, legacy_priority: Any = None) -> bool:
    if isinstance(important, bool):
        return important
    return isinstance(legacy_priority, str) and legacy_priority in LEGACY_IMPORTANT_PRIORITIES


def normalize_state(value: dict[str, Any]) -> dict[str, Any]:
    normalized = copy.deepcopy(value)
    prefs = normalized.get("prefs")
    if isinstance(prefs, dict):
        font_family = prefs.get("fontFamily")
        if not isinstance(font_family, str) or font_family not in {"noto-sans-kr", "pretendard", "barlow"}:
            prefs["fontFamily"] = "noto-sans-kr"
        baseline = prefs.get("kcalBaseline", 2200)
        prefs["kcalBaseline"] = baseline if isinstance(baseline, int) and not isinstance(baseline, bool) and 1000 <= baseline <= 5000 else 2200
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
    schema_version = normalized.get("schemaVersion", 1)
    if isinstance(schema_version, bool) or not isinstance(schema_version, int):
        schema_version = 1
    migrating_tags = schema_version < 2

    tags = normalized.get("tags", [])
    if not isinstance(tags, list):
        tags = []
    tags = [tag for tag in tags if isinstance(tag, dict) and isinstance(tag.get("id"), str) and isinstance(tag.get("name"), str)]
    tag_by_name = {tag["name"].strip().casefold(): tag for tag in tags if tag["name"].strip()}
    tag_by_id = {tag["id"]: tag for tag in tags}
    category_names: list[str] = []

    def add_category_name(raw_name: Any) -> None:
        if isinstance(raw_name, str) and raw_name.strip() and raw_name.strip().casefold() not in {name.casefold() for name in category_names}:
            category_names.append(raw_name.strip())

    if migrating_tags:
        for source in (normalized.get("categories"), normalized.get("todoCategories"), normalized.get("scheduleCategories")):
            if isinstance(source, list):
                for item in source:
                    add_category_name(item)
        if not category_names:
            for item in DEFAULT_CATEGORIES:
                add_category_name(item)
        for todo in todos:
            if isinstance(todo, dict):
                add_category_name(todo.get("category"))
        for event in events:
            if isinstance(event, dict):
                add_category_name(event.get("category") or event.get("tag"))

        stamp = now_kst()
        category_tag_ids: set[str] = set()
        for order, name in enumerate(category_names):
            key = name.casefold()
            tag = tag_by_name.get(key)
            if tag is None:
                tag = {
                    "id": f"tag_{uuid.uuid4().hex}",
                    "name": name,
                    "memo": "",
                    "color": TAG_COLORS[order % len(TAG_COLORS)],
                    "archived": False,
                    "order": order,
                    "createdAt": stamp,
                    "updatedAt": stamp,
                }
                tags.append(tag)
                tag_by_name[key] = tag
                tag_by_id[tag["id"]] = tag
            category_tag_ids.add(tag["id"])
            tag.setdefault("memo", "")
            tag.setdefault("color", TAG_COLORS[order % len(TAG_COLORS)])
            tag.setdefault("archived", False)
            tag.setdefault("order", order)
            tag.setdefault("createdAt", stamp)
            tag.setdefault("updatedAt", stamp)
    else:
        category_tag_ids = set()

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
        category = todo.pop("category", None)
        if migrating_tags and isinstance(category, str) and category.strip():
            tag = tag_by_name.get(category.strip().casefold())
            if tag:
                todo["tagIds"] = [tag["id"]]
                todo["primaryTagId"] = tag["id"]
        tag_ids = todo.get("tagIds", [])
        if not isinstance(tag_ids, list):
            tag_ids = []
        todo["tagIds"] = list(dict.fromkeys(tag_id for tag_id in tag_ids if isinstance(tag_id, str) and tag_id in tag_by_id))[:5]
        primary_tag_id = todo.get("primaryTagId")
        if primary_tag_id not in todo["tagIds"]:
            primary_tag_id = todo["tagIds"][0] if todo["tagIds"] else None
        todo["primaryTagId"] = primary_tag_id
        todo["important"] = normalize_important(todo.get("important"), todo.get("priority"))
        todo.pop("priority", None)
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
            "important": False,
            "date": event.get("date"),
            "startTime": start,
            "durationMin": duration,
            "memo": event.get("notes", ""),
            "done": done,
            "createdAt": event.get("createdAt") or stamp,
            "updatedAt": event.get("updatedAt") or stamp,
        }
        event_tag_name = event.get("category") or event.get("tag")
        tag = tag_by_name.get(event_tag_name.strip().casefold()) if migrating_tags and isinstance(event_tag_name, str) else None
        todo["tagIds"] = [tag["id"]] if tag else []
        todo["primaryTagId"] = tag["id"] if tag else None
        if done:
            todo["completedAt"] = event.get("updatedAt") or stamp
        normalized_todos.append(todo)
        todo_ids.add(event_id)
        legacy_ids.add(event_id)

    normalized["todos"] = normalized_todos
    if migrating_tags:
        used_tag_ids = {tag_id for todo in normalized_todos for tag_id in todo["tagIds"]}
        for tag in tags:
            if tag["id"] in category_tag_ids:
                tag["archived"] = tag["id"] not in used_tag_ids
    normalized["tags"] = tags
    for collection in ("meals", "workouts", "inbody"):
        if not isinstance(normalized.get(collection), list):
            normalized[collection] = []
    if not isinstance(normalized.get("healthWeeks"), dict):
        normalized["healthWeeks"] = {}
    diaries = normalized.get("diaries")
    if not isinstance(diaries, dict):
        diaries = {}
    normalized_diaries: dict[str, list[dict[str, str]]] = {}
    for item_date, value in diaries.items():
        if not isinstance(item_date, str):
            continue
        source_notes = [value] if isinstance(value, dict) else value if isinstance(value, list) else []
        notes: list[dict[str, str]] = []
        for index, entry in enumerate(source_notes):
            if not isinstance(entry, dict) or not isinstance(entry.get("text"), str):
                continue
            updated_at = entry.get("updatedAt") if isinstance(entry.get("updatedAt"), str) else now_kst()
            note_id = entry.get("id") if isinstance(entry.get("id"), str) and entry["id"] else f"diary_{item_date.replace('-', '')}_{index + 1}"
            if any(existing["id"] == note_id for existing in notes):
                note_id = f"{note_id}_{index + 1}"
            created_at = entry.get("createdAt") if isinstance(entry.get("createdAt"), str) else updated_at
            notes.append({"id": note_id, "text": entry["text"], "createdAt": created_at, "updatedAt": updated_at})
        if notes:
            normalized_diaries[item_date] = notes
    normalized["diaries"] = normalized_diaries
    normalized["schemaVersion"] = max(schema_version, 3)
    normalized["events"] = remaining_events
    for event in remaining_events:
        if isinstance(event, dict):
            event.pop("category", None)
            event.pop("tag", None)
    normalized.pop("categories", None)
    normalized.pop("todoCategories", None)
    normalized.pop("scheduleCategories", None)
    return normalized


def public_state(value: dict[str, Any]) -> dict[str, Any]:
    return {
        "schemaVersion": value["schemaVersion"],
        "todos": copy.deepcopy(value["todos"]),
        "tags": copy.deepcopy(value["tags"]),
        "meals": copy.deepcopy(value["meals"]),
        "workouts": copy.deepcopy(value["workouts"]),
        "inbody": copy.deepcopy(value["inbody"]),
        "healthWeeks": copy.deepcopy(value["healthWeeks"]),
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


def backup_state(prefix: str = "planner-migration") -> None:
    if not STATE_PATH.is_file():
        return
    backup_dir = DATA_DIR / "backups"
    backup_dir.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(KST).strftime("%Y%m%d-%H%M%S")
    shutil.copy2(STATE_PATH, backup_dir / f"{prefix}-{stamp}.json")


def read_initial_state() -> dict[str, Any]:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    try:
        value = json.loads(STATE_PATH.read_text(encoding="utf-8"))
        if valid_state(value):
            normalized = normalize_state(value)
            if normalized != value:
                if value.get("schemaVersion") == 2 and normalized["schemaVersion"] == 3:
                    backup_state("planner-pre-health")
                else:
                    backup_state()
                write_state(normalized)
            return normalized
    except (OSError, json.JSONDecodeError):
        pass
    if STATE_PATH.exists():
        backup_state()
    value = normalize_state(sample_state())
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
    if request.method in {"POST", "PUT", "PATCH", "DELETE"}:
        token = configured_api_token()
        if token:
            supplied = request.headers.get("X-Laze-Token")
            client_host = request.client.host if request.client else ""
            if not write_request_authorized(token, supplied, client_host):
                return JSONResponse(status_code=401, content={"detail": "쓰기 요청에 유효한 X-Laze-Token이 필요합니다."})
    response = await call_next(request)
    if request.url.path.startswith("/api/"):
        response.headers["Cache-Control"] = "no-store"
    return response


def configured_api_token() -> str | None:
    environment_token = os.environ.get("LAZE_TOKEN")
    if environment_token:
        return environment_token
    try:
        config = json.loads((DATA_DIR / "config.json").read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None
    token = config.get("apiToken") if isinstance(config, dict) else None
    return token if isinstance(token, str) and token else None


def is_trusted_client(host: str) -> bool:
    try:
        address = ipaddress.ip_address(host.split("%", 1)[0])
    except ValueError:
        return False
    return address.is_loopback or address.is_private or address.is_link_local


def write_request_authorized(token: str | None, supplied: str | None, host: str) -> bool:
    if not token:
        return True
    if supplied is not None:
        return hmac.compare_digest(supplied, token)
    return is_trusted_client(host)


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


MEAL_TYPES = {"아침", "점심", "저녁", "간식"}
WORKOUT_STATUSES = {"예정", "완료", "스킵"}
WORKOUT_KINDS = {"와드", "기타"}
HEALTH_COMMON_FIELDS = {"date", "time", "title", "content", "comment", "photos", "externalId", "source"}
HEALTH_FIELDS = {
    "meals": HEALTH_COMMON_FIELDS | {"mealType", "kcal"},
    "workouts": HEALTH_COMMON_FIELDS | {"status", "workoutKind"},
    "inbody": HEALTH_COMMON_FIELDS | {"metrics"},
}


def normalize_health_record(kind: str, payload: dict[str, Any], existing: dict[str, Any] | None = None) -> dict[str, Any]:
    if not isinstance(payload, dict):
        raise HTTPException(status_code=422, detail="JSON 객체가 필요합니다.")
    values = {key: value for key, value in payload.items() if key in HEALTH_FIELDS[kind]}
    item = {**(existing or {}), **values}
    item_date = item.get("date")
    if not isinstance(item_date, str):
        raise HTTPException(status_code=422, detail="날짜는 YYYY-MM-DD 형식이어야 합니다.")
    item_date = require_date(item_date)
    item_time = item.get("time")
    if item_time in (None, ""):
        item_time = None
    elif not isinstance(item_time, str) or not re.fullmatch(r"(?:[01]\d|2[0-3]):[0-5]\d", item_time):
        raise HTTPException(status_code=422, detail="시간은 HH:MM 또는 null이어야 합니다.")
    title = item.get("title", "인바디" if kind == "inbody" else "")
    if not isinstance(title, str) or not title.strip():
        raise HTTPException(status_code=422, detail="제목이 필요합니다.")
    content = item.get("content", "")
    comment = item.get("comment", "")
    if not isinstance(content, str) or not isinstance(comment, str):
        raise HTTPException(status_code=422, detail="내용과 코멘트는 문자열이어야 합니다.")
    photos = item.get("photos", [])
    if not isinstance(photos, list) or any(
        not isinstance(photo, dict) or any(not isinstance(photo.get(key), str) or not photo[key] for key in ("id", "url", "name"))
        for photo in photos
    ):
        raise HTTPException(status_code=422, detail="photos는 id, url, name이 있는 객체 배열이어야 합니다.")
    external_id = item.get("externalId")
    if external_id == "":
        external_id = None
    if external_id is not None and not isinstance(external_id, str):
        raise HTTPException(status_code=422, detail="externalId는 문자열 또는 null이어야 합니다.")
    source = item.get("source", "ui")
    if not isinstance(source, str) or not source.strip():
        raise HTTPException(status_code=422, detail="source는 비어 있지 않은 문자열이어야 합니다.")
    stamp = now_kst()
    normalized = {
        "id": existing["id"] if existing else new_id({"meals": "meal", "workouts": "wo", "inbody": "ib"}[kind]),
        "date": item_date,
        "time": item_time,
        "title": title.strip(),
        "content": content,
        "comment": comment,
        "photos": [{key: photo[key] for key in ("id", "url", "name")} for photo in photos],
        "externalId": external_id,
        "source": source.strip(),
        "createdAt": existing.get("createdAt", stamp) if existing else stamp,
        "updatedAt": stamp,
    }
    if kind == "meals":
        meal_type = item.get("mealType", "간식")
        kcal = item.get("kcal")
        if not isinstance(meal_type, str) or meal_type not in MEAL_TYPES:
            raise HTTPException(status_code=422, detail="mealType은 아침, 점심, 저녁, 간식 중 하나여야 합니다.")
        if kcal is not None and (isinstance(kcal, bool) or not isinstance(kcal, int) or not 0 <= kcal <= 5000):
            raise HTTPException(status_code=422, detail="kcal은 0~5000 정수 또는 null이어야 합니다.")
        normalized.update({"mealType": meal_type, "kcal": kcal})
    elif kind == "workouts":
        status = item.get("status", "예정")
        workout_kind = item.get("workoutKind", "기타")
        if not isinstance(status, str) or status not in WORKOUT_STATUSES:
            raise HTTPException(status_code=422, detail="status는 예정, 완료, 스킵 중 하나여야 합니다.")
        if not isinstance(workout_kind, str) or workout_kind not in WORKOUT_KINDS:
            raise HTTPException(status_code=422, detail="workoutKind은 와드 또는 기타여야 합니다.")
        normalized.update({"status": status, "workoutKind": workout_kind})
    else:
        metrics = item.get("metrics")
        if metrics is not None:
            metric_keys = {"weightKg", "muscleKg", "fatPct"}
            if not isinstance(metrics, dict) or any(key not in metric_keys for key in metrics):
                raise HTTPException(status_code=422, detail="metrics에는 weightKg, muscleKg, fatPct만 사용할 수 있습니다.")
            if any(isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(float(value)) for value in metrics.values()):
                raise HTTPException(status_code=422, detail="인바디 수치는 유한한 숫자여야 합니다.")
            metrics = {key: value for key, value in metrics.items()}
        normalized["metrics"] = metrics
    return normalized


def filtered_health_records(collection: str, item_date: str | None, date_from: str | None, date_to: str | None, status: str | None = None) -> list[dict[str, Any]]:
    if item_date:
        require_date(item_date)
    if date_from:
        require_date(date_from)
    if date_to:
        require_date(date_to)
    if date_from and date_to and date_from > date_to:
        raise HTTPException(status_code=422, detail="from은 to보다 늦을 수 없습니다.")
    if status is not None and status not in WORKOUT_STATUSES:
        raise HTTPException(status_code=422, detail="지원하지 않는 운동 상태입니다.")
    rows = [
        row for row in state_copy()[collection]
        if (not item_date or row["date"] == item_date)
        and (not date_from or row["date"] >= date_from)
        and (not date_to or row["date"] <= date_to)
        and (status is None or row.get("status") == status)
    ]
    return sorted(rows, key=lambda row: (row["date"], row.get("time") or "", row["id"]))


def create_or_upsert_health_record(collection: str, payload: dict[str, Any], response: Response) -> dict[str, Any]:
    if not isinstance(payload, dict):
        raise HTTPException(status_code=422, detail="JSON 객체가 필요합니다.")
    external_id = payload.get("externalId")
    record_id = ""
    created = True

    def change(data: dict[str, Any]) -> None:
        nonlocal record_id, created
        rows = data[collection]
        existing = next((row for row in rows if external_id and row.get("externalId") == external_id), None)
        item = normalize_health_record(collection, payload, existing)
        record_id = item["id"]
        created = existing is None
        if existing is None:
            rows.append(item)
        else:
            rows[rows.index(existing)] = item

    result = update_state(change)
    response.status_code = 201 if created else 200
    return next(row for row in result[collection] if row["id"] == record_id)


def patch_health_record(collection: str, item_id: str, payload: dict[str, Any]) -> dict[str, Any]:
    if not isinstance(payload, dict):
        raise HTTPException(status_code=422, detail="JSON 객체가 필요합니다.")
    def change(data: dict[str, Any]) -> None:
        rows = data[collection]
        existing = next((row for row in rows if row.get("id") == item_id), None)
        if existing is None:
            raise HTTPException(status_code=404, detail="건강 기록을 찾을 수 없습니다.")
        rows[rows.index(existing)] = normalize_health_record(collection, payload, existing)
    result = update_state(change)
    return next(row for row in result[collection] if row["id"] == item_id)


def delete_health_record(collection: str, item_id: str) -> None:
    def change(data: dict[str, Any]) -> None:
        rows = data[collection]
        before = len(rows)
        data[collection] = [row for row in rows if row.get("id") != item_id]
        if len(data[collection]) == before:
            raise HTTPException(status_code=404, detail="건강 기록을 찾을 수 없습니다.")

    update_state(change)


def require_iso_week(value: str) -> tuple[str, date]:
    if not re.fullmatch(r"\d{4}-W\d{2}", value):
        raise HTTPException(status_code=422, detail="주 키는 YYYY-Www 형식이어야 합니다.")
    try:
        monday = date.fromisocalendar(int(value[:4]), int(value[-2:]), 1)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail="유효하지 않은 ISO 주입니다.") from exc
    return value, monday


def normalized_todo_tags(tag_ids: Any, primary_tag_id: Any, tags: list[dict[str, Any]], primary_supplied: bool) -> tuple[list[str], str | None]:
    if not isinstance(tag_ids, list) or any(not isinstance(tag_id, str) for tag_id in tag_ids):
        raise HTTPException(status_code=422, detail="tagIds는 태그 id 문자열 배열이어야 합니다.")
    unique_ids = list(dict.fromkeys(tag_ids))
    if len(unique_ids) > 5:
        raise HTTPException(status_code=422, detail="태그는 할 일 하나에 최대 5개까지 지정할 수 있습니다.")
    known_ids = {tag.get("id") for tag in tags}
    if any(tag_id not in known_ids for tag_id in unique_ids):
        raise HTTPException(status_code=422, detail="존재하지 않는 태그가 포함되어 있습니다.")
    if primary_tag_id is not None and not isinstance(primary_tag_id, str):
        raise HTTPException(status_code=422, detail="primaryTagId는 태그 id 또는 null이어야 합니다.")
    if primary_tag_id is not None and primary_tag_id not in unique_ids:
        if primary_supplied:
            raise HTTPException(status_code=422, detail="대표 태그는 tagIds 안에 있어야 합니다.")
        primary_tag_id = None
    if primary_tag_id is None and unique_ids:
        primary_tag_id = unique_ids[0]
    return unique_ids, primary_tag_id


def tag_name_exists(name: str, tags: list[dict[str, Any]], except_id: str | None = None) -> bool:
    key = name.strip().casefold()
    return any(tag.get("id") != except_id and isinstance(tag.get("name"), str) and tag["name"].strip().casefold() == key for tag in tags)


def patch_item(item_id: str, payload: dict[str, Any]) -> dict[str, Any]:
    if not isinstance(payload, dict):
        raise HTTPException(status_code=422, detail="JSON 객체가 필요합니다.")
    allowed = {"title", "date", "important", "priority", "memo", "done", "startTime", "durationMin", "tagIds", "primaryTagId"}
    if "important" in payload and not isinstance(payload["important"], bool):
        raise HTTPException(status_code=422, detail="중요 여부는 true 또는 false여야 합니다.")

    def change(data: dict[str, Any]) -> dict[str, Any]:
        item = next((row for row in data["todos"] if row.get("id") == item_id), None)
        if item is None:
            raise HTTPException(status_code=404, detail="할 일을 찾을 수 없습니다.")
        changes = {key: value for key, value in payload.items() if key in allowed}
        if "important" not in changes and "priority" in changes:
            changes["important"] = normalize_important(legacy_priority=changes["priority"])
        changes.pop("priority", None)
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
        if "tagIds" in changes or "primaryTagId" in changes:
            next_tag_ids = changes.get("tagIds", item.get("tagIds", []))
            next_primary = changes.get("primaryTagId", item.get("primaryTagId"))
            tag_ids, primary_tag_id = normalized_todo_tags(next_tag_ids, next_primary, data["tags"], "primaryTagId" in changes)
            changes["tagIds"] = tag_ids
            changes["primaryTagId"] = primary_tag_id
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
        item.pop("category", None)
        item["important"] = normalize_important(item.get("important"), item.get("priority"))
        item.pop("priority", None)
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


@app.get("/api/meals")
def get_meals(date: str | None = None, date_from: str | None = Query(default=None, alias="from"), to: str | None = None) -> list[dict[str, Any]]:
    return filtered_health_records("meals", date, date_from, to)


@app.post("/api/meals", status_code=201)
def create_meal(payload: dict[str, Any], response: Response) -> dict[str, Any]:
    return create_or_upsert_health_record("meals", payload, response)


@app.patch("/api/meals/{item_id}")
def edit_meal(item_id: str, payload: dict[str, Any]) -> dict[str, Any]:
    return patch_health_record("meals", item_id, payload)


@app.delete("/api/meals/{item_id}")
def remove_meal(item_id: str) -> dict[str, bool]:
    delete_health_record("meals", item_id)
    return {"ok": True}


@app.get("/api/workouts")
def get_workouts(date: str | None = None, date_from: str | None = Query(default=None, alias="from"), to: str | None = None, status: str | None = None) -> list[dict[str, Any]]:
    return filtered_health_records("workouts", date, date_from, to, status)


@app.post("/api/workouts", status_code=201)
def create_workout(payload: dict[str, Any], response: Response) -> dict[str, Any]:
    return create_or_upsert_health_record("workouts", payload, response)


@app.patch("/api/workouts/{item_id}")
def edit_workout(item_id: str, payload: dict[str, Any]) -> dict[str, Any]:
    return patch_health_record("workouts", item_id, payload)


@app.delete("/api/workouts/{item_id}")
def remove_workout(item_id: str) -> dict[str, bool]:
    delete_health_record("workouts", item_id)
    return {"ok": True}


@app.get("/api/inbody")
def get_inbody(date: str | None = None, date_from: str | None = Query(default=None, alias="from"), to: str | None = None) -> list[dict[str, Any]]:
    return filtered_health_records("inbody", date, date_from, to)


@app.post("/api/inbody", status_code=201)
def create_inbody(payload: dict[str, Any], response: Response) -> dict[str, Any]:
    return create_or_upsert_health_record("inbody", payload, response)


@app.patch("/api/inbody/{item_id}")
def edit_inbody(item_id: str, payload: dict[str, Any]) -> dict[str, Any]:
    return patch_health_record("inbody", item_id, payload)


@app.delete("/api/inbody/{item_id}")
def remove_inbody(item_id: str) -> dict[str, bool]:
    delete_health_record("inbody", item_id)
    return {"ok": True}


@app.get("/api/health-weeks/{week}")
def get_health_week(week: str) -> dict[str, Any]:
    week, _ = require_iso_week(week)
    record = state_copy()["healthWeeks"].get(week)
    return record or {"week": week, "summary": "", "comment": "", "createdAt": None, "updatedAt": None}


@app.put("/api/health-weeks/{week}")
def put_health_week(week: str, payload: dict[str, Any]) -> dict[str, Any]:
    week, _ = require_iso_week(week)
    if not isinstance(payload, dict):
        raise HTTPException(status_code=422, detail="JSON 객체가 필요합니다.")
    summary = payload.get("summary", "")
    comment = payload.get("comment", "")
    if not isinstance(summary, str) or not isinstance(comment, str):
        raise HTTPException(status_code=422, detail="summary와 comment는 문자열이어야 합니다.")
    record: dict[str, Any] = {}

    def change(data: dict[str, Any]) -> None:
        nonlocal record
        previous = data["healthWeeks"].get(week, {})
        stamp = now_kst()
        record = {
            "week": week,
            "summary": summary,
            "comment": comment,
            "createdAt": previous.get("createdAt", stamp),
            "updatedAt": stamp,
        }
        data["healthWeeks"][week] = record

    update_state(change)
    return record


@app.get("/api/health-overview")
def health_overview(week: str) -> dict[str, Any]:
    week, monday = require_iso_week(week)
    sunday = monday + timedelta(days=6)
    start, end = monday.isoformat(), sunday.isoformat()
    data = state_copy()
    meals = filtered_health_records("meals", None, start, end)
    workouts = filtered_health_records("workouts", None, start, end)
    inbody = filtered_health_records("inbody", None, start, end)
    days = []
    for offset in range(7):
        day = (monday + timedelta(days=offset)).isoformat()
        day_meals = [meal for meal in meals if meal["date"] == day]
        days.append({"date": day, "kcal": sum(meal["kcal"] or 0 for meal in day_meals), "meals": len(day_meals)})
    return {
        "week": week,
        "baseline": data["prefs"].get("kcalBaseline", 2200),
        "days": days,
        "meals": meals,
        "workouts": workouts,
        "inbody": inbody,
        "healthWeek": data["healthWeeks"].get(week) or {"week": week, "summary": "", "comment": "", "createdAt": None, "updatedAt": None},
    }


@app.post("/api/media", status_code=201)
async def upload_media(file: UploadFile = File(...)) -> dict[str, str]:
    media_types = {"image/jpeg": (".jpg", lambda raw: raw.startswith(b"\xff\xd8\xff")), "image/png": (".png", lambda raw: raw.startswith(b"\x89PNG\r\n\x1a\n")), "image/webp": (".webp", lambda raw: raw.startswith(b"RIFF") and raw[8:12] == b"WEBP")}
    image = media_types.get((file.content_type or "").lower())
    if image is None:
        raise HTTPException(status_code=415, detail="JPEG, PNG, WebP 이미지만 업로드할 수 있습니다.")
    content = await file.read(MAX_MEDIA_BYTES + 1)
    if not content or len(content) > MAX_MEDIA_BYTES:
        raise HTTPException(status_code=413, detail="이미지는 10MB 이하여야 합니다.")
    extension, matches_signature = image
    if not matches_signature(content):
        raise HTTPException(status_code=415, detail="파일 내용이 이미지 형식과 일치하지 않습니다.")
    MEDIA_DIR.mkdir(parents=True, exist_ok=True)
    file_name = uuid.uuid4().hex + extension
    (MEDIA_DIR / file_name).write_bytes(content)
    return {"id": "media_" + file_name.rsplit(".", 1)[0], "url": "/media/" + file_name, "name": Path(file.filename or "image").name}


@app.get("/media/{file_name:path}")
def get_media(file_name: str) -> FileResponse:
    if not re.fullmatch(r"[0-9a-f]{32}\.(?:jpg|png|webp)", file_name):
        raise HTTPException(status_code=404, detail="이미지를 찾을 수 없습니다.")
    path = (MEDIA_DIR / file_name).resolve()
    if path.parent != MEDIA_DIR.resolve() or not path.is_file():
        raise HTTPException(status_code=404, detail="이미지를 찾을 수 없습니다.")
    media_type = {".jpg": "image/jpeg", ".png": "image/png", ".webp": "image/webp"}[path.suffix]
    return FileResponse(path, media_type=media_type)


@app.get("/api/tags")
def get_tags() -> list[dict[str, Any]]:
    data = state_copy()
    counts = {tag["id"]: {"todoCount": 0, "openCount": 0} for tag in data["tags"]}
    for todo in data["todos"]:
        for tag_id in todo.get("tagIds", []):
            if tag_id in counts:
                counts[tag_id]["todoCount"] += 1
                if not todo.get("done"):
                    counts[tag_id]["openCount"] += 1
    return [
        {**tag, **counts[tag["id"]]}
        for tag in sorted(data["tags"], key=lambda item: item.get("order", 0))
    ]


@app.post("/api/tags", status_code=201)
def create_tag(payload: dict[str, Any]) -> dict[str, Any]:
    name = payload.get("name")
    if not isinstance(name, str) or not 1 <= len(name.strip()) <= 30:
        raise HTTPException(status_code=422, detail="태그 이름은 1~30자여야 합니다.")
    name = name.strip()
    memo = payload.get("memo", "")
    color = payload.get("color", "rose")
    archived = payload.get("archived", False)
    order = payload.get("order")
    if not isinstance(memo, str):
        raise HTTPException(status_code=422, detail="태그 메모는 문자열이어야 합니다.")
    if not isinstance(color, str) or color not in TAG_COLOR_SET:
        raise HTTPException(status_code=422, detail="지원하지 않는 태그 색입니다.")
    if not isinstance(archived, bool):
        raise HTTPException(status_code=422, detail="보관 여부는 true 또는 false여야 합니다.")
    if order is not None and (isinstance(order, bool) or not isinstance(order, (int, float)) or not math.isfinite(float(order))):
        raise HTTPException(status_code=422, detail="태그 순서는 숫자여야 합니다.")
    stamp = now_kst()

    def change(data: dict[str, Any]) -> dict[str, Any]:
        if tag_name_exists(name, data["tags"]):
            raise HTTPException(status_code=409, detail="이미 존재하는 태그 이름입니다.")
        next_order = order if order is not None else max((tag.get("order", -1) for tag in data["tags"]), default=-1) + 1
        tag = {"id": new_id("tag"), "name": name, "memo": memo, "color": color, "archived": archived, "order": next_order, "createdAt": stamp, "updatedAt": stamp}
        data["tags"].append(tag)
        return tag

    return update_state(change)["tags"][-1]


@app.patch("/api/tags/{tag_id}")
def patch_tag(tag_id: str, payload: dict[str, Any]) -> dict[str, Any]:
    if not isinstance(payload, dict):
        raise HTTPException(status_code=422, detail="JSON 객체가 필요합니다.")
    values = {key: value for key, value in payload.items() if key in {"name", "memo", "color", "archived", "order"}}
    if "name" in values:
        if not isinstance(values["name"], str) or not 1 <= len(values["name"].strip()) <= 30:
            raise HTTPException(status_code=422, detail="태그 이름은 1~30자여야 합니다.")
        values["name"] = values["name"].strip()
    if "memo" in values and not isinstance(values["memo"], str):
        raise HTTPException(status_code=422, detail="태그 메모는 문자열이어야 합니다.")
    if "color" in values and (not isinstance(values["color"], str) or values["color"] not in TAG_COLOR_SET):
        raise HTTPException(status_code=422, detail="지원하지 않는 태그 색입니다.")
    if "archived" in values and not isinstance(values["archived"], bool):
        raise HTTPException(status_code=422, detail="보관 여부는 true 또는 false여야 합니다.")
    if "order" in values and (isinstance(values["order"], bool) or not isinstance(values["order"], (int, float)) or not math.isfinite(float(values["order"]))):
        raise HTTPException(status_code=422, detail="태그 순서는 숫자여야 합니다.")

    def change(data: dict[str, Any]) -> None:
        tag = next((item for item in data["tags"] if item.get("id") == tag_id), None)
        if tag is None:
            raise HTTPException(status_code=404, detail="태그를 찾을 수 없습니다.")
        if "name" in values and tag_name_exists(values["name"], data["tags"], tag_id):
            raise HTTPException(status_code=409, detail="이미 존재하는 태그 이름입니다.")
        tag.update(values)
        tag["updatedAt"] = now_kst()

    result = update_state(change)
    return next(item for item in result["tags"] if item.get("id") == tag_id)


@app.delete("/api/tags/{tag_id}")
def delete_tag(tag_id: str) -> dict[str, bool]:
    def change(data: dict[str, Any]) -> None:
        before = len(data["tags"])
        data["tags"] = [tag for tag in data["tags"] if tag.get("id") != tag_id]
        if len(data["tags"]) == before:
            raise HTTPException(status_code=404, detail="태그를 찾을 수 없습니다.")
        for todo in data["todos"]:
            todo["tagIds"] = [value for value in todo.get("tagIds", []) if value != tag_id]
            if todo.get("primaryTagId") == tag_id:
                todo["primaryTagId"] = todo["tagIds"][0] if todo["tagIds"] else None

    update_state(change)
    return {"ok": True}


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
    if "important" in payload and not isinstance(payload["important"], bool):
        raise HTTPException(status_code=422, detail="중요 여부는 true 또는 false여야 합니다.")
    stamp = now_kst()
    todo = {
        "id": new_id("todo"), "title": payload["title"].strip(), "date": item_date,
        "startTime": start_time or None, "durationMin": duration,
        "important": normalize_important(payload.get("important"), payload.get("priority")),
        "memo": payload.get("memo", "") if isinstance(payload.get("memo", ""), str) else "",
        "done": done,
        "tagIds": [], "primaryTagId": None,
        "createdAt": stamp, "updatedAt": stamp,
    }
    if done:
        todo["completedAt"] = stamp
    def change(data: dict[str, Any]) -> None:
        todo["tagIds"], todo["primaryTagId"] = normalized_todo_tags(
            payload.get("tagIds", []), payload.get("primaryTagId"), data["tags"], "primaryTagId" in payload
        )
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
    notes = payload.get("notes")
    if isinstance(notes, list):
        record_notes: list[dict[str, str]] = []
        seen_ids: set[str] = set()
        for entry in notes:
            if not isinstance(entry, dict) or not isinstance(entry.get("id"), str) or not entry["id"].strip() or not isinstance(entry.get("text"), str):
                raise HTTPException(status_code=422, detail="일기 메모에는 id와 text 문자열이 필요합니다.")
            if entry["id"] in seen_ids:
                raise HTTPException(status_code=422, detail="일기 메모 id가 중복되었습니다.")
            seen_ids.add(entry["id"])
            stamp = now_kst()
            created_at = entry.get("createdAt") if isinstance(entry.get("createdAt"), str) else stamp
            updated_at = entry.get("updatedAt") if isinstance(entry.get("updatedAt"), str) else stamp
            record_notes.append({"id": entry["id"], "text": entry["text"], "createdAt": created_at, "updatedAt": updated_at})
        update_state(lambda data: data["diaries"].__setitem__(item_date, record_notes) if record_notes else data["diaries"].pop(item_date, None))
        return {"notes": record_notes}

    content = payload.get("content")
    if not isinstance(content, str):
        raise HTTPException(status_code=422, detail="notes 배열이 필요합니다.")
    record = {"text": content, "updatedAt": now_kst()}
    legacy_id = f"diary_{item_date.replace('-', '')}_1"
    update_state(lambda data: data["diaries"].__setitem__(item_date, [{"id": legacy_id, "text": record["text"], "createdAt": record["updatedAt"], "updatedAt": record["updatedAt"]}]))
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
    allowed = {"theme", "fontFamily", "view", "todoView", "date", "petals", "razePreset", "razeColors", "kcalBaseline"}
    values = {key: value for key, value in payload.items() if key in allowed}
    if "theme" in values and values["theme"] not in {"laze", "raze"}:
        raise HTTPException(status_code=422, detail="theme 값은 laze 또는 raze여야 합니다.")
    if "fontFamily" in values and (not isinstance(values["fontFamily"], str) or values["fontFamily"] not in {"noto-sans-kr", "pretendard", "barlow"}):
        raise HTTPException(status_code=422, detail="지원하지 않는 fontFamily입니다.")
    if "view" in values and values["view"] not in {"daily", "weekly", "monthly", "health", "components"}:
        raise HTTPException(status_code=422, detail="지원하지 않는 view입니다.")
    if "todoView" in values and values["todoView"] not in {"list", "board"}:
        raise HTTPException(status_code=422, detail="todoView 값은 list 또는 board여야 합니다.")
    if "date" in values:
        require_date(str(values["date"]))
    if "kcalBaseline" in values and (isinstance(values["kcalBaseline"], bool) or not isinstance(values["kcalBaseline"], int) or not 1000 <= values["kcalBaseline"] <= 5000):
        raise HTTPException(status_code=422, detail="kcalBaseline은 1000~5000 정수여야 합니다.")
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
