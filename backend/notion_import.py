from __future__ import annotations

import hashlib
import json
import re
from datetime import date, datetime, time, timedelta, timezone
from typing import Any
from zoneinfo import ZoneInfo


KST = ZoneInfo("Asia/Seoul")
MEMO_KINDS = {"생각/메모", "할일/메모"}
MEAL_TYPES = {"아침", "점심", "저녁", "간식"}


def _notion_id(url: str, prefix: str) -> str:
    match = re.search(r"(?i)([0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}|[0-9a-f]{32})", url)
    if not match:
        raise ValueError(f"Notion URL has no page ID: {url}")
    compact = match.group(1).replace("-", "").lower()
    return f"{prefix}_notion_{compact}"


def _json_list(value: Any) -> list[Any]:
    if isinstance(value, list):
        return value
    if not isinstance(value, str) or not value.strip():
        return []
    try:
        decoded = json.loads(value)
    except json.JSONDecodeError:
        return [value]
    return decoded if isinstance(decoded, list) else [decoded]


def _parse_datetime(value: Any, *, date_only: bool = False) -> datetime | None:
    if not isinstance(value, str) or not value.strip():
        return None
    raw = value.strip()
    try:
        if date_only and len(raw) == 10:
            return datetime.combine(date.fromisoformat(raw), time.min, KST)
        parsed = datetime.fromisoformat(raw.replace("Z", "+00:00"))
    except ValueError as exc:
        raise ValueError(f"Invalid Notion date value: {raw}") from exc
    if parsed.tzinfo is None:
        parsed = parsed.replace(tzinfo=KST)
    return parsed.astimezone(KST)


def _has_datetime(row: dict[str, Any], property_name: str) -> bool:
    value = row.get(f"date:{property_name}:is_datetime")
    return value is True or value == 1 or str(value).lower() in {"1", "true"}


def _local_date_and_time(row: dict[str, Any], property_name: str) -> tuple[str | None, str | None, datetime | None]:
    start = row.get(f"date:{property_name}:start")
    is_datetime = _has_datetime(row, property_name)
    parsed = _parse_datetime(start, date_only=not is_datetime)
    if parsed is None:
        created = _parse_datetime(row.get("createdTime"))
        if created is None:
            return None, None, None
        parsed = created
    has_time = is_datetime or (isinstance(start, str) and len(start) > 10)
    return parsed.date().isoformat(), parsed.strftime("%H:%M") if has_time else None, parsed


def _row_matches_year(row: dict[str, Any], property_name: str, year: int, basis: str) -> tuple[str, str | None, datetime | None] | None:
    date_value, time_value, parsed = _local_date_and_time(row, property_name)
    has_date_property = bool(row.get(f"date:{property_name}:start"))
    if has_date_property and parsed and parsed.year == year:
        return (date_value or "", time_value, parsed)
    if basis in {"created", "either"}:
        created = _parse_datetime(row.get("createdTime"))
        if created and created.year == year:
            return (date_value or created.date().isoformat(), time_value, parsed or created)
    return None


def _timestamp(value: Any, fallback: str) -> str:
    parsed = _parse_datetime(value)
    return parsed.isoformat(timespec="seconds") if parsed else fallback


def _page_content(snapshot: dict[str, Any], url: str) -> str:
    contents = snapshot.get("pageContents", {})
    value = contents.get(url, "") if isinstance(contents, dict) else ""
    return value if isinstance(value, str) else ""


def _active_rows(snapshot: dict[str, Any], kind: str, rows: Any) -> list[dict[str, Any]]:
    active = snapshot.get("activePageUrls", {}).get(kind)
    if not isinstance(active, list) or not active:
        raise ValueError(f"Notion snapshot is missing the active {kind} page URL list.")
    active_urls = set(active)
    result = []
    for row in rows if isinstance(rows, list) else []:
        if not isinstance(row, dict) or not isinstance(row.get("url"), str):
            raise ValueError(f"Notion {kind} snapshot contains a row without a URL.")
        if row["url"] in active_urls:
            result.append(row)
    return result


def _upsert_external(rows: list[dict[str, Any]], incoming: dict[str, Any]) -> bool:
    external_id = incoming.get("externalId")
    existing = next((row for row in rows if external_id and row.get("externalId") == external_id), None)
    if existing is None:
        rows.append(incoming)
        return True
    return False


def _diary_text(title: str, memo: Any, page_content: str) -> str:
    parts = [f"# {title.strip()}" if title.strip() else ""]
    for value in (memo, page_content):
        if isinstance(value, str) and value.strip() and value.strip() not in parts:
            parts.append(value.strip())
    return "\n\n".join(part for part in parts if part)


def _add_diary(state: dict[str, Any], item_date: str, item_id: str, text: str, stamp: str) -> bool:
    entries = state.setdefault("diaries", {}).setdefault(item_date, [])
    existing = next((row for row in entries if row.get("id") == item_id), None)
    if existing:
        return False
    entries.append({"id": item_id, "text": text, "createdAt": stamp, "updatedAt": stamp})
    return True


def _routine_base(name: str) -> str:
    return re.sub(r"\s+\d+회차$", "", name.strip())


def _routine_checks(markdown: str) -> dict[str, bool]:
    checks: dict[str, list[bool]] = {}
    for match in re.finditer(r"(?m)^\s*[-*]\s+\[([ xX])\]\s+(.+?)\s*$", markdown):
        done = match.group(1).lower() == "x"
        name = _routine_base(match.group(2))
        checks.setdefault(name, []).append(done)
    return {name: all(values) for name, values in checks.items()}


def _to_kcal(value: Any) -> int | None:
    if isinstance(value, bool) or value in (None, ""):
        return None
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return int(round(number)) if 0 <= number <= 5000 else None


def _metrics(content: str) -> dict[str, float]:
    result: dict[str, float] = {}
    patterns = {
        "weightKg": r"(?:체중|몸무게)\s*[:：]?\s*(\d+(?:\.\d+)?)",
        "muscleKg": r"(?:골격근량|근육량)\s*[:：]?\s*(\d+(?:\.\d+)?)",
        "fatPct": r"(?:체지방률|체지방)\s*[:：]?\s*(\d+(?:\.\d+)?)\s*%?",
    }
    for key, pattern in patterns.items():
        match = re.search(pattern, content)
        if match:
            result[key] = float(match.group(1))
    return result


def merge_notion_snapshot(state: dict[str, Any], snapshot: dict[str, Any]) -> dict[str, Any]:
    """Merge active Notion page snapshots into a schemaVersion 3 planner state."""
    year = snapshot.get("year")
    if not isinstance(year, int) or year < 2000 or year > 2100:
        raise ValueError("Notion snapshot year must be a four-digit year.")
    basis = snapshot.get("yearBasis", "date")
    if basis not in {"date", "created", "either"}:
        raise ValueError("yearBasis must be date, created, or either.")
    result = json.loads(json.dumps(state, ensure_ascii=False))
    stamp = _timestamp(snapshot.get("fetchedAt"), datetime.now(KST).isoformat(timespec="seconds"))
    result.setdefault("schemaVersion", 3)
    result.setdefault("routineLogs", {})
    result.setdefault("healthWeeks", {})
    report: dict[str, Any] = {"year": year, "yearBasis": basis, "sourceRows": {}, "imported": {}}

    project_rows = _active_rows(snapshot, "projects", snapshot.get("projects", []))
    tags = result.setdefault("tags", [])
    tag_by_url = {row.get("externalId"): row["id"] for row in tags if row.get("externalId")}
    tags_by_name = {row.get("name", "").strip().casefold(): row["id"] for row in tags}
    new_tag_count = 0
    for index, row in enumerate(project_rows):
        url = row["url"]
        name = row.get("프로젝트")
        if not isinstance(name, str) or not name.strip():
            continue
        key = name.strip().casefold()
        tag_id = tag_by_url.get(url) or tags_by_name.get(key)
        if tag_id:
            tag_by_url[url] = tag_id
            continue
        tag_id = _notion_id(url, "tag")
        tag = {
            "id": tag_id,
            "name": name.strip(),
            "memo": "",
            "color": "rose",
            "archived": False,
            "order": max((float(item.get("order", 0)) for item in tags), default=-1) + 1 + index,
            "createdAt": stamp,
            "updatedAt": stamp,
            "source": "notion",
            "externalId": url,
            "notionStatus": row.get("상태"),
        }
        tags.append(tag)
        tag_by_url[url] = tag_id
        tags_by_name[key] = tag_id
        new_tag_count += 1
    report["imported"]["tags"] = new_tag_count

    todo_rows = _active_rows(snapshot, "todos", snapshot.get("todos", []))
    routines_by_name = {row.get("name", "").strip().casefold(): row for row in result.setdefault("routines", [])}
    routine_count = 0
    preserved_existing = {"tags": 0, "todos": 0, "routines": 0, "diaries": 0, "routineLogs": 0, "weeklyNotes": 0, "healthWeeks": 0, "meals": 0, "workouts": 0, "inbody": 0}
    diary_count = 0
    todo_count = 0
    todo_kinds: dict[str, int] = {}
    unresolved_project_urls: set[str] = set()
    routine_names_seen: set[str] = set()
    for row in todo_rows:
        match = _row_matches_year(row, "기간", year, basis)
        if not match:
            continue
        item_date, start_time, start_datetime = match
        url = row["url"]
        title = str(row.get("할 일") or "").strip()
        if not title:
            raise ValueError(f"Notion TODO page has no title: {url}")
        kind = str(row.get("구분") or "")
        status = str(row.get("상태") or "시작 전")
        todo_kinds[kind or "(없음)"] = todo_kinds.get(kind or "(없음)", 0) + 1
        if kind in MEMO_KINDS:
            if _add_diary(result, item_date, _notion_id(url, "diary"), _diary_text(title, row.get("MEMO"), _page_content(snapshot, url)), stamp):
                diary_count += 1
            else:
                preserved_existing["diaries"] += 1
            continue
        if kind == "루틴":
            checks = _routine_checks(_page_content(snapshot, url))
            for routine_name, done in checks.items():
                routine_key = routine_name.casefold()
                routine = routines_by_name.get(routine_key)
                if routine is None:
                    routine_id = f"routine_notion_{hashlib.sha1(routine_name.encode('utf-8')).hexdigest()[:12]}"
                    routine = {"id": routine_id, "name": routine_name, "createdAt": stamp, "source": "notion"}
                    result["routines"].append(routine)
                    routines_by_name[routine_key] = routine
                    report["imported"]["routines"] = report["imported"].get("routines", 0) + 1
                elif routine_key not in routine_names_seen:
                    preserved_existing["routines"] += 1
                routine_names_seen.add(routine_key)
                day_logs = result["routineLogs"].setdefault(item_date, {})
                if routine["id"] in day_logs:
                    preserved_existing["routineLogs"] += 1
                else:
                    day_logs[routine["id"]] = done
                    routine_count += 1
                routine.setdefault("externalIdsByDate", {})[item_date] = url
            continue

        relation_urls = [value for value in _json_list(row.get("프로젝트 DB")) if isinstance(value, str)]
        linked_tags = list(dict.fromkeys(tag_by_url[value] for value in relation_urls if value in tag_by_url))
        unresolved_project_urls.update(value for value in relation_urls if value not in tag_by_url)
        end_value = row.get("date:기간:end")
        duration = None
        if start_time:
            end_datetime = _parse_datetime(end_value, date_only=not _has_datetime(row, "기간"))
            if end_datetime and start_datetime:
                minutes = round((end_datetime - start_datetime).total_seconds() / 60)
                if 1 <= minutes <= 1440:
                    duration = minutes
            if duration is None and not end_value:
                duration = 30
        attachments = _json_list(row.get("파일"))
        completed = status in {"완료", "취소"}
        todo = {
            "id": _notion_id(url, "todo"),
            "title": title,
            "kind": "schedule" if kind == "일정" else "task",
            "date": item_date,
            "startTime": start_time,
            "durationMin": duration,
            "done": completed,
            "important": kind == "높음" or status == "핀",
            "memo": str(row.get("MEMO") or ""),
            "tagIds": linked_tags,
            "primaryTagId": linked_tags[0] if linked_tags else None,
            "source": "notion",
            "externalId": url,
            "notionKind": kind,
            "notionStatus": status,
            "notionEnd": end_value,
            "notionProjectUrls": relation_urls,
            "notionAttachments": attachments,
            "createdAt": stamp,
            "updatedAt": stamp,
        }
        if completed:
            todo["completedAt"] = stamp
        if _upsert_external(result.setdefault("todos", []), todo):
            todo_count += 1
        else:
            preserved_existing["todos"] += 1
    report["imported"].update({"todos": todo_count, "diaries": diary_count, "routineLogs": routine_count})

    diary_source_rows = 0
    for row in _active_rows(snapshot, "diaries", snapshot.get("diaries", [])):
        match = _row_matches_year(row, "날짜시간", year, basis)
        if not match:
            continue
        diary_source_rows += 1
        item_date, _, _ = match
        title = str(row.get("제목") or "").strip()
        page_text = _diary_text(title, "", _page_content(snapshot, row["url"]))
        if re.search(r"(?:주차|weekly diary)", title, flags=re.IGNORECASE):
            week_date = date.fromisoformat(item_date)
            iso_week = f"{week_date.isocalendar().year}-W{week_date.isocalendar().week:02d}"
            weekly_notes = result.setdefault("weeklyNotes", {})
            if iso_week not in weekly_notes:
                weekly_notes[iso_week] = {"text": page_text, "updatedAt": stamp}
            else:
                preserved_existing["weeklyNotes"] += 1
        else:
            if _add_diary(result, item_date, _notion_id(row["url"], "diary"), page_text, stamp):
                diary_count += 1
            else:
                preserved_existing["diaries"] += 1
    report["imported"]["diaries"] = diary_count

    health_count = {"meals": 0, "workouts": 0, "inbody": 0, "healthWeeks": 0, "diaries": 0}
    health_kinds: dict[str, int] = {}
    for row in _active_rows(snapshot, "health", snapshot.get("health", [])):
        match = _row_matches_year(row, "날짜", year, basis)
        if not match:
            continue
        item_date, record_time, _ = match
        url = row["url"]
        kind = str(row.get("기록종류") or "")
        health_kinds[kind or "(없음)"] = health_kinds.get(kind or "(없음)", 0) + 1
        title = _notion_title(str(row.get("이름") or kind or ""))
        content = str(row.get("내용") or "")
        comment = str(row.get("코멘트") or "")
        categories = [str(value) for value in _json_list(row.get("구분"))]
        attachments = _json_list(row.get("첨부"))
        common = {
            "id": _notion_id(url, {"식단": "meal", "운동": "wo", "인바디": "ib"}.get(kind, "health")),
            "date": item_date,
            "time": record_time,
            "title": title,
            "content": content,
            "comment": comment,
            "photos": [],
            "source": "notion",
            "externalId": url,
            "notionRecordKind": kind,
            "notionCategories": categories,
            "notionAttachments": attachments,
            "createdAt": stamp,
            "updatedAt": stamp,
        }
        if kind == "식단":
            meal_type = next((value for value in categories if value in MEAL_TYPES), "간식")
            if _upsert_external(result.setdefault("meals", []), {**common, "mealType": meal_type, "kcal": _to_kcal(row.get("칼로리"))}):
                health_count["meals"] += 1
            else:
                preserved_existing["meals"] += 1
        elif kind == "운동":
            status = "스킵" if any(value in {"운동스킵", "운동건너뜀"} for value in categories) else "완료" if "운동완료" in categories else "예정"
            workout_kind = "와드" if "와드" in title or "와드" in content else "농구" if "농구" in title or "농구" in content else "기타"
            if _upsert_external(result.setdefault("workouts", []), {**common, "status": status, "workoutKind": workout_kind}):
                health_count["workouts"] += 1
            else:
                preserved_existing["workouts"] += 1
        elif kind == "인바디":
            metrics = _metrics(content + "\n" + comment)
            if _upsert_external(result.setdefault("inbody", []), {**common, "metrics": metrics or None}):
                health_count["inbody"] += 1
            else:
                preserved_existing["inbody"] += 1
        elif kind == "주간브리핑":
            week_date = date.fromisoformat(item_date)
            iso_week = f"{week_date.isocalendar().year}-W{week_date.isocalendar().week:02d}"
            existing = result.setdefault("healthWeeks", {}).get(iso_week)
            if existing:
                preserved_existing["healthWeeks"] += 1
            else:
                result["healthWeeks"][iso_week] = {"summary": content or title, "comment": comment, "updatedAt": stamp}
                health_count["healthWeeks"] += 1
        elif kind == "메모":
            if _add_diary(result, item_date, _notion_id(url, "diary"), _diary_text(title, comment, content), stamp):
                health_count["diaries"] += 1
            else:
                preserved_existing["diaries"] += 1
    report["imported"].update(health_count)
    report["imported"]["diaries"] += diary_count
    report["sourceRows"] = {
        "projects": len(project_rows),
        "todos": sum(todo_kinds.values()),
        "todoKinds": todo_kinds,
        "diaryDatabase": diary_source_rows,
        "health": sum(health_kinds.values()),
        "healthKinds": health_kinds,
    }
    preserved_existing["tags"] = len(project_rows) - new_tag_count
    report["preservedExisting"] = preserved_existing
    report["unresolvedProjectRelationCount"] = len(unresolved_project_urls)
    return {"state": result, "report": report}
