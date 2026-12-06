from __future__ import annotations

import os
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

from alembic import command
from alembic.config import Config
from sqlalchemy import BigInteger, Boolean, CheckConstraint, Date, Float, ForeignKey, Index, Integer, JSON, String, Text, Time, UniqueConstraint, URL, create_engine, event, text
from sqlalchemy.engine import Engine
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship, sessionmaker


ROOT_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = ROOT_DIR / "data"
STATE_PATH = DATA_DIR / "planner.json"
DEFAULT_DATABASE_PATH = DATA_DIR / "planner.sqlite3"
DATABASE_PATH = Path(os.environ.get("LAZE_DATABASE_PATH", DEFAULT_DATABASE_PATH)).resolve()
KST = ZoneInfo("Asia/Seoul")


def utc_now_ms() -> int:
    return int(datetime.now(timezone.utc).timestamp() * 1000)


class Base(DeclarativeBase):
    pass


class Timestamped:
    created_at: Mapped[int] = mapped_column(BigInteger, nullable=False, default=utc_now_ms)
    updated_at: Mapped[int] = mapped_column(BigInteger, nullable=False, default=utc_now_ms)
    version: Mapped[int] = mapped_column(Integer, nullable=False, default=1)


class Todo(Base, Timestamped):
    __tablename__ = "todos"
    __table_args__ = (
        CheckConstraint("duration_min IS NULL OR duration_min BETWEEN 1 AND 1440", name="ck_todos_duration_min"),
        CheckConstraint("start_time IS NOT NULL OR duration_min IS NULL", name="ck_todos_duration_requires_time"),
        Index("ix_todos_date_done_deleted", "date", "done", "deleted_at"),
        Index("ix_todos_updated_at", "updated_at"),
    )

    id: Mapped[str] = mapped_column(String(120), primary_key=True)
    title: Mapped[str] = mapped_column(Text, nullable=False)
    date: Mapped[Any | None] = mapped_column(Date, nullable=True)
    start_time: Mapped[Any | None] = mapped_column(Time, nullable=True)
    duration_min: Mapped[int | None] = mapped_column(Integer, nullable=True)
    done: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    completed_at: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    important: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    memo: Mapped[str] = mapped_column(Text, nullable=False, default="")
    primary_tag_id: Mapped[str | None] = mapped_column(ForeignKey("tags.id", ondelete="SET NULL"), nullable=True)
    source: Mapped[str] = mapped_column(String(100), nullable=False, default="ui")
    external_id: Mapped[str | None] = mapped_column(String(255), nullable=True)
    source_metadata: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)
    position: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    deleted_at: Mapped[int | None] = mapped_column(BigInteger, nullable=True)

    tag_links: Mapped[list[TodoTag]] = relationship(back_populates="todo", cascade="all, delete-orphan", order_by="TodoTag.position")


class Tag(Base, Timestamped):
    __tablename__ = "tags"
    __table_args__ = (
        Index("uq_tags_active_name_key", "name_key", unique=True, sqlite_where=text("archived = 0")),
    )

    id: Mapped[str] = mapped_column(String(120), primary_key=True)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    name_key: Mapped[str] = mapped_column(String(120), nullable=False)
    memo: Mapped[str] = mapped_column(Text, nullable=False, default="")
    color: Mapped[str] = mapped_column(String(30), nullable=False, default="rose")
    archived: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    order_index: Mapped[float] = mapped_column(Float, nullable=False, default=0)
    source: Mapped[str] = mapped_column(String(100), nullable=False, default="ui")
    external_id: Mapped[str | None] = mapped_column(String(255), nullable=True)
    source_metadata: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)

    todo_links: Mapped[list[TodoTag]] = relationship(back_populates="tag")


class TodoTag(Base):
    __tablename__ = "todo_tags"
    __table_args__ = (UniqueConstraint("todo_id", "position", name="uq_todo_tags_position"),)

    todo_id: Mapped[str] = mapped_column(ForeignKey("todos.id", ondelete="CASCADE"), primary_key=True)
    tag_id: Mapped[str] = mapped_column(ForeignKey("tags.id", ondelete="CASCADE"), primary_key=True)
    position: Mapped[int] = mapped_column(Integer, nullable=False)

    todo: Mapped[Todo] = relationship(back_populates="tag_links")
    tag: Mapped[Tag] = relationship(back_populates="todo_links")


class Routine(Base, Timestamped):
    __tablename__ = "routines"

    id: Mapped[str] = mapped_column(String(120), primary_key=True)
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    archived: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    source: Mapped[str] = mapped_column(String(100), nullable=False, default="ui")
    source_metadata: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)

    logs: Mapped[list[RoutineLog]] = relationship(back_populates="routine")


class RoutineLog(Base, Timestamped):
    __tablename__ = "routine_logs"
    __table_args__ = (Index("ix_routine_logs_date", "date"),)

    routine_id: Mapped[str] = mapped_column(ForeignKey("routines.id", ondelete="CASCADE"), primary_key=True)
    date: Mapped[Any] = mapped_column(Date, primary_key=True)
    done: Mapped[bool] = mapped_column(Boolean, nullable=False)
    external_id: Mapped[str | None] = mapped_column(String(255), nullable=True)
    source: Mapped[str] = mapped_column(String(100), nullable=False, default="ui")

    routine: Mapped[Routine] = relationship(back_populates="logs")


class Diary(Base, Timestamped):
    __tablename__ = "diaries"
    __table_args__ = (Index("ix_diaries_date_deleted", "date", "deleted_at"),)

    id: Mapped[str] = mapped_column(String(120), primary_key=True)
    date: Mapped[Any] = mapped_column(Date, nullable=False)
    text: Mapped[str] = mapped_column(Text, nullable=False)
    deleted_at: Mapped[int | None] = mapped_column(BigInteger, nullable=True)


class WeeklyNote(Base, Timestamped):
    __tablename__ = "weekly_notes"

    iso_week: Mapped[str] = mapped_column(String(8), primary_key=True)
    text: Mapped[str] = mapped_column(Text, nullable=False)
    deleted_at: Mapped[int | None] = mapped_column(BigInteger, nullable=True)


class HealthRecord(Timestamped):
    id: Mapped[str] = mapped_column(String(120), primary_key=True)
    date: Mapped[Any] = mapped_column(Date, nullable=False)
    time: Mapped[Any | None] = mapped_column(Time, nullable=True)
    title: Mapped[str] = mapped_column(Text, nullable=False)
    content: Mapped[str] = mapped_column(Text, nullable=False, default="")
    comment: Mapped[str] = mapped_column(Text, nullable=False, default="")
    photos: Mapped[list[dict[str, str]]] = mapped_column(JSON, nullable=False, default=list)
    external_id: Mapped[str | None] = mapped_column(String(255), nullable=True)
    source: Mapped[str] = mapped_column(String(100), nullable=False, default="ui")
    source_metadata: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)
    position: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    deleted_at: Mapped[int | None] = mapped_column(BigInteger, nullable=True)


class Meal(Base, HealthRecord):
    __tablename__ = "meals"
    __table_args__ = (
        CheckConstraint("kcal IS NULL OR kcal BETWEEN 0 AND 5000", name="ck_meals_kcal"),
        Index("ix_meals_date_time_deleted", "date", "time", "deleted_at"),
    )

    meal_type: Mapped[str] = mapped_column(String(20), nullable=False, default="간식")
    kcal: Mapped[int | None] = mapped_column(Integer, nullable=True)
    items: Mapped[list["MealItem"]] = relationship(back_populates="meal", cascade="all, delete-orphan", order_by="MealItem.position")


class MealItem(Base, Timestamped):
    __tablename__ = "meal_items"
    __table_args__ = (
        CheckConstraint("kind IN ('food', 'adjustment')", name="ck_meal_items_kind"),
        CheckConstraint("kcal IS NULL OR kcal BETWEEN 0 AND 5000", name="ck_meal_items_kcal"),
        CheckConstraint("(kind = 'food' AND name IS NOT NULL AND length(trim(name)) > 0) OR (kind = 'adjustment' AND name IS NULL AND kcal IS NOT NULL)", name="ck_meal_items_value"),
        Index("ix_meal_items_meal_position", "meal_id", "position"),
    )

    id: Mapped[str] = mapped_column(String(120), primary_key=True)
    meal_id: Mapped[str] = mapped_column(ForeignKey("meals.id", ondelete="CASCADE"), nullable=False)
    name: Mapped[str | None] = mapped_column(Text, nullable=True)
    kcal: Mapped[int | None] = mapped_column(Integer, nullable=True)
    kind: Mapped[str] = mapped_column(String(20), nullable=False, default="food")
    position: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    meal: Mapped[Meal] = relationship(back_populates="items")


class Workout(Base, HealthRecord):
    __tablename__ = "workouts"
    __table_args__ = (Index("ix_workouts_date_time_deleted", "date", "time", "deleted_at"),)

    status: Mapped[str] = mapped_column(String(20), nullable=False, default="예정")
    workout_kind: Mapped[str] = mapped_column(String(20), nullable=False, default="기타")


class InBody(Base, HealthRecord):
    __tablename__ = "inbody_records"
    __table_args__ = (Index("ix_inbody_date_deleted", "date", "deleted_at"),)

    weight_kg: Mapped[float | None] = mapped_column(Float, nullable=True)
    muscle_kg: Mapped[float | None] = mapped_column(Float, nullable=True)
    fat_pct: Mapped[float | None] = mapped_column(Float, nullable=True)


class HealthWeek(Base, Timestamped):
    __tablename__ = "health_weeks"

    iso_week: Mapped[str] = mapped_column(String(8), primary_key=True)
    summary: Mapped[str] = mapped_column(Text, nullable=False, default="")
    comment: Mapped[str] = mapped_column(Text, nullable=False, default="")


class Prefs(Base):
    __tablename__ = "prefs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, default=1)
    theme: Mapped[str] = mapped_column(String(20), nullable=False, default="laze")
    raze_preset: Mapped[str | None] = mapped_column(String(40), nullable=True)
    raze_colors: Mapped[dict[str, str]] = mapped_column(JSON, nullable=False, default=dict)
    font_family: Mapped[str] = mapped_column(String(40), nullable=False, default="noto-sans-kr")
    view: Mapped[str] = mapped_column(String(20), nullable=False, default="daily")
    todo_view: Mapped[str] = mapped_column(String(20), nullable=False, default="list")
    date: Mapped[Any | None] = mapped_column(Date, nullable=True)
    kcal_baseline: Mapped[int] = mapped_column(Integer, nullable=False, default=2200)
    petals: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    month_week_starts_on: Mapped[str] = mapped_column(String(10), nullable=False, default="sunday", server_default="sunday")
    updated_at: Mapped[int] = mapped_column(BigInteger, nullable=False, default=utc_now_ms)
    version: Mapped[int] = mapped_column(Integer, nullable=False, default=1)


class BotToken(Base):
    __tablename__ = "bot_tokens"

    id: Mapped[str] = mapped_column(String(120), primary_key=True)
    name: Mapped[str] = mapped_column(String(100), nullable=False, unique=True)
    token_prefix: Mapped[str] = mapped_column(String(24), nullable=False, index=True)
    token_hash: Mapped[str] = mapped_column(String(64), nullable=False, unique=True)
    scopes: Mapped[list[str]] = mapped_column(JSON, nullable=False, default=list)
    created_at: Mapped[int] = mapped_column(BigInteger, nullable=False, default=utc_now_ms)
    expires_at: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    revoked_at: Mapped[int | None] = mapped_column(BigInteger, nullable=True)
    last_used_at: Mapped[int | None] = mapped_column(BigInteger, nullable=True)


class IdempotencyKey(Base):
    __tablename__ = "idempotency_keys"

    principal_id: Mapped[str] = mapped_column(ForeignKey("bot_tokens.id", ondelete="CASCADE"), primary_key=True)
    key: Mapped[str] = mapped_column(String(200), primary_key=True)
    method: Mapped[str] = mapped_column(String(10), nullable=False)
    path: Mapped[str] = mapped_column(String(300), nullable=False)
    request_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    response_status: Mapped[int] = mapped_column(Integer, nullable=False)
    response_json: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False)
    created_at: Mapped[int] = mapped_column(BigInteger, nullable=False, default=utc_now_ms)


class AuditLog(Base):
    __tablename__ = "audit_log"
    __table_args__ = (
        Index("ix_audit_entity_time", "entity_type", "entity_id", "occurred_at"),
        Index("ix_audit_actor_time", "actor_name", "occurred_at"),
    )

    id: Mapped[str] = mapped_column(String(120), primary_key=True)
    actor_type: Mapped[str] = mapped_column(String(20), nullable=False)
    actor_name: Mapped[str] = mapped_column(String(100), nullable=False)
    action: Mapped[str] = mapped_column(String(40), nullable=False)
    entity_type: Mapped[str] = mapped_column(String(40), nullable=False)
    entity_id: Mapped[str] = mapped_column(String(120), nullable=False)
    version_before: Mapped[int | None] = mapped_column(Integer, nullable=True)
    version_after: Mapped[int | None] = mapped_column(Integer, nullable=True)
    changed_fields: Mapped[list[str]] = mapped_column(JSON, nullable=False, default=list)
    request_id: Mapped[str | None] = mapped_column(String(120), nullable=True)
    occurred_at: Mapped[int] = mapped_column(BigInteger, nullable=False, default=utc_now_ms)


class AppMetadata(Base):
    __tablename__ = "app_metadata"

    key: Mapped[str] = mapped_column(String(100), primary_key=True)
    value: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)
    updated_at: Mapped[int] = mapped_column(BigInteger, nullable=False, default=utc_now_ms)


def _make_engine(path: Path) -> Engine:
    path.parent.mkdir(parents=True, exist_ok=True)
    database_url = URL.create("sqlite", database=str(path))
    created = create_engine(database_url, connect_args={"timeout": 5}, future=True)

    @event.listens_for(created, "connect")
    def configure_sqlite(dbapi_connection: Any, _connection_record: Any) -> None:
        cursor = dbapi_connection.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.execute("PRAGMA busy_timeout=5000")
        cursor.close()

    return created


engine: Engine = _make_engine(DATABASE_PATH)
SessionLocal = sessionmaker(bind=engine, expire_on_commit=False)


def configure_database(path: str | Path) -> None:
    global DATABASE_PATH, engine, SessionLocal
    DATABASE_PATH = Path(path).resolve()
    engine.dispose()
    engine = _make_engine(DATABASE_PATH)
    SessionLocal = sessionmaker(bind=engine, expire_on_commit=False)


def backup_database(prefix: str = "planner-before-reset") -> Path:
    backup_dir = DATABASE_PATH.parent / "backups"
    backup_dir.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(KST).strftime("%Y%m%d-%H%M%S-%f")
    backup_path = backup_dir / f"{prefix}-{stamp}.sqlite3"
    with sqlite3.connect(DATABASE_PATH, timeout=5) as source:
        with sqlite3.connect(backup_path) as destination:
            source.backup(destination)
    return backup_path


def run_migrations() -> None:
    config = Config(str(ROOT_DIR / "alembic.ini"))
    config.set_main_option("script_location", str(ROOT_DIR / "alembic"))
    config.set_main_option("sqlalchemy.url", str(engine.url).replace("%", "%%"))
    command.upgrade(config, "head")


def ensure_database_ready() -> None:
    if not DATABASE_PATH.exists() and STATE_PATH.is_file():
        raise RuntimeError("planner.json이 있습니다. 먼저 `python scripts/migrate_planner_json.py`를 실행하세요.")
    run_migrations()
    with engine.connect() as connection:
        connection.exec_driver_sql("PRAGMA journal_mode=WAL")
    with SessionLocal.begin() as session:
        import_marker = session.get(AppMetadata, "planner_json_import")
        if STATE_PATH.is_file() and (import_marker is None or import_marker.value.get("source") != "planner.json"):
            raise RuntimeError("planner.json이 있지만 SQLite 이관 완료 기록이 없습니다. `python scripts/migrate_planner_json.py`를 실행하세요.")
        if import_marker is None:
            session.add(AppMetadata(key="planner_json_import", value={"source": "fresh"}))
        if session.get(Prefs, 1) is None:
            session.add(Prefs(id=1, theme="laze", raze_preset="neon-city", raze_colors={}, font_family="noto-sans-kr", view="daily", todo_view="list", kcal_baseline=2200, petals=True, version=1))


def unique_external_index(model: type[Any], name: str) -> Index:
    return Index(name, model.source, model.external_id, unique=True, sqlite_where=model.external_id.is_not(None))


for model, index_name in (
    (Todo, "uq_todos_source_external"),
    (Tag, "uq_tags_source_external"),
    (Meal, "uq_meals_source_external"),
    (Workout, "uq_workouts_source_external"),
    (InBody, "uq_inbody_source_external"),
):
    unique_external_index(model, index_name)

Index(
    "uq_routine_logs_routine_source_external",
    RoutineLog.routine_id,
    RoutineLog.source,
    RoutineLog.external_id,
    unique=True,
    sqlite_where=RoutineLog.external_id.is_not(None),
)
