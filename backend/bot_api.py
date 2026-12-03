from __future__ import annotations

import hashlib
import hmac
import json
import re
import uuid
from dataclasses import dataclass
from datetime import date as Date, time as Time, timedelta
from typing import Any, Callable, Literal

from fastapi import APIRouter, Depends, Header, HTTPException, Query, Request, Response
from pydantic import BaseModel, ConfigDict, Field, field_validator
from sqlalchemy import delete, select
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


class MealCreate(StrictModel):
    date: Date
    time: Time | None = None
    meal_type: Literal["아침", "점심", "저녁", "간식"] = "간식"
    title: str = Field(min_length=1, max_length=500)
    content: str = ""
    comment: str = ""
    kcal: int | None = Field(default=None, ge=0, le=5000)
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
    workout_kind: Literal["와드", "기타"] = "기타"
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
    workout_kind: Literal["와드", "기타"] | None = None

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


def _todo(row: db.Todo) -> dict[str, Any]:
    return {
        "id": row.id,
        "title": row.title,
        "date": store.from_date(row.date),
        "startTime": store.from_time(row.start_time),
        "durationMin": row.duration_min,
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


def _health(row: Any, kind: str) -> dict[str, Any]:
    item = store._health_dict(row, kind)
    item.pop("photos", None)
    return item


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
    return (db.Meal, "meal") if kind == "meals" else (db.Workout, "workout")


def _create_health_values(kind: str, model: BaseModel, principal: BotPrincipal) -> dict[str, Any]:
    values = model.model_dump(by_alias=True)
    return values | {"source": principal.name}


def _health_create(session: Session, kind: str, values: dict[str, Any], principal: BotPrincipal, request: Request) -> tuple[dict[str, Any], int, str | None]:
    model, serializer_kind = _health_model(kind)
    external_id = values.get("externalId")
    duplicate = session.scalar(select(model).where(model.source == principal.name, model.external_id == external_id)) if external_id else None
    if duplicate:
        previous = _health(duplicate, serializer_kind)
        compare = ("date", "time", "title", "content", "comment", "mealType", "kcal") if kind == "meals" else ("date", "time", "title", "content", "comment", "status", "workoutKind")
        if any(previous.get(key) != _api_value(values.get(key)) for key in compare):
            raise HTTPException(status_code=409, detail={"code": "EXTERNAL_ID_CONFLICT", "message": "같은 externalId의 내용이 다릅니다. 기존 id로 PATCH하세요."})
        return previous, 200, _etag(duplicate.id, duplicate.version)
    now = db.utc_now_ms()
    common = {
        "id": ("meal_" if kind == "meals" else "workout_") + uuid.uuid4().hex,
        "date": values["date"], "time": values.get("time"), "title": values["title"],
        "content": values.get("content", ""), "comment": values.get("comment", ""), "photos": [],
        "external_id": external_id, "source": principal.name, "source_metadata": {}, "position": 0,
        "created_at": now, "updated_at": now, "version": 1,
    }
    if kind == "meals":
        common.update({"meal_type": values.get("mealType", "간식"), "kcal": values.get("kcal")})
    else:
        common.update({"status": values.get("status", "예정"), "workout_kind": values.get("workoutKind", "기타")})
    row = model(**common)
    session.add(row)
    session.flush()
    _audit(session, principal, request, "create", kind.rstrip("s"), row.id, None, 1, list(values))
    value = _health(row, serializer_kind)
    return value, 201, _etag(row.id, row.version)


def _health_patch(session: Session, kind: str, item_id: str, payload: BaseModel, principal: BotPrincipal, request: Request, if_match: str | None) -> tuple[dict[str, Any], str]:
    model, serializer_kind = _health_model(kind)
    row = session.get(model, item_id)
    if row is None or row.deleted_at is not None:
        raise HTTPException(status_code=404, detail={"code": "NOT_FOUND", "message": "기록을 찾을 수 없습니다."})
    _require_match(if_match, row.id, row.version)
    before = _health(row, serializer_kind)
    values = payload.model_dump(by_alias=True, exclude_unset=True)
    nullable = {"time", "kcal"} if kind == "meals" else {"time"}
    if any(key not in nullable and value is None for key, value in values.items()):
        raise HTTPException(status_code=422, detail={"code": "NULL_NOT_ALLOWED", "message": "이 필드는 null이 될 수 없습니다."})
    names = {"date": "date", "time": "time", "title": "title", "content": "content", "comment": "comment", "mealType": "meal_type", "kcal": "kcal", "status": "status", "workoutKind": "workout_kind"}
    changed = [
        key for key, value in values.items()
        if before.get(key) != (value.isoformat(timespec="minutes") if isinstance(value, Time) else value.isoformat() if isinstance(value, Date) else value)
    ]
    if not changed:
        return before, _etag(row.id, row.version)
    version_before = row.version
    for key, value in values.items():
        setattr(row, names[key], value)
    row.version += 1
    row.updated_at = db.utc_now_ms()
    session.flush()
    _audit(session, principal, request, "update", kind.rstrip("s"), row.id, version_before, row.version, changed)
    return _health(row, serializer_kind), _etag(row.id, row.version)


@router.get("/todos", summary="기간별 할 일 조회")
def list_todos(
    principal: BotPrincipal = Depends(require_bot),
    date_from: Date | None = Query(default=None, alias="from"),
    to: Date | None = None,
    done: bool | None = None,
) -> list[dict[str, Any]]:
    _scope(principal, "read:todos")
    if date_from and to and date_from > to:
        raise HTTPException(status_code=422, detail={"code": "INVALID_RANGE", "message": "from은 to보다 늦을 수 없습니다."})
    stmt = select(db.Todo).where(db.Todo.deleted_at.is_(None))
    if date_from:
        stmt = stmt.where(db.Todo.date >= date_from)
    if to:
        stmt = stmt.where(db.Todo.date <= to)
    if done is not None:
        stmt = stmt.where(db.Todo.done.is_(done))
    with db.SessionLocal() as session:
        rows = session.scalars(stmt.order_by(db.Todo.date, db.Todo.position, db.Todo.id)).all()
        return [_todo(row) for row in rows]


@router.get("/todos/{item_id}", summary="할 일 한 건 조회")
def get_todo(item_id: str, response: Response, principal: BotPrincipal = Depends(require_bot)) -> dict[str, Any]:
    _scope(principal, "read:todos")
    with db.SessionLocal() as session:
        row = session.get(db.Todo, item_id)
        if row is None or row.deleted_at is not None:
            raise HTTPException(status_code=404, detail={"code": "NOT_FOUND", "message": "할 일을 찾을 수 없습니다."})
        response.headers["ETag"] = _etag(row.id, row.version)
        return _todo(row)


@router.get("/tags", summary="사용 가능한 태그 조회")
def list_tags(principal: BotPrincipal = Depends(require_bot)) -> list[dict[str, Any]]:
    _scope(principal, "read:todos")
    with db.SessionLocal() as session:
        return [{"id": tag.id, "name": tag.name, "color": tag.color} for tag in session.scalars(select(db.Tag).where(db.Tag.archived.is_(False)).order_by(db.Tag.order_index, db.Tag.id))]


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
) -> list[dict[str, Any]]:
    _scope(principal, "read:health")
    model = db.Meal
    stmt = select(model).where(model.deleted_at.is_(None))
    if item_date:
        stmt = stmt.where(model.date == item_date)
    if date_from:
        stmt = stmt.where(model.date >= date_from)
    if to:
        stmt = stmt.where(model.date <= to)
    with db.SessionLocal() as session:
        return [_health(row, "meal") for row in session.scalars(stmt.order_by(model.date, model.time, model.position, model.id))]


@router.get("/meals/{item_id}", summary="식사 기록 한 건 조회")
def get_meal(item_id: str, response: Response, principal: BotPrincipal = Depends(require_bot)) -> dict[str, Any]:
    _scope(principal, "read:health")
    with db.SessionLocal() as session:
        row = session.get(db.Meal, item_id)
        if row is None or row.deleted_at is not None:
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
    return _write(request, response, principal, payload.model_dump(by_alias=True), lambda session: _health_create(session, "meals", values, principal, request), idempotency_key)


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


@router.get("/workouts", summary="운동 기록 조회")
def list_workouts(
    principal: BotPrincipal = Depends(require_bot),
    item_date: Date | None = Query(default=None, alias="date"),
    date_from: Date | None = Query(default=None, alias="from"),
    to: Date | None = None,
) -> list[dict[str, Any]]:
    _scope(principal, "read:health")
    model = db.Workout
    stmt = select(model).where(model.deleted_at.is_(None))
    if item_date:
        stmt = stmt.where(model.date == item_date)
    if date_from:
        stmt = stmt.where(model.date >= date_from)
    if to:
        stmt = stmt.where(model.date <= to)
    with db.SessionLocal() as session:
        return [_health(row, "workout") for row in session.scalars(stmt.order_by(model.date, model.time, model.position, model.id))]


@router.get("/workouts/{item_id}", summary="운동 기록 한 건 조회")
def get_workout(item_id: str, response: Response, principal: BotPrincipal = Depends(require_bot)) -> dict[str, Any]:
    _scope(principal, "read:health")
    with db.SessionLocal() as session:
        row = session.get(db.Workout, item_id)
        if row is None or row.deleted_at is not None:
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


@router.get("/day", summary="날짜 요약")
def day_summary(item_date: Date = Query(alias="date"), principal: BotPrincipal = Depends(require_bot)) -> dict[str, Any]:
    _scope(principal, "read:summary")
    with db.SessionLocal() as session:
        todos = list(session.scalars(select(db.Todo).where(db.Todo.date == item_date, db.Todo.deleted_at.is_(None)).order_by(db.Todo.position, db.Todo.id)))
        routines = list(session.scalars(select(db.Routine).where(db.Routine.archived.is_(False))))
        from sqlalchemy import func

        done_routines = session.scalar(select(func.count()).select_from(db.RoutineLog).where(db.RoutineLog.date == item_date, db.RoutineLog.done.is_(True)))
        meals = list(session.scalars(select(db.Meal).where(db.Meal.date == item_date, db.Meal.deleted_at.is_(None))))
        workouts = list(session.scalars(select(db.Workout).where(db.Workout.date == item_date, db.Workout.deleted_at.is_(None))))
        return {
            "date": item_date.isoformat(),
            "todos": {"open": sum(not row.done for row in todos), "done": sum(row.done for row in todos), "items": [{"id": row.id, "title": row.title, "done": row.done, "important": row.important} for row in todos]},
            "routines": {"done": int(done_routines or 0), "total": len(routines)},
            "health": {"kcal": sum(row.kcal or 0 for row in meals), "meals": len(meals), "workouts": len(workouts)},
        }


@router.get("/week", summary="주간 요약")
def week_summary(week: str = Query(pattern=r"^\d{4}-W\d{2}$"), principal: BotPrincipal = Depends(require_bot)) -> dict[str, Any]:
    _scope(principal, "read:summary")
    try:
        monday = Date.fromisocalendar(int(week[:4]), int(week[-2:]), 1)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail={"code": "INVALID_WEEK", "message": "유효한 ISO 주가 아닙니다."}) from exc
    days = []
    with db.SessionLocal() as session:
        for offset in range(7):
            day = monday + timedelta(days=offset)
            todos = list(session.scalars(select(db.Todo).where(db.Todo.date == day, db.Todo.deleted_at.is_(None))))
            meals = list(session.scalars(select(db.Meal).where(db.Meal.date == day, db.Meal.deleted_at.is_(None))))
            workouts = list(session.scalars(select(db.Workout.id).where(db.Workout.date == day, db.Workout.deleted_at.is_(None))))
            days.append({"date": day.isoformat(), "openTodos": sum(not row.done for row in todos), "doneTodos": sum(row.done for row in todos), "kcal": sum(row.kcal or 0 for row in meals), "workouts": len(workouts)})
        health_week = session.get(db.HealthWeek, week)
        return {
            "week": week, "from": monday.isoformat(), "to": (monday + timedelta(days=6)).isoformat(), "days": days,
            "healthWeek": {"summary": health_week.summary, "comment": health_week.comment} if health_week else {"summary": "", "comment": ""},
        }
