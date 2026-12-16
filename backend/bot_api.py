from __future__ import annotations

import hashlib
import hmac
import json
import math
import re
import uuid
from dataclasses import dataclass
from datetime import date as Date, time as Time, timedelta
from typing import Any, Callable, Literal

from fastapi import APIRouter, Depends, Header, HTTPException, Query, Request, Response
from pydantic import BaseModel, ConfigDict, Field, StrictInt, field_validator
from sqlalchemy import and_, cast, delete, func, not_, select, String
from sqlalchemy.orm import Session

from backend import database as db
from backend import state_store as store


router = APIRouter(prefix="/api/bot/v1", tags=["bot API"])


def _camel(name: str) -> str:
    head, *tail = name.split("_")
    return head + "".join(part.title() for part in tail)


class StrictModel(BaseModel):
    model_config = ConfigDict(alias_generator=_camel, populate_by_name=True, extra="forbid")


class TodoCreate(StrictModel):
    title: str = Field(min_length=1, max_length=500)
    date: Date | None = None
    start_time: Time | None = None
    duration_min: int | None = Field(default=None, ge=1, le=1440)
    important: bool = False
    memo: str = ""
    done: bool = False
    tag_ids: list[str] = Field(default_factory=list, max_length=5)
    primary_tag_id: str | None = None
    external_id: str | None = Field(default=None, max_length=255)

    @field_validator("title")
    @classmethod
    def clean_title(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("title은 비어 있을 수 없습니다.")
        return value

    @field_validator("start_time")
    @classmethod
    def minute_precision(cls, value: Time | None) -> Time | None:
        if value and (value.second or value.microsecond):
            raise ValueError("startTime은 HH:MM 형식이어야 합니다.")
        return value


class TodoPatch(StrictModel):
    title: str | None = Field(default=None, min_length=1, max_length=500)
    date: Date | None = None
    start_time: Time | None = None
    duration_min: int | None = Field(default=None, ge=1, le=1440)
    important: bool | None = None
    memo: str | None = None
    done: bool | None = None
    tag_ids: list[str] | None = Field(default=None, max_length=5)
    primary_tag_id: str | None = None

    @field_validator("title")
    @classmethod
    def clean_title(cls, value: str | None) -> str | None:
        if value is None:
            return value
        value = value.strip()
        if not value:
            raise ValueError("title은 비어 있을 수 없습니다.")
        return value

    @field_validator("start_time")
    @classmethod
    def minute_precision(cls, value: Time | None) -> Time | None:
        if value and (value.second or value.microsecond):
            raise ValueError("startTime은 HH:MM 형식이어야 합니다.")
        return value


class MealItem(StrictModel):
    id: str | None = None
    name: str | None
    kcal: StrictInt | None = Field(ge=0, le=5000)
    kind: Literal["food", "adjustment"]


class MealCreate(StrictModel):
    date: Date
    time: Time | None = None
    meal_type: Literal["아침", "점심", "저녁", "간식"] = "간식"
    title: str = Field(min_length=1, max_length=500)
    content: str = ""
    comment: str = ""
    kcal: int | None = Field(default=None, ge=0, le=5000)
    items: list[MealItem] | None = Field(default=None, description="Food and adjustment items; kcal is the sum of known item values.")
    external_id: str | None = Field(default=None, max_length=255)

    @field_validator("title")
    @classmethod
    def clean_title(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("title은 비어 있을 수 없습니다.")
        return value

    @field_validator("time")
    @classmethod
    def minute_precision(cls, value: Time | None) -> Time | None:
        if value and (value.second or value.microsecond):
            raise ValueError("time은 HH:MM 형식이어야 합니다.")
        return value


class MealPatch(StrictModel):
    date: Date | None = None
    time: Time | None = None
    meal_type: Literal["아침", "점심", "저녁", "간식"] | None = None
    title: str | None = Field(default=None, min_length=1, max_length=500)
    content: str | None = None
    comment: str | None = None
    kcal: int | None = Field(default=None, ge=0, le=5000)
    items: list[MealItem] | None = Field(default=None, description="Omit to retain items; provide a list to replace them, or [] to clear them.")

    @field_validator("title")
    @classmethod
    def clean_title(cls, value: str | None) -> str | None:
        if value is None:
            return None
        value = value.strip()
        if not value:
            raise ValueError("title은 비어 있을 수 없습니다.")
        return value

    @field_validator("time")
    @classmethod
    def minute_precision(cls, value: Time | None) -> Time | None:
        if value and (value.second or value.microsecond):
            raise ValueError("time은 HH:MM 형식이어야 합니다.")
        return value


class WorkoutCreate(StrictModel):
    date: Date
    time: Time | None = None
    title: str = Field(min_length=1, max_length=500)
    content: str = ""
    comment: str = ""
    status: Literal["예정", "완료", "스킵"] = "예정"
    workout_kind: Literal["와드", "농구", "기타"] = "기타"
    external_id: str | None = Field(default=None, max_length=255)

    @field_validator("title")
    @classmethod
    def clean_title(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("title은 비어 있을 수 없습니다.")
        return value

    @field_validator("time")
    @classmethod
    def minute_precision(cls, value: Time | None) -> Time | None:
        if value and (value.second or value.microsecond):
            raise ValueError("time은 HH:MM 형식이어야 합니다.")
        return value


class WorkoutPatch(StrictModel):
    date: Date | None = None
    time: Time | None = None
    title: str | None = Field(default=None, min_length=1, max_length=500)
    content: str | None = None
    comment: str | None = None
    status: Literal["예정", "완료", "스킵"] | None = None
    workout_kind: Literal["와드", "농구", "기타"] | None = None

    @field_validator("title")
    @classmethod
    def clean_title(cls, value: str | None) -> str | None:
        if value is None:
            return None
        value = value.strip()
        if not value:
            raise ValueError("title은 비어 있을 수 없습니다.")
        return value

    @field_validator("time")
    @classmethod
    def minute_precision(cls, value: Time | None) -> Time | None:
        if value and (value.second or value.microsecond):
            raise ValueError("time은 HH:MM 형식이어야 합니다.")
        return value


class InBodyMetrics(StrictModel):
    weight_kg: float | None = None
    muscle_kg: float | None = None
    fat_pct: float | None = None

    @field_validator("weight_kg", "muscle_kg", "fat_pct", mode="before")
    @classmethod
    def finite_metric(cls, value: Any) -> Any:
        if value is None:
            return value
        if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
            raise ValueError("metrics must be finite numbers")
        return value


class InBodyCreate(StrictModel):
    date: Date
    time: Time | None = None
    title: str = Field(default="인바디", min_length=1, max_length=500)
    content: str = ""
    comment: str = ""
    metrics: InBodyMetrics | None = None
    external_id: str | None = Field(default=None, max_length=255)

    @field_validator("time")
    @classmethod
    def minute_precision(cls, value: Time | None) -> Time | None:
        if value and (value.second or value.microsecond):
            raise ValueError("time must use HH:MM precision")
        return value


class InBodyPatch(StrictModel):
    date: Date | None = None
    time: Time | None = None
    title: str | None = Field(default=None, min_length=1, max_length=500)
    content: str | None = None
    comment: str | None = None
    metrics: InBodyMetrics | None = None

    @field_validator("time")
    @classmethod
    def minute_precision(cls, value: Time | None) -> Time | None:
        if value and (value.second or value.microsecond):
            raise ValueError("time must use HH:MM precision")
        return value


class RoutineLogPut(StrictModel):
    done: bool


class HealthWeekPut(StrictModel):
    summary: str = ""
    comment: str = ""


class WeeklyNotePut(StrictModel):
    content: str


class DiaryPut(StrictModel):
    content: str


class DiaryPatch(StrictModel):
    content: str | None = None


TAG_COLORS = ("rose", "sage", "sky", "amber", "violet", "slate", "coral", "teal")
TAG_COLOR_SET = frozenset(TAG_COLORS)


class TagCreate(StrictModel):
    name: str = Field(min_length=1, max_length=30)
    memo: str = ""
    color: str = "rose"
    external_id: str | None = Field(default=None, max_length=255)

    @field_validator("name")
    @classmethod
    def clean_name(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("name은 비어 있을 수 없습니다.")
        return value

    @field_validator("color")
    @classmethod
    def clean_color(cls, value: str) -> str:
        if value not in TAG_COLOR_SET:
            raise ValueError("지원하지 않는 태그 색입니다.")
        return value


@dataclass(frozen=True)
class BotPrincipal:
    id: str
    name: str
    scopes: frozenset[str]


def _token_hash(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def require_bot(
    token: str | None = Header(default=None, alias="X-Laze-Token"),
) -> BotPrincipal:
    if not token:
        raise HTTPException(status_code=401, detail={"code": "TOKEN_REQUIRED", "message": "X-Laze-Token이 필요합니다."})
    prefix = token[:12]
    with db.SessionLocal() as session:
        candidate = session.scalar(select(db.BotToken).where(db.BotToken.token_prefix == prefix, db.BotToken.revoked_at.is_(None)))
        if candidate is None or not hmac.compare_digest(candidate.token_hash, _token_hash(token)):
            raise HTTPException(status_code=401, detail={"code": "TOKEN_INVALID", "message": "유효하지 않거나 폐기된 토큰입니다."})
        now = db.utc_now_ms()
        if candidate.expires_at is not None and candidate.expires_at <= now:
            raise HTTPException(status_code=401, detail={"code": "TOKEN_EXPIRED", "message": "토큰이 만료되었습니다."})
        principal = BotPrincipal(candidate.id, candidate.name, frozenset(candidate.scopes or []))
        candidate.last_used_at = now
        session.commit()
    return principal


def _scope(principal: BotPrincipal, needed: str) -> None:
    if needed not in principal.scopes:
        raise HTTPException(status_code=403, detail={"code": "SCOPE_REQUIRED", "message": f"필요한 권한: {needed}"})


def _etag(row_id: str, version: int) -> str:
    return f'"{row_id}-v{version}"'


def _api_value(value: Any) -> Any:
    if isinstance(value, Time):
        return value.isoformat(timespec="minutes")
    if isinstance(value, Date):
        return value.isoformat()
    return value


def _require_match(value: str | None, row_id: str, version: int) -> None:
    if value is None:
        raise HTTPException(status_code=428, detail={"code": "IF_MATCH_REQUIRED", "message": "최신 ETag를 If-Match 헤더로 보내세요."})
    if value != _etag(row_id, version):
        raise HTTPException(status_code=412, detail={"code": "VERSION_CONFLICT", "message": "다른 요청이 먼저 변경했습니다. 최신 레코드를 다시 읽으세요."})


def _audit(session: Session, principal: BotPrincipal, request: Request, action: str, kind: str, row_id: str, before: int | None, after: int | None, fields: list[str]) -> None:
    store.add_audit(session, "bot", principal.name, action, kind, row_id, before, after, fields, getattr(request.state, "request_id", None))


def _todo_reaches(day: Date):
    end_date = db.Todo.source_metadata["endDate"].as_string()
    end_time = db.Todo.source_metadata["endTime"].as_string()
    return and_(
        func.coalesce(end_date, cast(db.Todo.date, String)) >= day.isoformat(),
        not_(and_(db.Todo.start_time.is_not(None), db.Todo.date < day, end_date == day.isoformat(), end_time == "00:00")),
    )


def _todo(row: db.Todo) -> dict[str, Any]:
    item = {
        "id": row.id,
        "title": row.title,
        "date": store.from_date(row.date),
        "startTime": store.from_time(row.start_time),
        "durationMin": row.duration_min,
        "endDate": (row.source_metadata or {}).get("endDate"),
        "endTime": (row.source_metadata or {}).get("endTime"),
        "done": row.done,
        "completedAt": store.from_epoch_ms(row.completed_at),
        "important": row.important,
        "memo": row.memo,
        "tagIds": [link.tag_id for link in row.tag_links],
        "primaryTagId": row.primary_tag_id,
        "source": row.source,
        "externalId": row.external_id,
        "createdAt": store.from_epoch_ms(row.created_at),
        "updatedAt": store.from_epoch_ms(row.updated_at),
        "version": row.version,
    }
    if row.deleted_at is not None:
        item["deletedAt"] = store.from_epoch_ms(row.deleted_at)
    return item


def _tag(row: db.Tag) -> dict[str, Any]:
    return {
        "id": row.id,
        "name": row.name,
        "memo": row.memo,
        "color": row.color,
        "archived": row.archived,
        "order": row.order_index,
        "source": row.source,
        "externalId": row.external_id,
        "createdAt": store.from_epoch_ms(row.created_at),
        "updatedAt": store.from_epoch_ms(row.updated_at),
        "version": row.version,
    }


def _resolve_tag_filter(session: Session, tag_id: str | None, tag_name: str | None) -> str | None:
    if tag_id is None and tag_name is None:
        return None
    resolved_id: str | None = None
    if tag_name is not None:
        name = tag_name.strip()
        if not name:
            raise HTTPException(status_code=422, detail={"code": "INVALID_TAG_NAME", "message": "tagName은 비어 있을 수 없습니다."})
        by_name = session.scalar(select(db.Tag).where(db.Tag.name_key == name.casefold(), db.Tag.archived.is_(False)))
        if by_name is None:
            raise HTTPException(status_code=404, detail={"code": "TAG_NOT_FOUND", "message": "태그를 찾을 수 없습니다."})
        resolved_id = by_name.id
    if tag_id is not None:
        by_id = session.get(db.Tag, tag_id)
        if by_id is None or by_id.archived:
            raise HTTPException(status_code=404, detail={"code": "TAG_NOT_FOUND", "message": "태그를 찾을 수 없습니다."})
        if resolved_id is not None and resolved_id != tag_id:
            raise HTTPException(status_code=422, detail={"code": "TAG_FILTER_MISMATCH", "message": "tagId와 tagName이 같은 태그를 가리키지 않습니다."})
        resolved_id = tag_id
    return resolved_id


def _create_tag(session: Session, principal: BotPrincipal, request: Request, values: dict[str, Any]) -> tuple[dict[str, Any], int, str | None]:
    external_id = values.get("externalId")
    duplicate = session.scalar(select(db.Tag).where(db.Tag.source == principal.name, db.Tag.external_id == external_id)) if external_id else None
    if duplicate:
        previous = _tag(duplicate)
        fields = ("name", "memo", "color")
        if any(previous.get(key) != values.get(key) for key in fields) or previous.get("archived"):
            raise HTTPException(status_code=409, detail={"code": "EXTERNAL_ID_CONFLICT", "message": "같은 externalId의 내용이 다릅니다."})
        return previous, 200, _etag(duplicate.id, duplicate.version)
    name = values["name"]
    name_key = name.casefold()
    if session.scalar(select(db.Tag.id).where(db.Tag.name_key == name_key, db.Tag.archived.is_(False))):
        raise HTTPException(status_code=409, detail={"code": "TAG_NAME_CONFLICT", "message": "이미 존재하는 태그 이름입니다."})
    now = db.utc_now_ms()
    last_order = session.scalar(select(func.max(db.Tag.order_index)))
    next_order = 0 if last_order is None else last_order + 1
    row = db.Tag(
        id="tag_" + uuid.uuid4().hex,
        name=name,
        name_key=name_key,
        memo=values["memo"],
        color=values["color"],
        archived=False,
        order_index=next_order,
        source=principal.name,
        external_id=external_id,
        source_metadata={},
        created_at=now,
        updated_at=now,
        version=1,
    )
    session.add(row)
    session.flush()
    _audit(session, principal, request, "create", "tag", row.id, None, 1, list(values))
    return _tag(row), 201, _etag(row.id, row.version)


def _delete_tag(session: Session, tag_id: str, principal: BotPrincipal, request: Request, if_match: str | None) -> tuple[dict[str, Any], int, str | None]:
    row = session.get(db.Tag, tag_id)
    if row is None:
        raise HTTPException(status_code=404, detail={"code": "NOT_FOUND", "message": "태그를 찾을 수 없습니다."})
    _require_match(if_match, row.id, row.version)
    linked_todos = list(session.scalars(select(db.Todo).where(db.Todo.id.in_(select(db.TodoTag.todo_id).where(db.TodoTag.tag_id == tag_id)))))
    now = db.utc_now_ms()
    for todo in linked_todos:
        remaining = [link.tag_id for link in todo.tag_links if link.tag_id != tag_id]
        before = todo.version
        changed = ["tagIds"]
        if todo.primary_tag_id == tag_id:
            todo.primary_tag_id = remaining[0] if remaining else None
            changed.append("primaryTagId")
        todo.updated_at = now
        todo.version += 1
        session.flush()
        _audit(session, principal, request, "update", "todo", todo.id, before, todo.version, changed)
    session.execute(delete(db.TodoTag).where(db.TodoTag.tag_id == tag_id), execution_options={"synchronize_session": False})
    before = row.version
    session.delete(row)
    session.flush()
    _audit(session, principal, request, "delete", "tag", tag_id, before, None, ["deleted"])
    return {"ok": True, "id": tag_id}, 200, None


def _health(row: Any, kind: str) -> dict[str, Any]:
    item = store._health_dict(row, kind)
    item.pop("photos", None)
    if row.deleted_at is not None:
        item["deletedAt"] = store.from_epoch_ms(row.deleted_at)
    return item


def _week_monday(week: str) -> Date:
    if not re.fullmatch(r"\d{4}-W\d{2}", week):
        raise HTTPException(status_code=422, detail={"code": "INVALID_WEEK", "message": "week must use YYYY-Www format"})
    try:
        return Date.fromisocalendar(int(week[:4]), int(week[-2:]), 1)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail={"code": "INVALID_WEEK", "message": "week is not a valid ISO week"}) from exc


def _routine_log_id(routine_id: str, log_date: Date) -> str:
    key = f"{routine_id}:{log_date.isoformat()}"
    return "rlog_" + hashlib.sha256(key.encode("utf-8")).hexdigest()[:32]


def _routine_log_value(routine: db.Routine, log_date: Date, row: db.RoutineLog | None) -> dict[str, Any]:
    version = row.version if row else 0
    item_id = _routine_log_id(routine.id, log_date)
    return {
        "id": item_id,
        "routineId": routine.id,
        "name": routine.name,
        "date": log_date.isoformat(),
        "done": row.done if row else False,
        "version": version,
        "updatedAt": store.from_epoch_ms(row.updated_at) if row else None,
        "etag": _etag(item_id, version),
    }


def _health_week_value(row: db.HealthWeek | None, week: str) -> dict[str, Any]:
    return {
        "id": week,
        "week": week,
        "summary": row.summary if row else "",
        "comment": row.comment if row else "",
        "createdAt": store.from_epoch_ms(row.created_at) if row else None,
        "updatedAt": store.from_epoch_ms(row.updated_at) if row else None,
        "version": row.version if row else 0,
    }


def _weekly_note_value(row: db.WeeklyNote | None, week: str) -> dict[str, Any]:
    return {
        "id": week,
        "week": week,
        "content": row.text if row else "",
        "createdAt": store.from_epoch_ms(row.created_at) if row else None,
        "updatedAt": store.from_epoch_ms(row.updated_at) if row else None,
        "version": row.version if row else 0,
    }


def _diary_id(principal: BotPrincipal, item_date: Date) -> str:
    principal_key = hashlib.sha256(principal.id.encode("utf-8")).hexdigest()[:20]
    return f"botd_{principal_key}_{item_date:%Y%m%d}"


def _diary_value(row: db.Diary) -> dict[str, Any]:
    item = {
        "id": row.id,
        "date": row.date.isoformat(),
        "content": row.text,
        "createdAt": store.from_epoch_ms(row.created_at),
        "updatedAt": store.from_epoch_ms(row.updated_at),
        "version": row.version,
        "etag": _etag(row.id, row.version),
    }
    if row.deleted_at is not None:
        item["deletedAt"] = store.from_epoch_ms(row.deleted_at)
    return item


def _check_date_range(date_from: Date | None, to: Date | None, max_days: int | None = None) -> None:
    if date_from and to and date_from > to:
        raise HTTPException(status_code=422, detail={"code": "INVALID_RANGE", "message": "from must not be after to"})
    if date_from and to and max_days is not None and (to - date_from).days >= max_days:
        raise HTTPException(status_code=422, detail={"code": "RANGE_TOO_LARGE", "message": f"date range may not exceed {max_days} days"})


def _canonical_hash(method: str, path: str, payload: Any) -> str:
    raw = json.dumps([method, path, payload], ensure_ascii=False, sort_keys=True, separators=(",", ":"), default=str)
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def _write(
    request: Request,
    response: Response,
    principal: BotPrincipal,
    payload: Any,
    operation: Callable[[Session], tuple[dict[str, Any], int, str | None]],
    idempotency_key: str | None,
) -> dict[str, Any]:
    if idempotency_key is not None and not re.fullmatch(r"[\x21-\x7e]{1,200}", idempotency_key):
        raise HTTPException(status_code=422, detail={"code": "INVALID_IDEMPOTENCY_KEY", "message": "Idempotency-Key는 인쇄 가능한 ASCII 1~200자여야 합니다."})
    method, path = request.method, request.url.path
    request_hash = _canonical_hash(method, path, payload)
    with db.SessionLocal() as session:
        session.connection().exec_driver_sql("BEGIN IMMEDIATE")
        if idempotency_key:
            saved = session.get(db.IdempotencyKey, (principal.id, idempotency_key))
            if saved:
                if saved.method != method or saved.path != path or saved.request_hash != request_hash:
                    raise HTTPException(status_code=409, detail={"code": "IDEMPOTENCY_KEY_REUSED", "message": "같은 키가 다른 요청에 사용되었습니다."})
                response.status_code = saved.response_status
                if isinstance(saved.response_json, dict) and saved.response_json.get("id") and saved.response_json.get("version"):
                    response.headers["ETag"] = _etag(saved.response_json["id"], saved.response_json["version"])
                response.headers["Idempotent-Replay"] = "true"
                session.commit()
                return saved.response_json
        result, status, etag = operation(session)
        if idempotency_key:
            session.add(db.IdempotencyKey(
                principal_id=principal.id,
                key=idempotency_key,
                method=method,
                path=path,
                request_hash=request_hash,
                response_status=status,
                response_json=result,
                created_at=db.utc_now_ms(),
            ))
        session.commit()
    response.status_code = status
    if etag:
        response.headers["ETag"] = etag
    return result


def _todo_values(model: TodoCreate, principal: BotPrincipal, session: Session) -> dict[str, Any]:
    values = model.model_dump(by_alias=True)
    tag_ids = list(dict.fromkeys(values["tagIds"]))
    existing_tags = set(session.scalars(select(db.Tag.id).where(db.Tag.id.in_(tag_ids), db.Tag.archived.is_(False)))) if tag_ids else set()
    if set(tag_ids) != existing_tags:
        raise HTTPException(status_code=422, detail={"code": "INVALID_TAG", "message": "존재하지 않거나 보관된 태그가 포함되어 있습니다."})
    primary = values["primaryTagId"]
    if primary is not None and primary not in tag_ids:
        raise HTTPException(status_code=422, detail={"code": "INVALID_PRIMARY_TAG", "message": "primaryTagId는 tagIds 안에 있어야 합니다."})
    if primary is None and tag_ids:
        primary = tag_ids[0]
    if values["durationMin"] is not None and values["startTime"] is None:
        raise HTTPException(status_code=422, detail={"code": "DURATION_REQUIRES_TIME", "message": "durationMin을 지정하려면 startTime이 필요합니다."})
    return {
        "title": values["title"], "date": values["date"], "startTime": values["startTime"],
        "durationMin": values["durationMin"], "important": values["important"], "memo": values["memo"],
        "done": values["done"], "tagIds": tag_ids, "primaryTagId": primary, "externalId": values["externalId"],
    }


def _create_todo(session: Session, principal: BotPrincipal, request: Request, values: dict[str, Any]) -> tuple[dict[str, Any], int, str | None]:
    duplicate = session.scalar(select(db.Todo).where(db.Todo.source == principal.name, db.Todo.external_id == values["externalId"])) if values["externalId"] else None
    if duplicate:
        previous = _todo(duplicate)
        fields = ("title", "date", "startTime", "durationMin", "important", "memo", "done", "tagIds", "primaryTagId")
        if any(previous.get(key) != _api_value(values.get(key)) for key in fields):
            raise HTTPException(status_code=409, detail={"code": "EXTERNAL_ID_CONFLICT", "message": "같은 externalId의 내용이 다릅니다. 기존 id로 PATCH하세요."})
        return previous, 200, _etag(duplicate.id, duplicate.version)
    now = db.utc_now_ms()
    row = db.Todo(
        id="todo_" + uuid.uuid4().hex,
        title=values["title"], date=values["date"], start_time=values["startTime"], duration_min=values["durationMin"],
        done=values["done"], completed_at=now if values["done"] else None, important=values["important"], memo=values["memo"],
        primary_tag_id=values["primaryTagId"], source=principal.name, external_id=values["externalId"], source_metadata={},
        position=int(session.scalar(select(db.Todo.position).order_by(db.Todo.position.desc()).limit(1)) or -1) + 1,
        created_at=now, updated_at=now, version=1,
    )
    session.add(row)
    session.flush()
    for position, tag_id in enumerate(values["tagIds"]):
        session.add(db.TodoTag(todo_id=row.id, tag_id=tag_id, position=position))
    session.flush()
    _audit(session, principal, request, "create", "todo", row.id, None, 1, list(values))
    return _todo(row), 201, _etag(row.id, row.version)


def _apply_todo_patch(session: Session, row: db.Todo, payload: TodoPatch, principal: BotPrincipal, request: Request) -> dict[str, Any]:
    values = payload.model_dump(by_alias=True, exclude_unset=True)
    invalid_nulls = {"title", "important", "done", "memo", "tagIds"}
    if any(key in values and values[key] is None for key in invalid_nulls):
        raise HTTPException(status_code=422, detail={"code": "NULL_NOT_ALLOWED", "message": "이 필드는 null이 될 수 없습니다."})
    before = _todo(row)
    tag_ids = values.get("tagIds", before["tagIds"])
    if "tagIds" in values or "primaryTagId" in values:
        tag_ids = list(dict.fromkeys(tag_ids or []))
        valid_tags = set(session.scalars(select(db.Tag.id).where(db.Tag.id.in_(tag_ids), db.Tag.archived.is_(False)))) if tag_ids else set()
        if set(tag_ids) != valid_tags:
            raise HTTPException(status_code=422, detail={"code": "INVALID_TAG", "message": "존재하지 않거나 보관된 태그가 포함되어 있습니다."})
        primary = values.get("primaryTagId", row.primary_tag_id)
        if primary is not None and primary not in tag_ids:
            if "primaryTagId" in values:
                raise HTTPException(status_code=422, detail={"code": "INVALID_PRIMARY_TAG", "message": "primaryTagId는 tagIds 안에 있어야 합니다."})
            primary = tag_ids[0] if tag_ids else None
        values["tagIds"] = tag_ids
        values["primaryTagId"] = primary
    if values.get("startTime", object()) is None:
        values["durationMin"] = None
    if values.get("durationMin", row.duration_min) is not None and values.get("startTime", row.start_time) is None:
        raise HTTPException(status_code=422, detail={"code": "DURATION_REQUIRES_TIME", "message": "durationMin을 지정하려면 startTime이 필요합니다."})
    changed = [
        key for key, value in values.items()
        if before.get(key) != (value.isoformat(timespec="minutes") if isinstance(value, Time) else value.isoformat() if isinstance(value, Date) else value)
    ]
    if not changed:
        return before
    if any(key in changed for key in ("date", "startTime", "durationMin")):
        row.source_metadata = {key: value for key, value in (row.source_metadata or {}).items() if key not in {"endDate", "endTime"}}
    if "title" in values:
        row.title = values["title"]
    if "date" in values:
        row.date = values["date"]
    if "startTime" in values:
        row.start_time = values["startTime"]
    if "durationMin" in values:
        row.duration_min = values["durationMin"]
    if "important" in values:
        row.important = values["important"]
    if "memo" in values:
        row.memo = values["memo"]
    if "primaryTagId" in values:
        row.primary_tag_id = values["primaryTagId"]
    if "tagIds" in values:
        session.execute(delete(db.TodoTag).where(db.TodoTag.todo_id == row.id), execution_options={"synchronize_session": False})
        for position, tag_id in enumerate(values["tagIds"]):
            session.add(db.TodoTag(todo_id=row.id, tag_id=tag_id, position=position))
    if "done" in values:
        row.done = values["done"]
        row.completed_at = db.utc_now_ms() if row.done else None
    row.version += 1
    row.updated_at = db.utc_now_ms()
    session.flush()
    _audit(session, principal, request, "update", "todo", row.id, before["version"], row.version, changed)
    return _todo(row)


def _health_model(kind: str) -> tuple[Any, str]:
    if kind == "meals":
        return db.Meal, "meal"
    if kind == "workouts":
        return db.Workout, "workout"
    return db.InBody, "inbody"


def _create_health_values(kind: str, model: BaseModel, principal: BotPrincipal) -> dict[str, Any]:
    values = model.model_dump(by_alias=True)
    if kind == "meals" and "items" not in model.model_fields_set:
        values.pop("items")
    return values | {"source": principal.name}


def _health_create(session: Session, kind: str, values: dict[str, Any], principal: BotPrincipal, request: Request) -> tuple[dict[str, Any], int, str | None]:
    model, serializer_kind = _health_model(kind)
    incoming_items = values.get("items")
    if kind == "meals" and "items" in values:
        if incoming_items is None:
            raise HTTPException(status_code=422, detail="items must be a list")
        normalized = _normalize_bot_meal_items(values)
        values = values | {key: normalized[key] for key in ("items", "title", "kcal")}
    external_id = values.get("externalId")
    duplicate = session.scalar(select(model).where(model.source == principal.name, model.external_id == external_id)) if external_id else None
    if duplicate:
        previous = _health(duplicate, serializer_kind)
        if kind == "meals":
            compare = ("date", "time", "title", "content", "comment", "mealType", "kcal")
        elif kind == "workouts":
            compare = ("date", "time", "title", "content", "comment", "status", "workoutKind")
        else:
            compare = ("date", "time", "title", "content", "comment", "metrics")
        metrics = values.get("metrics")
        if isinstance(metrics, dict):
            metrics = {key: value for key, value in metrics.items() if value is not None} or None
        if any(previous.get(key) != _api_value(metrics if kind == "inbody" and key == "metrics" else values.get(key)) for key in compare):
            raise HTTPException(status_code=409, detail={"code": "EXTERNAL_ID_CONFLICT", "message": "같은 externalId의 내용이 다릅니다. 기존 id로 PATCH하세요."})
        if kind == "meals" and "items" in values:
            incoming = incoming_items
            existing = previous["items"]
            if len(incoming) != len(existing) or any(
                any(item.get(key) != saved.get(key) for key in ("name", "kcal", "kind"))
                or (original.get("id") is not None and original["id"] != saved["id"])
                for original, item, saved in zip(incoming, values["items"], existing)
            ):
                raise HTTPException(status_code=409, detail={"code": "EXTERNAL_ID_CONFLICT", "message": "같은 externalId의 내용이 다릅니다. 기존 id로 PATCH하세요."})
        return previous, 200, _etag(duplicate.id, duplicate.version)
    now = db.utc_now_ms()
    id_prefix = {"meals": "meal_", "workouts": "workout_", "inbody": "ib_"}[kind]
    common = {
        "id": id_prefix + uuid.uuid4().hex,
        "date": values["date"], "time": values.get("time"), "title": values["title"],
        "content": values.get("content", ""), "comment": values.get("comment", ""), "photos": [],
        "external_id": external_id, "source": principal.name, "source_metadata": {}, "position": 0,
        "created_at": now, "updated_at": now, "version": 1,
    }
    if kind == "meals":
        common.update({"meal_type": values.get("mealType", "간식"), "kcal": values.get("kcal")})
    elif kind == "workouts":
        common.update({"status": values.get("status", "예정"), "workout_kind": values.get("workoutKind", "기타")})
    else:
        metrics = values.get("metrics") or {}
        common.update({"weight_kg": metrics.get("weightKg"), "muscle_kg": metrics.get("muscleKg"), "fat_pct": metrics.get("fatPct")})
    row = model(**common)
    session.add(row)
    session.flush()
    if kind == "meals" and "items" in values:
        store._replace_meal_items(session, row, {"id": row.id, "items": values["items"]})
        session.flush()
        session.expire(row, ["items"])
    _audit(session, principal, request, "create", kind.rstrip("s"), row.id, None, 1, list(values))
    value = _health(row, serializer_kind)
    return value, 201, _etag(row.id, row.version)


def _normalize_bot_meal_items(values: dict[str, Any]) -> dict[str, Any]:
    from backend.main import normalize_health_record

    return normalize_health_record("meals", {key: _api_value(value) for key, value in values.items()})


def _health_patch(session: Session, kind: str, item_id: str, payload: BaseModel, principal: BotPrincipal, request: Request, if_match: str | None) -> tuple[dict[str, Any], str]:
    model, serializer_kind = _health_model(kind)
    row = session.get(model, item_id)
    if row is None or row.deleted_at is not None:
        raise HTTPException(status_code=404, detail={"code": "NOT_FOUND", "message": "기록을 찾을 수 없습니다."})
    _require_match(if_match, row.id, row.version)
    before = _health(row, serializer_kind)
    values = payload.model_dump(by_alias=True, exclude_unset=True)
    if kind == "inbody" and "metrics" in values:
        metrics = values.pop("metrics")
        if metrics is None:
            values.update({"weightKg": None, "muscleKg": None, "fatPct": None})
        else:
            values.update(metrics)
    nullable = {"time", "kcal"} if kind == "meals" else {"time", "weightKg", "muscleKg", "fatPct"} if kind == "inbody" else {"time"}
    if any(key not in nullable and value is None for key, value in values.items()):
        raise HTTPException(status_code=422, detail={"code": "NULL_NOT_ALLOWED", "message": "이 필드는 null이 될 수 없습니다."})
    if kind == "meals" and values.get("items"):
        normalized = _normalize_bot_meal_items(before | values)
        values.update({key: normalized[key] for key in ("items", "title", "kcal")})
    names = {"date": "date", "time": "time", "title": "title", "content": "content", "comment": "comment", "mealType": "meal_type", "kcal": "kcal", "status": "status", "workoutKind": "workout_kind", "weightKg": "weight_kg", "muscleKg": "muscle_kg", "fatPct": "fat_pct"}
    previous_metrics = before.get("metrics") or {}
    changed = [
        key for key, value in values.items()
        if (previous_metrics.get(key) if kind == "inbody" and key in {"weightKg", "muscleKg", "fatPct"} else before.get(key)) != (value.isoformat(timespec="minutes") if isinstance(value, Time) else value.isoformat() if isinstance(value, Date) else value)
    ]
    if kind == "inbody" and any(key in changed for key in {"weightKg", "muscleKg", "fatPct"}):
        changed = [key for key in changed if key not in {"weightKg", "muscleKg", "fatPct"}] + ["metrics"]
    if not changed:
        return before, _etag(row.id, row.version)
    version_before = row.version
    for key, value in values.items():
        if key == "items":
            store._replace_meal_items(session, row, {"id": row.id, "items": value})
        else:
            setattr(row, names[key], value)
    row.version += 1
    row.updated_at = db.utc_now_ms()
    session.flush()
    if "items" in values:
        session.expire(row, ["items"])
    _audit(session, principal, request, "update", kind.rstrip("s"), row.id, version_before, row.version, changed)
    return _health(row, serializer_kind), _etag(row.id, row.version)


def _change_trash(
    session: Session,
    model: Any,
    item_id: str,
    entity_type: str,
    restore: bool,
    serialize: Callable[[Any], dict[str, Any]],
    principal: BotPrincipal,
    request: Request,
    if_match: str | None,
) -> tuple[dict[str, Any], int, str | None]:
    row = session.get(model, item_id)
    if row is None:
        raise HTTPException(status_code=404, detail={"code": "NOT_FOUND", "message": "기록을 찾을 수 없습니다."})
    _require_match(if_match, row.id, row.version)
    if restore and row.deleted_at is not None:
        row.deleted_at = None
    elif not restore and row.deleted_at is None:
        row.deleted_at = db.utc_now_ms()
    else:
        return serialize(row), 200, _etag(row.id, row.version)
    before = row.version
    row.version += 1
    row.updated_at = max(db.utc_now_ms(), row.updated_at + 1)
    session.flush()
    _audit(session, principal, request, "restore" if restore else "delete", entity_type, row.id, before, row.version, ["deletedAt"])
    return serialize(row), 200, _etag(row.id, row.version)


@router.get("/todos", summary="기간별 할 일 조회")
def list_todos(
    principal: BotPrincipal = Depends(require_bot),
    date_from: Date | None = Query(default=None, alias="from"),
    to: Date | None = None,
    done: bool | None = None,
    tag_id: str | None = Query(default=None, alias="tagId"),
    tag_name: str | None = Query(default=None, alias="tagName"),
    include_deleted: bool = Query(default=False, alias="includeDeleted"),
) -> list[dict[str, Any]]:
    _scope(principal, "read:todos")
    if date_from and to and date_from > to:
        raise HTTPException(status_code=422, detail={"code": "INVALID_RANGE", "message": "from은 to보다 늦을 수 없습니다."})
    with db.SessionLocal() as session:
        resolved_tag = _resolve_tag_filter(session, tag_id, tag_name)
        stmt = select(db.Todo)
        if not include_deleted:
            stmt = stmt.where(db.Todo.deleted_at.is_(None))
        if date_from:
            stmt = stmt.where(_todo_reaches(date_from))
        if to:
            stmt = stmt.where(db.Todo.date <= to)
        if done is not None:
            stmt = stmt.where(db.Todo.done.is_(done))
        if resolved_tag is not None:
            stmt = stmt.where(db.Todo.id.in_(select(db.TodoTag.todo_id).where(db.TodoTag.tag_id == resolved_tag)))
        rows = session.scalars(stmt.order_by(db.Todo.date, db.Todo.position, db.Todo.id)).all()
        return [_todo(row) for row in rows]


@router.get("/todos/{item_id}", summary="할 일 한 건 조회")
def get_todo(item_id: str, response: Response, principal: BotPrincipal = Depends(require_bot), include_deleted: bool = Query(default=False, alias="includeDeleted")) -> dict[str, Any]:
    _scope(principal, "read:todos")
    with db.SessionLocal() as session:
        row = session.get(db.Todo, item_id)
        if row is None or (row.deleted_at is not None and not include_deleted):
            raise HTTPException(status_code=404, detail={"code": "NOT_FOUND", "message": "할 일을 찾을 수 없습니다."})
        response.headers["ETag"] = _etag(row.id, row.version)
        return _todo(row)


@router.get("/tags", summary="사용 가능한 태그 조회")
def list_tags(principal: BotPrincipal = Depends(require_bot)) -> list[dict[str, Any]]:
    _scope(principal, "read:todos")
    with db.SessionLocal() as session:
        return [_tag(tag) for tag in session.scalars(select(db.Tag).where(db.Tag.archived.is_(False)).order_by(db.Tag.order_index, db.Tag.id))]


@router.get("/tags/{tag_id}", summary="태그 한 건 조회")
def get_tag(tag_id: str, response: Response, principal: BotPrincipal = Depends(require_bot)) -> dict[str, Any]:
    _scope(principal, "read:todos")
    with db.SessionLocal() as session:
        row = session.get(db.Tag, tag_id)
        if row is None or row.archived:
            raise HTTPException(status_code=404, detail={"code": "NOT_FOUND", "message": "태그를 찾을 수 없습니다."})
        response.headers["ETag"] = _etag(row.id, row.version)
        return _tag(row)


@router.post("/tags", status_code=201, responses={200: {"description": "같은 externalId의 기존 태그"}}, summary="태그 생성")
def create_tag(
    payload: TagCreate,
    request: Request,
    response: Response,
    principal: BotPrincipal = Depends(require_bot),
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
) -> dict[str, Any]:
    _scope(principal, "write:todos")
    values = payload.model_dump(by_alias=True)
    return _write(request, response, principal, values, lambda session: _create_tag(session, principal, request, values), idempotency_key)


@router.delete("/tags/{tag_id}", summary="태그 삭제 (할일 연결만 해제, 할일은 유지)")
def delete_tag(
    tag_id: str,
    request: Request,
    response: Response,
    principal: BotPrincipal = Depends(require_bot),
    if_match: str | None = Header(default=None, alias="If-Match"),
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
) -> dict[str, Any]:
    _scope(principal, "write:todos")
    return _write(request, response, principal, {}, lambda session: _delete_tag(session, tag_id, principal, request, if_match), idempotency_key)


@router.post("/todos", summary="할 일 생성")
def create_todo(
    payload: TodoCreate,
    request: Request,
    response: Response,
    principal: BotPrincipal = Depends(require_bot),
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
) -> dict[str, Any]:
    _scope(principal, "write:todos")
    def operation(session: Session):
        values = _todo_values(payload, principal, session)
        return _create_todo(session, principal, request, values)
    return _write(request, response, principal, payload.model_dump(by_alias=True), operation, idempotency_key)


@router.patch("/todos/{item_id}", summary="할 일 일부 변경")
def patch_todo(
    item_id: str,
    payload: TodoPatch,
    request: Request,
    response: Response,
    principal: BotPrincipal = Depends(require_bot),
    if_match: str | None = Header(default=None, alias="If-Match"),
) -> dict[str, Any]:
    _scope(principal, "write:todos")
    with db.SessionLocal() as session:
        session.connection().exec_driver_sql("BEGIN IMMEDIATE")
        row = session.get(db.Todo, item_id)
        if row is None or row.deleted_at is not None:
            raise HTTPException(status_code=404, detail={"code": "NOT_FOUND", "message": "할 일을 찾을 수 없습니다."})
        _require_match(if_match, row.id, row.version)
        result = _apply_todo_patch(session, row, payload, principal, request)
        session.commit()
    response.headers["ETag"] = _etag(result["id"], result["version"])
    return result


@router.delete("/todos/{item_id}", summary="할 일을 휴지통으로 이동")
def delete_todo(item_id: str, request: Request, response: Response, principal: BotPrincipal = Depends(require_bot), if_match: str | None = Header(default=None, alias="If-Match"), idempotency_key: str | None = Header(default=None, alias="Idempotency-Key")) -> dict[str, Any]:
    _scope(principal, "write:todos")
    return _write(request, response, principal, {}, lambda session: _change_trash(session, db.Todo, item_id, "todo", False, _todo, principal, request, if_match), idempotency_key)


@router.post("/todos/{item_id}/restore", summary="휴지통의 할 일 복원")
def restore_todo(item_id: str, request: Request, response: Response, principal: BotPrincipal = Depends(require_bot), if_match: str | None = Header(default=None, alias="If-Match"), idempotency_key: str | None = Header(default=None, alias="Idempotency-Key")) -> dict[str, Any]:
    _scope(principal, "write:todos")
    return _write(request, response, principal, {}, lambda session: _change_trash(session, db.Todo, item_id, "todo", True, _todo, principal, request, if_match), idempotency_key)


@router.post("/todos/{item_id}/complete", summary="할 일 완료 처리")
def complete_todo(
    item_id: str,
    request: Request,
    response: Response,
    principal: BotPrincipal = Depends(require_bot),
    if_match: str | None = Header(default=None, alias="If-Match"),
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
) -> dict[str, Any]:
    _scope(principal, "write:todos")
    def operation(session: Session):
        row = session.get(db.Todo, item_id)
        if row is None or row.deleted_at is not None:
            raise HTTPException(status_code=404, detail={"code": "NOT_FOUND", "message": "할 일을 찾을 수 없습니다."})
        _require_match(if_match, row.id, row.version)
        if not row.done:
            before = row.version
            row.done = True
            row.completed_at = db.utc_now_ms()
            row.updated_at = db.utc_now_ms()
            row.version += 1
            session.flush()
            _audit(session, principal, request, "complete", "todo", row.id, before, row.version, ["done", "completedAt"])
        result = _todo(row)
        return result, 200, _etag(row.id, row.version)
    return _write(request, response, principal, {}, operation, idempotency_key)


@router.get("/meals", summary="식사 기록 조회")
def list_meals(
    principal: BotPrincipal = Depends(require_bot),
    item_date: Date | None = Query(default=None, alias="date"),
    date_from: Date | None = Query(default=None, alias="from"),
    to: Date | None = None,
    include_deleted: bool = Query(default=False, alias="includeDeleted"),
) -> list[dict[str, Any]]:
    _scope(principal, "read:health")
    model = db.Meal
    stmt = select(model)
    if not include_deleted:
        stmt = stmt.where(model.deleted_at.is_(None))
    if item_date:
        stmt = stmt.where(model.date == item_date)
    if date_from:
        stmt = stmt.where(model.date >= date_from)
    if to:
        stmt = stmt.where(model.date <= to)
    with db.SessionLocal() as session:
        return [_health(row, "meal") for row in session.scalars(stmt.order_by(model.date, model.time, model.position, model.id))]


@router.get("/meals/{item_id}", summary="식사 기록 한 건 조회")
def get_meal(item_id: str, response: Response, principal: BotPrincipal = Depends(require_bot), include_deleted: bool = Query(default=False, alias="includeDeleted")) -> dict[str, Any]:
    _scope(principal, "read:health")
    with db.SessionLocal() as session:
        row = session.get(db.Meal, item_id)
        if row is None or (row.deleted_at is not None and not include_deleted):
            raise HTTPException(status_code=404, detail={"code": "NOT_FOUND", "message": "식사 기록을 찾을 수 없습니다."})
        response.headers["ETag"] = _etag(row.id, row.version)
        return _health(row, "meal")


@router.post("/meals", summary="식사 기록 추가")
def create_meal(
    payload: MealCreate,
    request: Request,
    response: Response,
    principal: BotPrincipal = Depends(require_bot),
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
) -> dict[str, Any]:
    _scope(principal, "write:meals")
    values = _create_health_values("meals", payload, principal)
    request_values = payload.model_dump(by_alias=True)
    if "items" not in payload.model_fields_set:
        request_values.pop("items")
    return _write(request, response, principal, request_values, lambda session: _health_create(session, "meals", values, principal, request), idempotency_key)


@router.patch("/meals/{item_id}", summary="식사 기록 일부 수정")
def patch_meal(
    item_id: str,
    payload: MealPatch,
    request: Request,
    response: Response,
    principal: BotPrincipal = Depends(require_bot),
    if_match: str | None = Header(default=None, alias="If-Match"),
) -> dict[str, Any]:
    _scope(principal, "write:meals")
    with db.SessionLocal() as session:
        session.connection().exec_driver_sql("BEGIN IMMEDIATE")
        result, etag = _health_patch(session, "meals", item_id, payload, principal, request, if_match)
        session.commit()
    response.headers["ETag"] = etag
    return result


@router.delete("/meals/{item_id}", summary="식사 기록을 휴지통으로 이동")
def delete_meal(item_id: str, request: Request, response: Response, principal: BotPrincipal = Depends(require_bot), if_match: str | None = Header(default=None, alias="If-Match"), idempotency_key: str | None = Header(default=None, alias="Idempotency-Key")) -> dict[str, Any]:
    _scope(principal, "write:meals")
    return _write(request, response, principal, {}, lambda session: _change_trash(session, db.Meal, item_id, "meal", False, lambda row: _health(row, "meal"), principal, request, if_match), idempotency_key)


@router.post("/meals/{item_id}/restore", summary="휴지통의 식사 기록 복원")
def restore_meal(item_id: str, request: Request, response: Response, principal: BotPrincipal = Depends(require_bot), if_match: str | None = Header(default=None, alias="If-Match"), idempotency_key: str | None = Header(default=None, alias="Idempotency-Key")) -> dict[str, Any]:
    _scope(principal, "write:meals")
    return _write(request, response, principal, {}, lambda session: _change_trash(session, db.Meal, item_id, "meal", True, lambda row: _health(row, "meal"), principal, request, if_match), idempotency_key)


@router.get("/workouts", summary="운동 기록 조회")
def list_workouts(
    principal: BotPrincipal = Depends(require_bot),
    item_date: Date | None = Query(default=None, alias="date"),
    date_from: Date | None = Query(default=None, alias="from"),
    to: Date | None = None,
    include_deleted: bool = Query(default=False, alias="includeDeleted"),
) -> list[dict[str, Any]]:
    _scope(principal, "read:health")
    model = db.Workout
    stmt = select(model)
    if not include_deleted:
        stmt = stmt.where(model.deleted_at.is_(None))
    if item_date:
        stmt = stmt.where(model.date == item_date)
    if date_from:
        stmt = stmt.where(model.date >= date_from)
    if to:
        stmt = stmt.where(model.date <= to)
    with db.SessionLocal() as session:
        return [_health(row, "workout") for row in session.scalars(stmt.order_by(model.date, model.time, model.position, model.id))]


@router.get("/workouts/{item_id}", summary="운동 기록 한 건 조회")
def get_workout(item_id: str, response: Response, principal: BotPrincipal = Depends(require_bot), include_deleted: bool = Query(default=False, alias="includeDeleted")) -> dict[str, Any]:
    _scope(principal, "read:health")
    with db.SessionLocal() as session:
        row = session.get(db.Workout, item_id)
        if row is None or (row.deleted_at is not None and not include_deleted):
            raise HTTPException(status_code=404, detail={"code": "NOT_FOUND", "message": "운동 기록을 찾을 수 없습니다."})
        response.headers["ETag"] = _etag(row.id, row.version)
        return _health(row, "workout")


@router.post("/workouts", summary="운동 기록 추가")
def create_workout(
    payload: WorkoutCreate,
    request: Request,
    response: Response,
    principal: BotPrincipal = Depends(require_bot),
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
) -> dict[str, Any]:
    _scope(principal, "write:workouts")
    values = _create_health_values("workouts", payload, principal)
    return _write(request, response, principal, payload.model_dump(by_alias=True), lambda session: _health_create(session, "workouts", values, principal, request), idempotency_key)


@router.patch("/workouts/{item_id}", summary="운동 기록 일부 수정")
def patch_workout(
    item_id: str,
    payload: WorkoutPatch,
    request: Request,
    response: Response,
    principal: BotPrincipal = Depends(require_bot),
    if_match: str | None = Header(default=None, alias="If-Match"),
) -> dict[str, Any]:
    _scope(principal, "write:workouts")
    with db.SessionLocal() as session:
        session.connection().exec_driver_sql("BEGIN IMMEDIATE")
        result, etag = _health_patch(session, "workouts", item_id, payload, principal, request, if_match)
        session.commit()
    response.headers["ETag"] = etag
    return result


@router.delete("/workouts/{item_id}", summary="운동 기록을 휴지통으로 이동")
def delete_workout(item_id: str, request: Request, response: Response, principal: BotPrincipal = Depends(require_bot), if_match: str | None = Header(default=None, alias="If-Match"), idempotency_key: str | None = Header(default=None, alias="Idempotency-Key")) -> dict[str, Any]:
    _scope(principal, "write:workouts")
    return _write(request, response, principal, {}, lambda session: _change_trash(session, db.Workout, item_id, "workout", False, lambda row: _health(row, "workout"), principal, request, if_match), idempotency_key)


@router.post("/workouts/{item_id}/restore", summary="휴지통의 운동 기록 복원")
def restore_workout(item_id: str, request: Request, response: Response, principal: BotPrincipal = Depends(require_bot), if_match: str | None = Header(default=None, alias="If-Match"), idempotency_key: str | None = Header(default=None, alias="Idempotency-Key")) -> dict[str, Any]:
    _scope(principal, "write:workouts")
    return _write(request, response, principal, {}, lambda session: _change_trash(session, db.Workout, item_id, "workout", True, lambda row: _health(row, "workout"), principal, request, if_match), idempotency_key)


@router.get("/routines", summary="활성 루틴 조회")
def list_routines(principal: BotPrincipal = Depends(require_bot)) -> list[dict[str, Any]]:
    _scope(principal, "read:routines")
    with db.SessionLocal() as session:
        rows = session.scalars(select(db.Routine).where(db.Routine.archived.is_(False)).order_by(db.Routine.created_at, db.Routine.id))
        return [
            {
                "id": row.id,
                "name": row.name,
                "order": order,
                "archived": row.archived,
                "createdAt": store.from_epoch_ms(row.created_at),
                "updatedAt": store.from_epoch_ms(row.updated_at),
                "version": row.version,
                "source": row.source,
            }
            for order, row in enumerate(rows)
        ]


@router.get("/routine-logs", summary="기간별 루틴 완료 상태 조회")
def list_routine_logs(
    date_from: Date = Query(..., alias="from"),
    to: Date = Query(...),
    principal: BotPrincipal = Depends(require_bot),
) -> list[dict[str, Any]]:
    _scope(principal, "read:routines")
    _check_date_range(date_from, to, max_days=93)
    with db.SessionLocal() as session:
        routines = list(session.scalars(select(db.Routine).where(db.Routine.archived.is_(False)).order_by(db.Routine.created_at, db.Routine.id)))
        routine_ids = [row.id for row in routines]
        logs = session.scalars(select(db.RoutineLog).where(
            db.RoutineLog.date >= date_from,
            db.RoutineLog.date <= to,
            db.RoutineLog.routine_id.in_(routine_ids),
        )) if routine_ids else []
        by_key = {(row.routine_id, row.date): row for row in logs}
        result = []
        for offset in range((to - date_from).days + 1):
            log_date = date_from + timedelta(days=offset)
            result.extend(_routine_log_value(routine, log_date, by_key.get((routine.id, log_date))) for routine in routines)
        return result


@router.put("/routines/{routine_id}/logs/{item_date}", summary="루틴 완료 상태 설정")
def put_routine_log(
    routine_id: str,
    item_date: Date,
    payload: RoutineLogPut,
    request: Request,
    response: Response,
    principal: BotPrincipal = Depends(require_bot),
    if_match: str | None = Header(default=None, alias="If-Match"),
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
) -> dict[str, Any]:
    _scope(principal, "write:routines")
    item_id = _routine_log_id(routine_id, item_date)
    def operation(session: Session) -> tuple[dict[str, Any], int, str | None]:
        routine = session.get(db.Routine, routine_id)
        if routine is None or routine.archived:
            raise HTTPException(status_code=404, detail={"code": "NOT_FOUND", "message": "routine not found"})
        row = session.get(db.RoutineLog, (routine_id, item_date))
        version = row.version if row else 0
        if row is not None:
            _require_match(if_match, item_id, version)
        elif if_match is not None:
            _require_match(if_match, item_id, version)
        if row is None and payload.done:
            now = db.utc_now_ms()
            row = db.RoutineLog(
                routine_id=routine_id,
                date=item_date,
                done=True,
                source=principal.name,
                created_at=now,
                updated_at=now,
                version=1,
            )
            session.add(row)
            session.flush()
            _audit(session, principal, request, "create", "routine_log", item_id, None, row.version, ["done"])
            return _routine_log_value(routine, item_date, row), 201, _etag(item_id, row.version)
        if row is None:
            return _routine_log_value(routine, item_date, None), 200, _etag(item_id, 0)
        if row.done != payload.done:
            before = row.version
            row.done = payload.done
            row.updated_at = db.utc_now_ms()
            row.version += 1
            session.flush()
            _audit(session, principal, request, "update", "routine_log", item_id, before, row.version, ["done"])
        return _routine_log_value(routine, item_date, row), 200, _etag(item_id, row.version)
    return _write(request, response, principal, payload.model_dump(by_alias=True), operation, idempotency_key)


@router.get("/inbody", summary="인바디 기록 조회")
def list_inbody(
    principal: BotPrincipal = Depends(require_bot),
    date_from: Date | None = Query(default=None, alias="from"),
    to: Date | None = None,
    include_deleted: bool = Query(default=False, alias="includeDeleted"),
) -> list[dict[str, Any]]:
    _scope(principal, "read:inbody")
    _check_date_range(date_from, to)
    stmt = select(db.InBody)
    if not include_deleted:
        stmt = stmt.where(db.InBody.deleted_at.is_(None))
    if date_from:
        stmt = stmt.where(db.InBody.date >= date_from)
    if to:
        stmt = stmt.where(db.InBody.date <= to)
    with db.SessionLocal() as session:
        return [_health(row, "inbody") for row in session.scalars(stmt.order_by(db.InBody.date, db.InBody.time, db.InBody.position, db.InBody.id))]


@router.get("/inbody/{item_id}", summary="인바디 기록 한 건 조회")
def get_inbody(item_id: str, response: Response, principal: BotPrincipal = Depends(require_bot), include_deleted: bool = Query(default=False, alias="includeDeleted")) -> dict[str, Any]:
    _scope(principal, "read:inbody")
    with db.SessionLocal() as session:
        row = session.get(db.InBody, item_id)
        if row is None or (row.deleted_at is not None and not include_deleted):
            raise HTTPException(status_code=404, detail={"code": "NOT_FOUND", "message": "InBody record not found"})
        response.headers["ETag"] = _etag(row.id, row.version)
        return _health(row, "inbody")


@router.post("/inbody", summary="인바디 기록 추가")
def create_inbody(
    payload: InBodyCreate,
    request: Request,
    response: Response,
    principal: BotPrincipal = Depends(require_bot),
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
) -> dict[str, Any]:
    _scope(principal, "write:inbody")
    values = _create_health_values("inbody", payload, principal)
    return _write(request, response, principal, payload.model_dump(by_alias=True), lambda session: _health_create(session, "inbody", values, principal, request), idempotency_key)


@router.patch("/inbody/{item_id}", summary="인바디 기록 일부 수정")
def patch_inbody(
    item_id: str,
    payload: InBodyPatch,
    request: Request,
    response: Response,
    principal: BotPrincipal = Depends(require_bot),
    if_match: str | None = Header(default=None, alias="If-Match"),
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
) -> dict[str, Any]:
    _scope(principal, "write:inbody")
    def operation(session: Session) -> tuple[dict[str, Any], int, str | None]:
        result, etag = _health_patch(session, "inbody", item_id, payload, principal, request, if_match)
        return result, 200, etag
    return _write(request, response, principal, payload.model_dump(by_alias=True, exclude_unset=True), operation, idempotency_key)


@router.delete("/inbody/{item_id}", summary="인바디 기록을 휴지통으로 이동")
def delete_inbody(item_id: str, request: Request, response: Response, principal: BotPrincipal = Depends(require_bot), if_match: str | None = Header(default=None, alias="If-Match"), idempotency_key: str | None = Header(default=None, alias="Idempotency-Key")) -> dict[str, Any]:
    _scope(principal, "write:inbody")
    return _write(request, response, principal, {}, lambda session: _change_trash(session, db.InBody, item_id, "inbody", False, lambda row: _health(row, "inbody"), principal, request, if_match), idempotency_key)


@router.post("/inbody/{item_id}/restore", summary="휴지통의 인바디 기록 복원")
def restore_inbody(item_id: str, request: Request, response: Response, principal: BotPrincipal = Depends(require_bot), if_match: str | None = Header(default=None, alias="If-Match"), idempotency_key: str | None = Header(default=None, alias="Idempotency-Key")) -> dict[str, Any]:
    _scope(principal, "write:inbody")
    return _write(request, response, principal, {}, lambda session: _change_trash(session, db.InBody, item_id, "inbody", True, lambda row: _health(row, "inbody"), principal, request, if_match), idempotency_key)


@router.get("/health-weeks", summary="주간 건강 요약 조회")
def list_health_weeks(
    principal: BotPrincipal = Depends(require_bot),
    week_from: str | None = Query(default=None, alias="from"),
    to: str | None = None,
) -> list[dict[str, Any]]:
    _scope(principal, "read:health")
    start = _week_monday(week_from) if week_from else None
    end = _week_monday(to) if to else None
    if start and end and start > end:
        raise HTTPException(status_code=422, detail={"code": "INVALID_RANGE", "message": "from must not be after to"})
    stmt = select(db.HealthWeek)
    if week_from:
        stmt = stmt.where(db.HealthWeek.iso_week >= week_from)
    if to:
        stmt = stmt.where(db.HealthWeek.iso_week <= to)
    with db.SessionLocal() as session:
        return [_health_week_value(row, row.iso_week) for row in session.scalars(stmt.order_by(db.HealthWeek.iso_week))]


@router.get("/health-weeks/{week}", summary="주간 건강 요약 한 건 조회")
def get_health_week(
    week: str,
    response: Response,
    principal: BotPrincipal = Depends(require_bot),
) -> dict[str, Any]:
    _scope(principal, "read:health")
    _week_monday(week)
    with db.SessionLocal() as session:
        row = session.get(db.HealthWeek, week)
        result = _health_week_value(row, week)
        response.headers["ETag"] = _etag(week, result["version"])
        return result


@router.put("/health-weeks/{week}", summary="주간 건강 요약 upsert")
def put_health_week(
    week: str,
    payload: HealthWeekPut,
    request: Request,
    response: Response,
    principal: BotPrincipal = Depends(require_bot),
    if_match: str | None = Header(default=None, alias="If-Match"),
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
) -> dict[str, Any]:
    _scope(principal, "write:health_weeks")
    _week_monday(week)
    values = payload.model_dump(by_alias=True)
    def operation(session: Session) -> tuple[dict[str, Any], int, str | None]:
        row = session.get(db.HealthWeek, week)
        version = row.version if row else 0
        if row is not None:
            _require_match(if_match, week, version)
        elif if_match is not None:
            _require_match(if_match, week, version)
        now = db.utc_now_ms()
        if row is None:
            row = db.HealthWeek(iso_week=week, summary=payload.summary, comment=payload.comment, created_at=now, updated_at=now, version=1)
            session.add(row)
            session.flush()
            _audit(session, principal, request, "create", "health_week", week, None, row.version, ["summary", "comment"])
            status = 201
        else:
            changed = [key for key, value in values.items() if getattr(row, key) != value]
            if changed:
                before = row.version
                row.summary = payload.summary
                row.comment = payload.comment
                row.version += 1
                row.updated_at = now
                session.flush()
                _audit(session, principal, request, "update", "health_week", week, before, row.version, changed)
            status = 200
        result = _health_week_value(row, week)
        return result, status, _etag(week, row.version)
    return _write(request, response, principal, values, operation, idempotency_key)


@router.get("/weekly-notes/{week}", summary="주간 메모 조회")
def get_weekly_note(
    week: str,
    response: Response,
    principal: BotPrincipal = Depends(require_bot),
) -> dict[str, Any]:
    _scope(principal, "read:summary")
    _week_monday(week)
    with db.SessionLocal() as session:
        row = session.get(db.WeeklyNote, week)
        if row and row.deleted_at is not None:
            row = None
        result = _weekly_note_value(row, week)
        response.headers["ETag"] = _etag(week, result["version"])
        return result


@router.put("/weekly-notes/{week}", summary="주간 메모 upsert")
def put_weekly_note(
    week: str,
    payload: WeeklyNotePut,
    request: Request,
    response: Response,
    principal: BotPrincipal = Depends(require_bot),
    if_match: str | None = Header(default=None, alias="If-Match"),
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
) -> dict[str, Any]:
    _scope(principal, "write:weekly_notes")
    _week_monday(week)
    def operation(session: Session) -> tuple[dict[str, Any], int, str | None]:
        row = session.get(db.WeeklyNote, week)
        if row and row.deleted_at is not None:
            now = db.utc_now_ms()
            before = row.version
            row.text = payload.content
            row.deleted_at = None
            row.updated_at = now
            row.version += 1
            session.flush()
            _audit(session, principal, request, "update", "weekly_note", week, before, row.version, ["content", "deletedAt"])
            result = _weekly_note_value(row, week)
            return result, 201, _etag(week, row.version)
        version = row.version if row else 0
        if row is not None:
            _require_match(if_match, week, version)
        elif if_match is not None:
            _require_match(if_match, week, version)
        now = db.utc_now_ms()
        if row is None:
            row = db.WeeklyNote(iso_week=week, text=payload.content, created_at=now, updated_at=now, version=1)
            session.add(row)
            session.flush()
            _audit(session, principal, request, "create", "weekly_note", week, None, row.version, ["content"])
            status = 201
        else:
            changed = row.text != payload.content
            if changed:
                before = row.version
                row.text = payload.content
                row.version += 1
                row.updated_at = now
                session.flush()
                _audit(session, principal, request, "update", "weekly_note", week, before, row.version, ["content"])
            status = 200
        result = _weekly_note_value(row, week)
        return result, status, _etag(week, row.version)
    return _write(request, response, principal, payload.model_dump(by_alias=True), operation, idempotency_key)


@router.get("/diary", summary="기간별 다이어리 조회")
def list_diary(
    principal: BotPrincipal = Depends(require_bot),
    date_from: Date | None = Query(default=None, alias="from"),
    to: Date | None = None,
    include_deleted: bool = Query(default=False, alias="includeDeleted"),
) -> list[dict[str, Any]]:
    _scope(principal, "read:diary")
    _check_date_range(date_from, to)
    stmt = select(db.Diary)
    if not include_deleted:
        stmt = stmt.where(db.Diary.deleted_at.is_(None))
    if date_from:
        stmt = stmt.where(db.Diary.date >= date_from)
    if to:
        stmt = stmt.where(db.Diary.date <= to)
    with db.SessionLocal() as session:
        return [_diary_value(row) for row in session.scalars(stmt.order_by(db.Diary.date, db.Diary.created_at, db.Diary.id))]


@router.get("/diary/{item_date}", summary="하루 다이어리 또는 한 건 조회")
def get_diary(item_date: str, principal: BotPrincipal = Depends(require_bot), include_deleted: bool = Query(default=False, alias="includeDeleted")) -> dict[str, Any]:
    _scope(principal, "read:diary")
    try:
        parsed_date = Date.fromisoformat(item_date)
    except ValueError:
        parsed_date = None
    with db.SessionLocal() as session:
        if parsed_date is None:
            row = session.get(db.Diary, item_date)
            if row is None or (row.deleted_at is not None and not include_deleted):
                raise HTTPException(status_code=404, detail={"code": "NOT_FOUND", "message": "다이어리 기록을 찾을 수 없습니다."})
            return _diary_value(row)
        stmt = select(db.Diary).where(db.Diary.date == parsed_date)
        if not include_deleted:
            stmt = stmt.where(db.Diary.deleted_at.is_(None))
        rows = session.scalars(stmt.order_by(db.Diary.created_at, db.Diary.id))
        return {"date": parsed_date.isoformat(), "entries": [_diary_value(row) for row in rows]}


@router.put("/diary/{item_date}", summary="하루 봇 다이어리 작성 또는 교체")
def put_diary(
    item_date: Date,
    payload: DiaryPut,
    request: Request,
    response: Response,
    principal: BotPrincipal = Depends(require_bot),
    if_match: str | None = Header(default=None, alias="If-Match"),
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
) -> dict[str, Any]:
    _scope(principal, "write:diary")
    item_id = _diary_id(principal, item_date)
    def operation(session: Session) -> tuple[dict[str, Any], int, str | None]:
        row = session.get(db.Diary, item_id)
        if row and if_match is not None:
            _require_match(if_match, row.id, row.version)
        now = db.utc_now_ms()
        if row is None:
            row = db.Diary(id=item_id, date=item_date, text=payload.content, created_at=now, updated_at=now, version=1)
            session.add(row)
            session.flush()
            _audit(session, principal, request, "create", "diary", row.id, None, row.version, ["date", "content"])
            status = 201
        else:
            changed = []
            if row.date != item_date:
                row.date = item_date
                changed.append("date")
            if row.text != payload.content:
                row.text = payload.content
                changed.append("content")
            if row.deleted_at is not None:
                row.deleted_at = None
                changed.append("deletedAt")
            if changed:
                before = row.version
                row.version += 1
                row.updated_at = now
                session.flush()
                _audit(session, principal, request, "update", "diary", row.id, before, row.version, changed)
            status = 200
        result = _diary_value(row)
        return result, status, _etag(row.id, row.version)
    return _write(request, response, principal, payload.model_dump(by_alias=True), operation, idempotency_key)


@router.patch("/diary/{item_date}", summary="하루 봇 다이어리 일부 수정")
def patch_diary(
    item_date: Date,
    payload: DiaryPatch,
    request: Request,
    response: Response,
    principal: BotPrincipal = Depends(require_bot),
    if_match: str | None = Header(default=None, alias="If-Match"),
    idempotency_key: str | None = Header(default=None, alias="Idempotency-Key"),
) -> dict[str, Any]:
    _scope(principal, "write:diary")
    item_id = _diary_id(principal, item_date)
    def operation(session: Session) -> tuple[dict[str, Any], int, str | None]:
        row = session.get(db.Diary, item_id)
        if row is None or row.deleted_at is not None:
            raise HTTPException(status_code=404, detail={"code": "NOT_FOUND", "message": "diary entry not found"})
        _require_match(if_match, row.id, row.version)
        values = payload.model_dump(by_alias=True, exclude_unset=True)
        if any(value is None for value in values.values()):
            raise HTTPException(status_code=422, detail={"code": "NULL_NOT_ALLOWED", "message": "content may not be null"})
        if "content" in values and row.text != values["content"]:
            before = row.version
            row.text = values["content"]
            row.version += 1
            row.updated_at = db.utc_now_ms()
            session.flush()
            _audit(session, principal, request, "update", "diary", row.id, before, row.version, ["content"])
        return _diary_value(row), 200, _etag(row.id, row.version)
    return _write(request, response, principal, payload.model_dump(by_alias=True, exclude_unset=True), operation, idempotency_key)


@router.delete("/diary/{item_id}", summary="다이어리 기록을 휴지통으로 이동")
def delete_diary(item_id: str, request: Request, response: Response, principal: BotPrincipal = Depends(require_bot), if_match: str | None = Header(default=None, alias="If-Match"), idempotency_key: str | None = Header(default=None, alias="Idempotency-Key")) -> dict[str, Any]:
    _scope(principal, "write:diary")
    return _write(request, response, principal, {}, lambda session: _change_trash(session, db.Diary, item_id, "diary", False, _diary_value, principal, request, if_match), idempotency_key)


@router.post("/diary/{item_id}/restore", summary="휴지통의 다이어리 기록 복원")
def restore_diary(item_id: str, request: Request, response: Response, principal: BotPrincipal = Depends(require_bot), if_match: str | None = Header(default=None, alias="If-Match"), idempotency_key: str | None = Header(default=None, alias="Idempotency-Key")) -> dict[str, Any]:
    _scope(principal, "write:diary")
    return _write(request, response, principal, {}, lambda session: _change_trash(session, db.Diary, item_id, "diary", True, _diary_value, principal, request, if_match), idempotency_key)


@router.get("/day", summary="날짜 요약")
def day_summary(item_date: Date = Query(alias="date"), principal: BotPrincipal = Depends(require_bot)) -> dict[str, Any]:
    _scope(principal, "read:summary")
    with db.SessionLocal() as session:
        todos = list(session.scalars(select(db.Todo).where(db.Todo.date <= item_date, _todo_reaches(item_date), db.Todo.deleted_at.is_(None)).order_by(db.Todo.position, db.Todo.id)))
        routines = list(session.scalars(select(db.Routine).where(db.Routine.archived.is_(False)).order_by(db.Routine.created_at, db.Routine.id)))
        from sqlalchemy import func

        done_routines = session.scalar(select(func.count()).select_from(db.RoutineLog).where(db.RoutineLog.date == item_date, db.RoutineLog.done.is_(True)))
        routine_logs = {
            row.routine_id: row.done
            for row in session.scalars(select(db.RoutineLog).where(db.RoutineLog.date == item_date))
        }
        meals = list(session.scalars(select(db.Meal).where(db.Meal.date == item_date, db.Meal.deleted_at.is_(None))))
        workouts = list(session.scalars(select(db.Workout).where(db.Workout.date == item_date, db.Workout.deleted_at.is_(None))))
        return {
            "date": item_date.isoformat(),
            "todos": {"open": sum(not row.done for row in todos), "done": sum(row.done for row in todos), "items": [{"id": row.id, "title": row.title, "done": row.done, "important": row.important} for row in todos]},
            "routines": {"done": int(done_routines or 0), "total": len(routines), "items": [{"id": row.id, "name": row.name, "done": routine_logs.get(row.id, False)} for row in routines]},
            "health": {"kcal": sum(row.kcal or 0 for row in meals), "meals": len(meals), "workouts": len(workouts)},
        }


@router.get("/week", summary="주간 요약")
def week_summary(week: str = Query(pattern=r"^\d{4}-W\d{2}$"), principal: BotPrincipal = Depends(require_bot)) -> dict[str, Any]:
    _scope(principal, "read:summary")
    monday = _week_monday(week)
    days = []
    with db.SessionLocal() as session:
        for offset in range(7):
            day = monday + timedelta(days=offset)
            todos = list(session.scalars(select(db.Todo).where(db.Todo.date <= day, _todo_reaches(day), db.Todo.deleted_at.is_(None))))
            meals = list(session.scalars(select(db.Meal).where(db.Meal.date == day, db.Meal.deleted_at.is_(None))))
            workouts = list(session.scalars(select(db.Workout.id).where(db.Workout.date == day, db.Workout.deleted_at.is_(None))))
            days.append({"date": day.isoformat(), "openTodos": sum(not row.done for row in todos), "doneTodos": sum(row.done for row in todos), "kcal": sum(row.kcal or 0 for row in meals), "workouts": len(workouts)})
        health_week = session.get(db.HealthWeek, week)
        weekly_note = session.get(db.WeeklyNote, week)
        if weekly_note and weekly_note.deleted_at is not None:
            weekly_note = None
        return {
            "week": week, "from": monday.isoformat(), "to": (monday + timedelta(days=6)).isoformat(), "days": days,
            "healthWeek": {"summary": health_week.summary, "comment": health_week.comment} if health_week else {"summary": "", "comment": ""},
            "weeklyNote": _weekly_note_value(weekly_note, week),
        }
