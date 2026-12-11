from __future__ import annotations

import copy
import json
import re
import uuid
from contextvars import ContextVar
from datetime import date as DateValue, datetime, time as TimeValue, timezone
from typing import Any
from zoneinfo import ZoneInfo

from sqlalchemy import delete, func, or_, select
from sqlalchemy.orm import Session

from backend import database as db


KST = ZoneInfo("Asia/Seoul")
STATE_VERSION = 3
DEFAULT_PREFS = {
    "theme": "laze",
    "fontFamily": "noto-sans-kr",
    "view": "daily",
    "todoView": "list",
    "date": datetime.now(KST).date().isoformat(),
    "kcalBaseline": 2200,
    "petals": True,
    "monthWeekStartsOn": "sunday",
    "razePreset": "neon-city",
    "razeColors": {},
}
_request_actor: ContextVar[tuple[str, str, str | None]] = ContextVar("laze_request_actor", default=("ui", "web", None))
_expected_version: ContextVar[tuple[str, str, int] | None] = ContextVar("laze_expected_version", default=None)


class StaleStateVersion(Exception):
    pass


def set_request_actor(actor_type: str, actor_name: str, request_id: str | None) -> Any:
    return _request_actor.set((actor_type, actor_name, request_id))


def reset_request_actor(token: Any) -> None:
    _request_actor.reset(token)


def set_expected_version(collection: str, record_id: str, version: int) -> Any:
    return _expected_version.set((collection, record_id, version))


def reset_expected_version(token: Any) -> None:
    _expected_version.reset(token)


def _state_record_version(state: dict[str, Any], collection: str, record_id: str) -> int | None:
    if collection == "prefs":
        return state.get("prefs", {}).get("version")
    if collection in {"weeklyNotes", "healthWeeks"}:
        return state.get(collection, {}).get(record_id, {}).get("version")
    return next((row.get("version") for row in state.get(collection, []) if row.get("id") == record_id), None)


def add_audit(
    session: Session,
    actor_type: str,
    actor_name: str,
    action: str,
    entity_type: str,
    entity_id: str,
    version_before: int | None,
    version_after: int | None,
    changed_fields: list[str],
    request_id: str | None = None,
) -> None:
    session.add(db.AuditLog(
        id=f"audit_{uuid.uuid4().hex}",
        actor_type=actor_type,
        actor_name=actor_name,
        action=action,
        entity_type=entity_type,
        entity_id=entity_id,
        version_before=version_before,
        version_after=version_after,
        changed_fields=sorted(set(changed_fields)),
        request_id=request_id,
        occurred_at=db.utc_now_ms(),
    ))


def to_epoch_ms(value: Any) -> int:
    if isinstance(value, bool):
        raise ValueError("timestamp must be a string or integer")
    if isinstance(value, (int, float)):
        return int(value)
    if not isinstance(value, str) or not value.strip():
        return db.utc_now_ms()
    raw = value.strip()
    try:
        if len(raw) == 10:
            parsed = datetime.combine(DateValue.fromisoformat(raw), TimeValue.min, KST)
        else:
            parsed = datetime.fromisoformat(raw.replace("Z", "+00:00"))
            if parsed.tzinfo is None:
                parsed = parsed.replace(tzinfo=KST)
    except ValueError as exc:
        raise ValueError(f"invalid timestamp: {raw}") from exc
    return int(parsed.timestamp() * 1000)


def from_epoch_ms(value: int | None) -> str | None:
    if value is None:
        return None
    instant = datetime.fromtimestamp(value / 1000, timezone.utc).astimezone(KST)
    timespec = "seconds" if instant.microsecond == 0 else "milliseconds"
    return instant.isoformat(timespec=timespec)


def to_date(value: Any, *, nullable: bool = False) -> DateValue | None:
    if value in (None, "") and nullable:
        return None
    if isinstance(value, DateValue) and not isinstance(value, datetime):
        return value
    if not isinstance(value, str):
        raise ValueError("date must be YYYY-MM-DD")
    try:
        return DateValue.fromisoformat(value)
    except ValueError as exc:
        raise ValueError(f"invalid date: {value}") from exc


def from_date(value: DateValue | None) -> str | None:
    return value.isoformat() if value else None


def to_time(value: Any) -> TimeValue | None:
    if value in (None, ""):
        return None
    if isinstance(value, TimeValue):
        return value.replace(second=0, microsecond=0)
    if not isinstance(value, str):
        raise ValueError("time must be HH:MM")
    try:
        parsed = TimeValue.fromisoformat(value)
    except ValueError as exc:
        raise ValueError(f"invalid time: {value}") from exc
    return parsed.replace(second=0, microsecond=0)


def from_time(value: TimeValue | None) -> str | None:
    return value.strftime("%H:%M") if value else None


def _extras(row: dict[str, Any], known: set[str]) -> dict[str, Any]:
    metadata = row.get("sourceMetadata")
    extras = dict(metadata) if isinstance(metadata, dict) else {}
    extras.update({key: value for key, value in row.items() if key not in known})
    return extras


def _source(row: dict[str, Any]) -> str:
    source = row.get("source", "ui")
    if not isinstance(source, str) or not source.strip():
        raise ValueError("source must be a non-empty string")
    return source.strip()


def _external_id(row: dict[str, Any]) -> str | None:
    value = row.get("externalId")
    if value in (None, ""):
        return None
    if not isinstance(value, str):
        raise ValueError("externalId must be a string")
    return value


def load_todos(session: Session, start: DateValue | None = None, end: DateValue | None = None, query: str | None = None, recent: int | None = None) -> list[dict[str, Any]]:
    statement = select(db.Todo).where(db.Todo.deleted_at.is_(None))
    if start and end:
        end_date = func.coalesce(db.Todo.source_metadata["endDate"].as_string(), func.strftime("%Y-%m-%d", db.Todo.date))
        statement = statement.where(db.Todo.date <= end, end_date >= start.isoformat())
    if query is not None:
        statement = statement.where(or_(func.lower(db.Todo.title).contains(query.lower(), autoescape=True), func.lower(db.Todo.memo).contains(query.lower(), autoescape=True)))
    statement = statement.order_by(db.Todo.updated_at.desc(), db.Todo.id).limit(recent) if recent else statement.order_by(db.Todo.position, db.Todo.id)
    todo_records = list(session.scalars(statement))
    todo_ids = [row.id for row in todo_records]
    links = list(session.scalars(select(db.TodoTag).where(db.TodoTag.todo_id.in_(todo_ids)).order_by(db.TodoTag.todo_id, db.TodoTag.position)))
    tags_by_todo: dict[str, list[str]] = {}
    for link in links:
        tags_by_todo.setdefault(link.todo_id, []).append(link.tag_id)
    todos = []
    for row in todo_records:
        item = {
            "id": row.id, "title": row.title, "date": from_date(row.date), "startTime": from_time(row.start_time),
            "durationMin": row.duration_min, "done": row.done, "completedAt": from_epoch_ms(row.completed_at),
            "important": row.important, "memo": row.memo, "tagIds": tags_by_todo.get(row.id, []),
            "primaryTagId": row.primary_tag_id, "createdAt": from_epoch_ms(row.created_at),
            "updatedAt": from_epoch_ms(row.updated_at), "version": row.version,
            **({"source": row.source} if row.source != "ui" else {}),
            **({"externalId": row.external_id} if row.external_id else {}), **(row.source_metadata or {}),
        }
        if row.completed_at is None:
            item.pop("completedAt")
        todos.append(item)
    return todos


def load_state(session: Session, todo_start: DateValue | None = None, todo_end: DateValue | None = None) -> dict[str, Any]:
    tags = list(session.scalars(select(db.Tag).order_by(db.Tag.order_index, db.Tag.id)))
    tag_rows = {
        row.id: {
            "id": row.id,
            "name": row.name,
            "memo": row.memo,
            "color": row.color,
            "archived": row.archived,
            "order": row.order_index,
            "createdAt": from_epoch_ms(row.created_at),
            "updatedAt": from_epoch_ms(row.updated_at),
            "version": row.version,
            **({"source": row.source} if row.source != "ui" else {}),
            **({"externalId": row.external_id} if row.external_id else {}),
            **(row.source_metadata or {}),
        }
        for row in tags
    }

    todos = load_todos(session, todo_start, todo_end)

    routines = list(session.scalars(select(db.Routine).order_by(db.Routine.created_at, db.Routine.id)))
    logs = list(session.scalars(select(db.RoutineLog).order_by(db.RoutineLog.date, db.RoutineLog.routine_id)))
    routine_logs: dict[str, dict[str, bool]] = {}
    external_ids: dict[str, dict[str, str]] = {}
    for row in logs:
        log_date = row.date.isoformat()
        routine_logs.setdefault(log_date, {})[row.routine_id] = row.done
        if row.external_id:
            external_ids.setdefault(row.routine_id, {})[log_date] = row.external_id
    routine_rows = []
    for row in routines:
        item = {
            "id": row.id,
            "name": row.name,
            "createdAt": from_epoch_ms(row.created_at),
            "archived": row.archived,
            "version": row.version,
            **({"source": row.source} if row.source != "ui" else {}),
            **(row.source_metadata or {}),
        }
        if external_ids.get(row.id):
            item["externalIdsByDate"] = external_ids[row.id]
        routine_rows.append(item)

    diaries: dict[str, list[dict[str, Any]]] = {}
    for row in session.scalars(select(db.Diary).where(db.Diary.deleted_at.is_(None)).order_by(db.Diary.date, db.Diary.created_at, db.Diary.id)):
        diaries.setdefault(row.date.isoformat(), []).append({
            "id": row.id,
            "text": row.text,
            "createdAt": from_epoch_ms(row.created_at),
            "updatedAt": from_epoch_ms(row.updated_at),
            "version": row.version,
        })

    weekly_notes = {
        row.iso_week: {"text": row.text, "updatedAt": from_epoch_ms(row.updated_at), "version": row.version}
        for row in session.scalars(select(db.WeeklyNote).where(db.WeeklyNote.deleted_at.is_(None)).order_by(db.WeeklyNote.iso_week))
    }

    meals = [_health_dict(row, "meal") for row in session.scalars(select(db.Meal).where(db.Meal.deleted_at.is_(None)).order_by(db.Meal.position, db.Meal.date, db.Meal.time, db.Meal.id))]
    workouts = [_health_dict(row, "workout") for row in session.scalars(select(db.Workout).where(db.Workout.deleted_at.is_(None)).order_by(db.Workout.position, db.Workout.date, db.Workout.time, db.Workout.id))]
    inbody = [_health_dict(row, "inbody") for row in session.scalars(select(db.InBody).where(db.InBody.deleted_at.is_(None)).order_by(db.InBody.position, db.InBody.date, db.InBody.time, db.InBody.id))]
    health_weeks = {
        row.iso_week: {
            "week": row.iso_week,
            "summary": row.summary,
            "comment": row.comment,
            "createdAt": from_epoch_ms(row.created_at),
            "updatedAt": from_epoch_ms(row.updated_at),
            "version": row.version,
        }
        for row in session.scalars(select(db.HealthWeek).order_by(db.HealthWeek.iso_week))
    }

    prefs = session.get(db.Prefs, 1)
    prefs_value = dict(DEFAULT_PREFS)
    if prefs:
        prefs_value.update({
            "theme": prefs.theme,
            "razePreset": prefs.raze_preset,
            "razeColors": prefs.raze_colors or {},
            "fontFamily": prefs.font_family,
            "view": prefs.view,
            "todoView": prefs.todo_view,
            "date": from_date(prefs.date) or prefs_value["date"],
            "kcalBaseline": prefs.kcal_baseline,
            "petals": prefs.petals,
            "monthWeekStartsOn": prefs.month_week_starts_on,
            "updatedAt": from_epoch_ms(prefs.updated_at),
            "version": prefs.version,
        })
    else:
        prefs_value.update({"updatedAt": None, "version": 1})

    return {
        "schemaVersion": STATE_VERSION,
        "todos": todos,
        "tags": list(tag_rows.values()),
        "meals": meals,
        "workouts": workouts,
        "inbody": inbody,
        "healthWeeks": health_weeks,
        "events": [],
        "routines": routine_rows,
        "routineLogs": routine_logs,
        "diaries": diaries,
        "weeklyNotes": weekly_notes,
        "prefs": prefs_value,
    }


def _meal_item_values(row: dict[str, Any]) -> list[dict[str, Any]]:
    items = row.get("items")
    if not isinstance(items, list):
        content = re.sub(r"<br\s*/?>", "\n", str(row.get("content") or ""), flags=re.IGNORECASE)
        food_values: list[dict[str, Any]] = []
        for line in content.splitlines():
            line = re.sub(r"^\s*[-•*·]+\s*", "", line).strip()
            if not line:
                continue

            parts: list[str] = []
            start = 0
            depth = 0
            for index, char in enumerate(line):
                if char in "([{" :
                    depth += 1
                elif char in ")]}":
                    depth = max(0, depth - 1)
                elif depth == 0 and (char == "+" or (char == "," and not (index > 0 and index + 1 < len(line) and line[index - 1].isdigit() and line[index + 1].isdigit()))):
                    part = line[start:index].strip()
                    if part:
                        parts.append(part)
                    start = index + 1
            part = line[start:].strip()
            if part:
                parts.append(part)

            for part in parts:
                match = re.search(r"(?:\s*(?:약|\\?~|≈)\s*)?([\d,]+)\s*kcal(?:\s*\(([^)]*)\))?\s*$", part, re.IGNORECASE)
                name = part
                kcal = None
                if match:
                    name = part[:match.start()].rstrip(" \\~≈~")
                    if match.group(2) and any(value in match.group(2) for value in ("공식", "공시")):
                        kcal = int(match.group(1).replace(",", ""))
                else:
                    name = re.sub(r"\s*\\?~\s*[\d,]+\s*$", "", name)
                name = re.sub(r"\s*(?:약|≈)\s*$", "", name).strip()
                if name:
                    food_values.append({"id": f"{row['id']}:food:{len(food_values) + 1}", "name": name, "kcal": kcal, "kind": "food"})

        if not food_values:
            name = row.get("title", "식단")
            return [{"id": f"{row['id']}:food:1", "name": name, "kcal": row.get("kcal"), "kind": "food"}]

        total_kcal = row.get("kcal")
        verified_kcal = sum(item["kcal"] or 0 for item in food_values)
        remaining_kcal = total_kcal - verified_kcal if isinstance(total_kcal, int) else None
        if remaining_kcal is not None and remaining_kcal > 0:
            food_values.append({"id": f"{row['id']}:adjustment:1", "name": None, "kcal": remaining_kcal, "kind": "adjustment"})
        return food_values
    values = []
    for position, item in enumerate(items):
        if not isinstance(item, dict):
            continue
        kind = item.get("kind", "food")
        values.append({
            "id": item.get("id") or f"{row['id']}:{kind}:{position + 1}",
            "name": item.get("name") if kind == "food" else None,
            "kcal": item.get("kcal"),
            "kind": kind,
            "position": position,
        })
    return values


def _replace_meal_items(session: Session, meal: Any, row: dict[str, Any]) -> None:
    incoming = _meal_item_values(row)
    incoming_ids = {item["id"] for item in incoming}
    existing = {item.id: item for item in meal.items}
    for item_id, item in existing.items():
        if item_id not in incoming_ids:
            session.delete(item)
    for item in incoming:
        current = existing.get(item["id"])
        if current is None:
            meal.items.append(db.MealItem(**item, meal_id=meal.id))
        else:
            for key in ("name", "kcal", "kind", "position"):
                setattr(current, key, item.get(key, 0 if key == "position" else None))


def _health_dict(row: Any, kind: str) -> dict[str, Any]:
    item: dict[str, Any] = {
        "id": row.id,
        "date": from_date(row.date),
        "time": from_time(row.time),
        "title": row.title,
        "content": row.content,
        "comment": row.comment,
        "photos": row.photos or [],
        "externalId": row.external_id,
        "source": row.source,
        "createdAt": from_epoch_ms(row.created_at),
        "updatedAt": from_epoch_ms(row.updated_at),
        "version": row.version,
        **(row.source_metadata or {}),
    }
    if kind == "meal":
        meal_items = [{"id": entry.id, "name": entry.name, "kcal": entry.kcal, "kind": entry.kind} for entry in row.items]
        item.update({"mealType": row.meal_type, "kcal": row.kcal, "items": meal_items})
    elif kind == "workout":
        item.update({"status": row.status, "workoutKind": row.workout_kind})
    else:
        metrics = {"weightKg": row.weight_kg, "muscleKg": row.muscle_kg, "fatPct": row.fat_pct}
        item["metrics"] = {key: value for key, value in metrics.items() if value is not None} or None
    return item


def _common_values(row: dict[str, Any], position: int = 0) -> dict[str, Any]:
    common = {
        "id": row["id"],
        "date": to_date(row.get("date")),
        "time": to_time(row.get("time")),
        "title": row.get("title", ""),
        "content": row.get("content", ""),
        "comment": row.get("comment", ""),
        "photos": row.get("photos") if isinstance(row.get("photos"), list) else [],
        "external_id": _external_id(row),
        "source": _source(row),
        "source_metadata": _extras(row, {"id", "date", "time", "title", "content", "comment", "photos", "externalId", "source", "createdAt", "updatedAt", "version", "mealType", "kcal", "items", "status", "workoutKind", "metrics", "sourceMetadata"}),
        "created_at": to_epoch_ms(row.get("createdAt")),
        "updated_at": to_epoch_ms(row.get("updatedAt", row.get("createdAt"))),
        "version": int(row.get("version", 1)),
        "position": position,
    }
    return common


def import_planner_state(session: Session, state: dict[str, Any]) -> None:
    if state.get("schemaVersion") != STATE_VERSION:
        raise ValueError(f"planner.json schemaVersion must be {STATE_VERSION}")
    if state.get("events"):
        raise ValueError("events must be empty; define an explicit mapping before import")

    tags = state.get("tags", [])
    tag_ids = {row.get("id") for row in tags if isinstance(row, dict)}
    if len(tag_ids) != len(tags):
        raise ValueError("tags contain duplicate or missing ids")
    for position, row in enumerate(tags):
        name = row.get("name")
        if not isinstance(name, str) or not name.strip():
            raise ValueError(f"tag at index {position} has no name")
        session.add(db.Tag(
            id=row["id"],
            name=name.strip(),
            name_key=name.strip().casefold(),
            memo=row.get("memo", ""),
            color=row.get("color", "rose"),
            archived=bool(row.get("archived", False)),
            order_index=float(row.get("order", position)),
            source=_source(row),
            external_id=_external_id(row),
            source_metadata=_extras(row, {"id", "name", "memo", "color", "archived", "order", "source", "externalId", "createdAt", "updatedAt", "version", "sourceMetadata"}),
            created_at=to_epoch_ms(row.get("createdAt")),
            updated_at=to_epoch_ms(row.get("updatedAt", row.get("createdAt"))),
            version=int(row.get("version", 1)),
        ))
    session.flush()

    todo_ids: set[str] = set()
    for position, row in enumerate(state.get("todos", [])):
        if not isinstance(row, dict) or not isinstance(row.get("id"), str) or not isinstance(row.get("title"), str):
            raise ValueError(f"todo at index {position} has an invalid id or title")
        if row["id"] in todo_ids:
            raise ValueError(f"duplicate todo id: {row['id']}")
        todo_ids.add(row["id"])
        linked_tags = row.get("tagIds", [])
        if not isinstance(linked_tags, list) or any(tag_id not in tag_ids for tag_id in linked_tags):
            raise ValueError(f"todo {row['id']} refers to an unknown tag")
        primary_tag_id = row.get("primaryTagId")
        if primary_tag_id is not None and primary_tag_id not in linked_tags:
            raise ValueError(f"todo {row['id']} has a primary tag outside tagIds")
        todo = db.Todo(
            id=row["id"],
            title=row["title"],
            date=to_date(row.get("date"), nullable=True),
            start_time=to_time(row.get("startTime")),
            duration_min=row.get("durationMin"),
            done=bool(row.get("done", False)),
            completed_at=to_epoch_ms(row["completedAt"]) if row.get("completedAt") else None,
            important=bool(row.get("important", False)),
            memo=row.get("memo", ""),
            primary_tag_id=primary_tag_id,
            source=_source(row),
            external_id=_external_id(row),
            source_metadata=_extras(row, {"id", "title", "kind", "notionKind", "date", "startTime", "durationMin", "done", "completedAt", "important", "memo", "tagIds", "primaryTagId", "source", "externalId", "createdAt", "updatedAt", "version", "sourceMetadata"}),
            position=position,
            created_at=to_epoch_ms(row.get("createdAt")),
            updated_at=to_epoch_ms(row.get("updatedAt", row.get("createdAt"))),
            version=int(row.get("version", 1)),
        )
        session.add(todo)
        for index, tag_id in enumerate(dict.fromkeys(linked_tags)):
            session.add(db.TodoTag(todo_id=row["id"], tag_id=tag_id, position=index))
    session.flush()

    routines = state.get("routines", [])
    routine_ids = {row.get("id") for row in routines if isinstance(row, dict)}
    if len(routine_ids) != len(routines):
        raise ValueError("routines contain duplicate or missing ids")
    for position, row in enumerate(routines):
        external_ids = row.get("externalIdsByDate", {})
        if not isinstance(external_ids, dict):
            raise ValueError(f"routine {row['id']} externalIdsByDate must be an object")
        session.add(db.Routine(
            id=row["id"],
            name=row["name"],
            archived=bool(row.get("archived", False)),
            source=_source(row),
            source_metadata=_extras(row, {"id", "name", "createdAt", "archived", "source", "externalIdsByDate", "version", "updatedAt", "sourceMetadata"}),
            created_at=to_epoch_ms(row.get("createdAt")),
            updated_at=to_epoch_ms(row.get("updatedAt", row.get("createdAt"))),
            version=int(row.get("version", 1)),
        ))
    session.flush()

    log_values: dict[tuple[str, DateValue], dict[str, Any]] = {}
    for raw_date, by_routine in state.get("routineLogs", {}).items():
        if not isinstance(by_routine, dict):
            raise ValueError(f"routineLogs[{raw_date}] must be an object")
        log_date = to_date(raw_date)
        for routine_id, done in by_routine.items():
            if routine_id not in routine_ids or not isinstance(done, bool):
                raise ValueError(f"invalid routine log {raw_date}/{routine_id}")
            log_values[(routine_id, log_date)] = {"done": done, "source": "ui", "external_id": None}
    for routine in routines:
        for raw_date, external_id in routine.get("externalIdsByDate", {}).items():
            key = (routine["id"], to_date(raw_date))
            log_values.setdefault(key, {"done": False, "source": routine.get("source", "ui"), "external_id": None})
            log_values[key]["external_id"] = external_id
            log_values[key]["source"] = routine.get("source", "ui")
    for (routine_id, log_date), values in log_values.items():
        session.add(db.RoutineLog(routine_id=routine_id, date=log_date, done=values["done"], source=values["source"], external_id=values["external_id"], created_at=db.utc_now_ms(), updated_at=db.utc_now_ms(), version=1))

    for collection, model in (("meals", db.Meal), ("workouts", db.Workout), ("inbody", db.InBody)):
        for position, row in enumerate(state.get(collection, [])):
            common = _common_values(row, position)
            if model is db.Meal:
                common.update({"meal_type": row.get("mealType", "간식"), "kcal": row.get("kcal")})
                common["items"] = [db.MealItem(**item, meal_id=row["id"]) for item in _meal_item_values(row)]
            elif model is db.Workout:
                common.update({"status": row.get("status", "예정"), "workout_kind": row.get("workoutKind", "기타")})
            else:
                metrics = row.get("metrics") or {}
                if not isinstance(metrics, dict):
                    raise ValueError(f"inbody {row.get('id')} metrics must be an object or null")
                common.update({"weight_kg": metrics.get("weightKg"), "muscle_kg": metrics.get("muscleKg"), "fat_pct": metrics.get("fatPct")})
            session.add(model(**common))

    for item_date, entries in state.get("diaries", {}).items():
        if not isinstance(entries, list):
            raise ValueError(f"diaries[{item_date}] must be an array")
        for entry in entries:
            session.add(db.Diary(id=entry["id"], date=to_date(item_date), text=entry["text"], created_at=to_epoch_ms(entry.get("createdAt")), updated_at=to_epoch_ms(entry.get("updatedAt", entry.get("createdAt"))), version=int(entry.get("version", 1))))

    for week, row in state.get("weeklyNotes", {}).items():
        session.add(db.WeeklyNote(iso_week=week, text=row.get("text", row.get("content", "")), created_at=to_epoch_ms(row.get("createdAt", row.get("updatedAt"))), updated_at=to_epoch_ms(row.get("updatedAt", row.get("createdAt"))), version=int(row.get("version", 1))))

    for week, row in state.get("healthWeeks", {}).items():
        session.add(db.HealthWeek(iso_week=week, summary=row.get("summary", ""), comment=row.get("comment", ""), created_at=to_epoch_ms(row.get("createdAt", row.get("updatedAt"))), updated_at=to_epoch_ms(row.get("updatedAt", row.get("createdAt"))), version=int(row.get("version", 1))))

    prefs = dict(DEFAULT_PREFS)
    prefs.update(state.get("prefs", {}))
    session.add(db.Prefs(
        id=1,
        theme=prefs["theme"],
        raze_preset=prefs.get("razePreset"),
        raze_colors=prefs.get("razeColors", {}),
        font_family=prefs.get("fontFamily", "noto-sans-kr"),
        view=prefs["view"],
        todo_view=prefs["todoView"],
        date=to_date(prefs["date"], nullable=True),
        kcal_baseline=prefs.get("kcalBaseline", 2200),
        petals=prefs.get("petals", True),
        month_week_starts_on=prefs.get("monthWeekStartsOn", "sunday"),
        updated_at=to_epoch_ms(prefs.get("updatedAt", datetime.now(KST).isoformat())),
        version=int(prefs.get("version", 1)),
    ))

    session.flush()


def expected_counts(state: dict[str, Any]) -> dict[str, int]:
    routine_log_keys = {
        (routine_id, raw_date)
        for raw_date, rows in state.get("routineLogs", {}).items()
        for routine_id in rows
    }
    routine_log_keys.update({
        (routine["id"], raw_date)
        for routine in state.get("routines", [])
        for raw_date in routine.get("externalIdsByDate", {})
    })
    return {
        "todos": len(state.get("todos", [])),
        "tags": len(state.get("tags", [])),
        "todo_tags": sum(len(row.get("tagIds", [])) for row in state.get("todos", [])),
        "routines": len(state.get("routines", [])),
        "routine_logs": len(routine_log_keys),
        "diaries": sum(len(rows) for rows in state.get("diaries", {}).values()),
        "weekly_notes": len(state.get("weeklyNotes", {})),
        "meals": len(state.get("meals", [])),
        "workouts": len(state.get("workouts", [])),
        "inbody_records": len(state.get("inbody", [])),
        "health_weeks": len(state.get("healthWeeks", {})),
        "prefs": 1,
    }


def database_counts(session: Session) -> dict[str, int]:
    from sqlalchemy import func

    tables = (db.Todo, db.Tag, db.TodoTag, db.Routine, db.RoutineLog, db.Diary, db.WeeklyNote, db.Meal, db.Workout, db.InBody, db.HealthWeek, db.Prefs)
    return {model.__tablename__: int(session.scalar(select(func.count()).select_from(model)) or 0) for model in tables}


def counts_match(expected: dict[str, int], actual: dict[str, int]) -> bool:
    return expected == actual


def canonical_json(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), default=str)


def _changed_fields(before: dict[str, Any], after: dict[str, Any]) -> list[str]:
    ignored = {"createdAt", "updatedAt", "version"}
    return [key for key in set(before) | set(after) if key not in ignored and before.get(key) != after.get(key)]


def _metadata(row: dict[str, Any], known: set[str]) -> dict[str, Any]:
    return _extras(row, known | {"version", "sourceMetadata"})


def _todo_values(row: dict[str, Any], position: int) -> dict[str, Any]:
    return {
        "id": row["id"],
        "title": row["title"],
        "date": to_date(row.get("date"), nullable=True),
        "start_time": to_time(row.get("startTime")),
        "duration_min": row.get("durationMin"),
        "done": bool(row.get("done", False)),
        "completed_at": to_epoch_ms(row["completedAt"]) if row.get("completedAt") else None,
        "important": bool(row.get("important", False)),
        "memo": row.get("memo", ""),
        "primary_tag_id": row.get("primaryTagId"),
        "source": _source(row),
        "external_id": _external_id(row),
        "source_metadata": _metadata(row, {"id", "title", "kind", "notionKind", "date", "startTime", "durationMin", "done", "completedAt", "important", "memo", "tagIds", "primaryTagId", "source", "externalId", "createdAt", "updatedAt", "version", "sourceMetadata"}),
        "position": position,
    }


def _tag_values(row: dict[str, Any], _position: int) -> dict[str, Any]:
    name = row["name"].strip()
    return {
        "id": row["id"],
        "name": name,
        "name_key": name.casefold(),
        "memo": row.get("memo", ""),
        "color": row.get("color", "rose"),
        "archived": bool(row.get("archived", False)),
        "order_index": float(row.get("order", 0)),
        "source": _source(row),
        "external_id": _external_id(row),
        "source_metadata": _metadata(row, {"id", "name", "memo", "color", "archived", "order", "source", "externalId", "createdAt", "updatedAt", "version", "sourceMetadata"}),
    }


def _routine_values(row: dict[str, Any], _position: int) -> dict[str, Any]:
    return {
        "id": row["id"],
        "name": row["name"],
        "archived": bool(row.get("archived", False)),
        "source": _source(row),
        "source_metadata": _metadata(row, {"id", "name", "archived", "source", "externalIdsByDate", "createdAt", "updatedAt", "version", "sourceMetadata"}),
    }


def _health_values(kind: str, row: dict[str, Any], position: int) -> dict[str, Any]:
    values = _common_values(row, position)
    if kind == "meals":
        values.update({"meal_type": row.get("mealType", "간식"), "kcal": row.get("kcal")})
    elif kind == "workouts":
        values.update({"status": row.get("status", "예정"), "workout_kind": row.get("workoutKind", "기타")})
    else:
        metrics = row.get("metrics") or {}
        values.update({"weight_kg": metrics.get("weightKg"), "muscle_kg": metrics.get("muscleKg"), "fat_pct": metrics.get("fatPct")})
    return values


def _entity_dict(session: Session, model: type[Any], key: Any, serializer) -> dict[str, Any] | None:
    row = session.get(model, key)
    return serializer(row) if row else None


def _save_rows(
    session: Session,
    model: type[Any],
    before_rows: list[dict[str, Any]],
    after_rows: list[dict[str, Any]],
    mapper,
    serializer,
    entity_type: str,
    actor: tuple[str, str, str | None],
    *,
    remove_as: str = "soft_delete",
    key_field: str = "id",
) -> None:
    before_by_id = {row[key_field]: row for row in before_rows}
    after_by_id = {row[key_field]: (position, row) for position, row in enumerate(after_rows)}
    for entity_id, (position, row) in after_by_id.items():
        existing = session.get(model, entity_id)
        values = mapper(row, position)
        if existing is None:
            values["created_at"] = to_epoch_ms(row.get("createdAt"))
            values["updated_at"] = db.utc_now_ms()
            values["version"] = 1
            created = model(**values)
            if model is db.Meal:
                _replace_meal_items(session, created, row)
            session.add(created)
            changed = [key for key in row if key not in {"createdAt", "updatedAt", "version"}]
            add_audit(session, actor[0], actor[1], "create", entity_type, entity_id, None, 1, changed, actor[2])
            if model is db.Todo:
                for tag_position, tag_id in enumerate(dict.fromkeys(row.get("tagIds", []))):
                    session.add(db.TodoTag(todo_id=entity_id, tag_id=tag_id, position=tag_position))
            continue

        old = before_by_id.get(entity_id, serializer(existing))
        changed_fields = _changed_fields(old, row)
        database_changed = any(getattr(existing, key) != value for key, value in values.items() if key not in {"id", "created_at", "source_metadata"})
        if model is db.Meal:
            current_items = [{"id": item.id, "name": item.name, "kcal": item.kcal, "kind": item.kind, "position": item.position} for item in existing.items]
            database_changed = database_changed or current_items != _meal_item_values(row)
        if hasattr(existing, "source_metadata"):
            database_changed = database_changed or existing.source_metadata != values.get("source_metadata", existing.source_metadata)
        if model is db.Todo:
            database_changed = database_changed or [link.tag_id for link in existing.tag_links] != list(dict.fromkeys(row.get("tagIds", [])))
        if not database_changed:
            continue
        version_before = existing.version
        for key, value in values.items():
            if key not in {"id", "created_at", "version", "deleted_at"}:
                setattr(existing, key, value)
        if model is db.Meal:
            _replace_meal_items(session, existing, row)
        if hasattr(existing, "deleted_at") and existing.deleted_at is not None:
            existing.deleted_at = None
            action = "restore"
        else:
            action = "update"
        existing.version = version_before + 1
        existing.updated_at = db.utc_now_ms()
        if model is db.Todo:
            session.execute(delete(db.TodoTag).where(db.TodoTag.todo_id == entity_id), execution_options={"synchronize_session": False})
            for tag_position, tag_id in enumerate(dict.fromkeys(row.get("tagIds", []))):
                session.add(db.TodoTag(todo_id=entity_id, tag_id=tag_id, position=tag_position))
        if not changed_fields:
            changed_fields = ["order"]
        add_audit(session, actor[0], actor[1], action, entity_type, entity_id, version_before, existing.version, changed_fields, actor[2])

    for entity_id, old_row in before_by_id.items():
        if entity_id in after_by_id:
            continue
        existing = session.get(model, entity_id)
        if existing is None:
            continue
        version_before = existing.version
        if remove_as == "archive":
            if existing.archived:
                continue
            existing.archived = True
            fields = ["archived"]
            action = "archive"
        elif remove_as == "soft_delete":
            if existing.deleted_at is not None:
                continue
            existing.deleted_at = db.utc_now_ms()
            fields = ["deletedAt"]
            action = "delete"
        else:
            session.delete(existing)
            fields = ["deleted"]
            action = "delete"
        existing.version = version_before + 1
        existing.updated_at = db.utc_now_ms()
        add_audit(session, actor[0], actor[1], action, entity_type, entity_id, version_before, existing.version, fields, actor[2])


def _plain_rows(before: dict[str, Any], after: dict[str, Any], key: str) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    return list(before.get(key, [])), list(after.get(key, []))


def _diary_rows(value: dict[str, Any]) -> list[dict[str, Any]]:
    return [entry for entries in value.get("diaries", {}).values() for entry in entries]


def _weekly_rows(value: dict[str, Any]) -> list[dict[str, Any]]:
    return [{"isoWeek": week, **row} for week, row in value.get("weeklyNotes", {}).items()]


def _health_week_rows(value: dict[str, Any]) -> list[dict[str, Any]]:
    return [{"isoWeek": week, **row} for week, row in value.get("healthWeeks", {}).items()]


def _save_routine_logs(session: Session, before: dict[str, Any], after: dict[str, Any], actor: tuple[str, str, str | None]) -> None:
    external_by_key = {
        (routine["id"], raw_date): (routine.get("source", "ui"), external_id)
        for routine in after.get("routines", [])
        for raw_date, external_id in routine.get("externalIdsByDate", {}).items()
    }
    for raw_date, routines in after.get("routineLogs", {}).items():
        log_date = to_date(raw_date)
        for routine_id, done in routines.items():
            old_done = before.get("routineLogs", {}).get(raw_date, {}).get(routine_id)
            source, external_id = external_by_key.get((routine_id, raw_date), ("ui", None))
            existing = session.get(db.RoutineLog, (routine_id, log_date))
            if existing is None:
                session.add(db.RoutineLog(routine_id=routine_id, date=log_date, done=done, source=source, external_id=external_id, created_at=db.utc_now_ms(), updated_at=db.utc_now_ms(), version=1))
                add_audit(session, actor[0], actor[1], "create", "routine_log", f"{routine_id}:{raw_date}", None, 1, ["done"], actor[2])
            elif old_done != done or existing.external_id != external_id or existing.source != source:
                version_before = existing.version
                existing.done = done
                existing.external_id = external_id
                existing.source = source
                existing.updated_at = db.utc_now_ms()
                existing.version += 1
                add_audit(session, actor[0], actor[1], "update", "routine_log", f"{routine_id}:{raw_date}", version_before, existing.version, ["done"], actor[2])


def _save_prefs(session: Session, before: dict[str, Any], after: dict[str, Any], actor: tuple[str, str, str | None]) -> None:
    old, new = before.get("prefs", {}), after.get("prefs", {})
    changed = _changed_fields(old, new)
    if not changed:
        return
    row = session.get(db.Prefs, 1)
    if row is None:
        values = new
        row = db.Prefs(id=1)
        session.add(row)
        version_before = None
        action = "create"
    else:
        version_before = row.version
        action = "update"
        values = new
    mapping = {
        "theme": "theme", "razePreset": "raze_preset", "razeColors": "raze_colors", "fontFamily": "font_family",
        "view": "view", "todoView": "todo_view", "date": "date", "kcalBaseline": "kcal_baseline", "petals": "petals",
        "monthWeekStartsOn": "month_week_starts_on",
    }
    for source_key, db_key in mapping.items():
        if source_key not in values:
            continue
        setattr(row, db_key, to_date(values[source_key], nullable=True) if source_key == "date" else values[source_key])
    row.updated_at = db.utc_now_ms()
    row.version = (version_before or 0) + 1
    add_audit(session, actor[0], actor[1], action, "prefs", "1", version_before, row.version, changed, actor[2])


def persist_state_delta(session: Session, before: dict[str, Any], after: dict[str, Any]) -> None:
    actor = _request_actor.get()
    before_rows, after_rows = _plain_rows(before, after, "tags")
    _save_rows(session, db.Tag, before_rows, after_rows, _tag_values, lambda row: {"id": row.id, "name": row.name, "memo": row.memo, "color": row.color, "archived": row.archived, "order": row.order_index, "createdAt": from_epoch_ms(row.created_at), "updatedAt": from_epoch_ms(row.updated_at), "version": row.version, "source": row.source, "externalId": row.external_id, **(row.source_metadata or {})}, "tag", actor, remove_as="archive")
    session.flush()

    before_rows, after_rows = _plain_rows(before, after, "routines")
    _save_rows(session, db.Routine, before_rows, after_rows, _routine_values, lambda row: {"id": row.id, "name": row.name, "archived": row.archived, "createdAt": from_epoch_ms(row.created_at), "updatedAt": from_epoch_ms(row.updated_at), "version": row.version, "source": row.source, **(row.source_metadata or {})}, "routine", actor, remove_as="archive")
    session.flush()

    before_rows, after_rows = _plain_rows(before, after, "todos")
    _save_rows(session, db.Todo, before_rows, after_rows, _todo_values, lambda row: {"id": row.id, "title": row.title, "date": from_date(row.date), "startTime": from_time(row.start_time), "durationMin": row.duration_min, "done": row.done, "completedAt": from_epoch_ms(row.completed_at), "important": row.important, "memo": row.memo, "tagIds": [link.tag_id for link in row.tag_links], "primaryTagId": row.primary_tag_id, "createdAt": from_epoch_ms(row.created_at), "updatedAt": from_epoch_ms(row.updated_at), "version": row.version, "source": row.source, "externalId": row.external_id, **(row.source_metadata or {})}, "todo", actor)

    _save_routine_logs(session, before, after, actor)

    for collection, model in (("meals", db.Meal), ("workouts", db.Workout), ("inbody", db.InBody)):
        before_rows, after_rows = _plain_rows(before, after, collection)
        serializer = lambda row, kind=collection: _health_dict(row, {"meals": "meal", "workouts": "workout", "inbody": "inbody"}[kind])
        _save_rows(session, model, before_rows, after_rows, lambda row, position, kind=collection: _health_values(kind, row, position), serializer, collection.rstrip("s"), actor)

    _save_rows(session, db.Diary, _diary_rows(before), _diary_rows(after), lambda row, _position: {"id": row["id"], "date": to_date(next(day for day, entries in after.get("diaries", {}).items() if any(entry["id"] == row["id"] for entry in entries))), "text": row["text"]}, lambda row: {"id": row.id, "date": from_date(row.date), "text": row.text, "createdAt": from_epoch_ms(row.created_at), "updatedAt": from_epoch_ms(row.updated_at), "version": row.version}, "diary", actor)
    _save_rows(session, db.WeeklyNote, _weekly_rows(before), _weekly_rows(after), lambda row, _position: {"iso_week": row["isoWeek"], "text": row.get("text", "")}, lambda row: {"isoWeek": row.iso_week, "text": row.text, "updatedAt": from_epoch_ms(row.updated_at), "version": row.version}, "weekly_note", actor, key_field="isoWeek")
    _save_rows(session, db.HealthWeek, _health_week_rows(before), _health_week_rows(after), lambda row, _position: {"iso_week": row["isoWeek"], "summary": row.get("summary", ""), "comment": row.get("comment", "")}, lambda row: {"isoWeek": row.iso_week, "summary": row.summary, "comment": row.comment, "createdAt": from_epoch_ms(row.created_at), "updatedAt": from_epoch_ms(row.updated_at), "version": row.version}, "health_week", actor, remove_as="hard_delete", key_field="isoWeek")
    _save_prefs(session, before, after, actor)


def read_state() -> dict[str, Any]:
    with db.SessionLocal() as session:
        return load_state(session)


def update_state(change) -> dict[str, Any]:
    with db.SessionLocal() as session:
        session.connection().exec_driver_sql("BEGIN IMMEDIATE")
        before = load_state(session)
        expected = _expected_version.get()
        if expected:
            collection, record_id, version = expected
            current = _state_record_version(before, collection, record_id)
            if current is not None and current != version:
                raise StaleStateVersion(f"{collection}/{record_id} changed from version {version} to {current}")
        after = copy.deepcopy(before)
        change(after)
        persist_state_delta(session, before, after)
        session.commit()
    return read_state()


def replace_state(state: dict[str, Any]) -> dict[str, Any]:
    with db.SessionLocal() as session:
        session.connection().exec_driver_sql("BEGIN IMMEDIATE")
        for model in (db.TodoTag, db.Todo, db.Tag, db.RoutineLog, db.Routine, db.Diary, db.WeeklyNote, db.Meal, db.Workout, db.InBody, db.HealthWeek, db.Prefs):
            session.execute(delete(model))
        import_planner_state(session, state)
        actor = _request_actor.get()
        add_audit(session, actor[0], actor[1], "reset", "planner", "all", None, None, ["records"], actor[2])
        session.commit()
    return read_state()
