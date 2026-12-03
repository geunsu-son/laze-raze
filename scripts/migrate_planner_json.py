from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import sys
from datetime import datetime
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from sqlalchemy import text

from backend import database as db
from backend.notion_import import merge_notion_snapshot
from backend.state_store import database_counts, expected_counts, import_planner_state, load_state


KST = ZoneInfo("Asia/Seoul")


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def preflight(state: dict[str, Any]) -> dict[str, Any]:
    if state.get("schemaVersion") != 3:
        raise ValueError("Only planner.json schemaVersion 3 is supported by this one-shot importer.")
    if state.get("events"):
        raise ValueError("The events collection is not empty. Define its mapping before importing.")

    tags = state.get("tags", [])
    tag_ids = [row.get("id") for row in tags if isinstance(row, dict)]
    if len(tag_ids) != len(tags) or len(set(tag_ids)) != len(tag_ids):
        raise ValueError("Tags contain a missing or duplicate id.")
    active_names: set[str] = set()
    for row in tags:
        if not isinstance(row.get("name"), str) or not row["name"].strip():
            raise ValueError(f"Tag {row.get('id')} has no name.")
        if not row.get("archived", False):
            key = row["name"].strip().casefold()
            if key in active_names:
                raise ValueError(f"Duplicate active tag name: {row['name']}")
            active_names.add(key)
    tag_external = [(row.get("source", "ui"), row.get("externalId")) for row in tags if row.get("externalId")]
    if len(tag_external) != len(set(tag_external)):
        raise ValueError("tags contains duplicate (source, externalId) values.")

    for collection in ("todos", "routines", "meals", "workouts", "inbody"):
        rows = state.get(collection, [])
        ids = [row.get("id") for row in rows if isinstance(row, dict)]
        if len(ids) != len(rows) or len(set(ids)) != len(ids):
            raise ValueError(f"{collection} contains a missing or duplicate id.")
        external = [(row.get("source", "ui"), row.get("externalId")) for row in rows if row.get("externalId")]
        if len(external) != len(set(external)):
            raise ValueError(f"{collection} contains duplicate (source, externalId) values.")

    routine_external_ids = [
        (routine["id"], routine.get("source", "ui"), external_id)
        for routine in state.get("routines", [])
        for external_id in routine.get("externalIdsByDate", {}).values()
        if external_id
    ]
    if len(routine_external_ids) != len(set(routine_external_ids)):
        raise ValueError("Routine logs contain duplicate (routineId, source, externalId) values.")

    for todo in state.get("todos", []):
        ids = todo.get("tagIds", [])
        if any(tag_id not in tag_ids for tag_id in ids):
            raise ValueError(f"Todo {todo['id']} refers to a missing tag.")
        primary = todo.get("primaryTagId")
        if primary is not None and primary not in ids:
            raise ValueError(f"Todo {todo['id']} has a primary tag outside tagIds.")

    routine_ids = {row["id"] for row in state.get("routines", [])}
    for raw_date, rows in state.get("routineLogs", {}).items():
        if any(routine_id not in routine_ids for routine_id in rows):
            raise ValueError(f"Routine log {raw_date} refers to a missing routine.")

    return expected_counts(state)


def compare_round_trip(source: dict[str, Any], migrated: dict[str, Any]) -> None:
    for collection, key in (("todos", "id"), ("tags", "id"), ("meals", "id"), ("workouts", "id"), ("inbody", "id"), ("routines", "id")):
        source_rows = {row[key]: row for row in source.get(collection, [])}
        migrated_rows = {row[key]: row for row in migrated.get(collection, [])}
        if source_rows.keys() != migrated_rows.keys():
            raise ValueError(f"{collection} IDs changed during database round-trip.")
        for row_id, old in source_rows.items():
            new = migrated_rows[row_id]
            for field, value in old.items():
                if field in {"createdAt", "updatedAt", "version", "completedAt"} and value in (None, ""):
                    continue
                if field == "createdAt" and collection == "routines" and len(str(value)) == 10:
                    continue
                if new.get(field) != value:
                    raise ValueError(f"{collection} {row_id} field {field} changed during database round-trip.")
    for field in ("routineLogs", "weeklyNotes", "diaries", "healthWeeks"):
        if source.get(field, {}) != migrated.get(field, {}):
            if field == "diaries":
                source_items = {row["id"]: row["text"] for values in source.get(field, {}).values() for row in values}
                migrated_items = {row["id"]: row["text"] for values in migrated.get(field, {}).values() for row in values}
                if source_items == migrated_items:
                    continue
            elif field == "routineLogs":
                source_items = {(raw_date, routine_id): done for raw_date, rows in source.get(field, {}).items() for routine_id, done in rows.items()}
                migrated_items = {(raw_date, routine_id): done for raw_date, rows in migrated.get(field, {}).items() for routine_id, done in rows.items()}
                if source_items == migrated_items:
                    continue
            elif field in {"weeklyNotes", "healthWeeks"}:
                source_items = {key: (value.get("text", value.get("summary", "")), value.get("comment", "")) for key, value in source.get(field, {}).items()}
                migrated_items = {key: (value.get("text", value.get("summary", "")), value.get("comment", "")) for key, value in migrated.get(field, {}).items()}
                if source_items == migrated_items:
                    continue
            raise ValueError(f"{field} changed during database round-trip.")


def migrate(source: Path, target: Path, media: Path, notion_snapshot: Path | None = None) -> dict[str, Any]:
    source = source.resolve()
    target = target.resolve()
    media = media.resolve()
    notion_snapshot = notion_snapshot.resolve() if notion_snapshot else None
    if not source.is_file():
        raise FileNotFoundError(f"Source JSON not found: {source}")
    if notion_snapshot and not notion_snapshot.is_file():
        raise FileNotFoundError(f"Notion snapshot not found: {notion_snapshot}")
    if target.exists():
        raise FileExistsError(f"Target database already exists: {target}")
    staging = target.with_name(target.name + ".migrating")
    if staging.exists():
        raise FileExistsError(f"Staging database already exists: {staging}")

    started_hash = sha256(source)
    raw = source.read_bytes()
    state = json.loads(raw.decode("utf-8"))
    notion_hash = sha256(notion_snapshot) if notion_snapshot else None
    notion_import = None
    if notion_snapshot:
        snapshot_state = json.loads(notion_snapshot.read_text(encoding="utf-8"))
        merged = merge_notion_snapshot(state, snapshot_state)
        state = merged["state"]
        notion_import = merged["report"]
    expected = preflight(state)
    stamp = datetime.now(KST).strftime("%Y%m%d-%H%M%S-%f")
    backup_dir = source.parent / "backups" / f"planner-pre-sqlite-{stamp}"
    backup_dir.mkdir(parents=True)
    backup_json = backup_dir / "planner.json"
    shutil.copy2(source, backup_json)
    if sha256(backup_json) != started_hash:
        raise ValueError("The source changed while the safety backup was being created.")

    notion_backup = None
    if notion_snapshot:
        notion_backup = backup_dir / "notion-active-pages.json"
        shutil.copy2(notion_snapshot, notion_backup)
        if sha256(notion_backup) != notion_hash:
            raise ValueError("The Notion snapshot changed while the safety backup was being created.")

    media_backup = None
    if media.is_dir():
        media_backup = backup_dir / "media"
        shutil.copytree(media, media_backup)

    report: dict[str, Any] = {
        "source": str(source),
        "sourceSha256": started_hash,
        "target": str(target),
        "backup": str(backup_json),
        "mediaBackup": str(media_backup) if media_backup else None,
        "expectedCounts": expected,
    }
    if notion_import is not None:
        report.update({"notionSnapshot": str(notion_backup), "notionSnapshotSha256": notion_hash, "notionImport": notion_import})
    try:
        db.configure_database(staging)
        db.run_migrations()
        with db.engine.connect() as connection:
            connection.exec_driver_sql("PRAGMA journal_mode=WAL")
        with db.SessionLocal.begin() as session:
            import_planner_state(session, state)
            session.add(db.AppMetadata(
                key="planner_json_import",
                value={"source": "planner.json", "sourceSha256": started_hash, "notionSnapshotSha256": notion_hash, "notionImport": notion_import, "importedAt": db.utc_now_ms(), "rowCounts": expected},
                updated_at=db.utc_now_ms(),
            ))
        with db.SessionLocal() as session:
            actual = database_counts(session)
            if actual != expected:
                raise ValueError(f"row counts differ: expected {expected}, actual {actual}")
            migrated = load_state(session)
            compare_round_trip(state, migrated)
        with db.engine.connect() as connection:
            fk_errors = list(connection.exec_driver_sql("PRAGMA foreign_key_check"))
            integrity = connection.exec_driver_sql("PRAGMA integrity_check").scalar_one()
            connection.exec_driver_sql("PRAGMA wal_checkpoint(TRUNCATE)")
        if fk_errors:
            raise ValueError(f"foreign_key_check returned {len(fk_errors)} error(s)")
        if integrity != "ok":
            raise ValueError(f"integrity_check returned: {integrity}")
        if sha256(source) != started_hash:
            raise ValueError("planner.json changed during migration; do not use this database. Re-run in a write-paused window.")
        if notion_snapshot and sha256(notion_snapshot) != notion_hash:
            raise ValueError("Notion snapshot changed during migration; do not use this database. Re-run with a stable snapshot.")
        report.update({"actualCounts": actual, "foreignKeyErrors": 0, "integrityCheck": integrity, "status": "verified"})
        db.engine.dispose()
        os.replace(staging, target)
        report["target"] = str(target)
        (backup_dir / "migration-report.json").write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        return report
    except Exception as exc:
        report.update({"status": "failed", "error": str(exc)})
        (backup_dir / "migration-report.json").write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        raise
    finally:
        db.engine.dispose()


def main() -> None:
    parser = argparse.ArgumentParser(description="Back up and migrate planner.json v3 into a new SQLite database.")
    parser.add_argument("--source", type=Path, default=ROOT_DIR / "data" / "planner.json")
    parser.add_argument("--target", type=Path, default=ROOT_DIR / "data" / "planner.sqlite3")
    parser.add_argument("--media", type=Path, default=ROOT_DIR / "data" / "media")
    parser.add_argument("--notion-snapshot", type=Path, help="Merge a JSON snapshot of active Notion pages before the first SQLite import.")
    args = parser.parse_args()
    report = migrate(args.source, args.target, args.media, args.notion_snapshot)
    print(json.dumps(report, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
