from __future__ import annotations

import unittest

from backend.notion_import import merge_notion_snapshot
from scripts.migrate_planner_json import preflight


class NotionImportTests(unittest.TestCase):
    def setUp(self) -> None:
        self.project_url = "https://app.notion.com/p/11111111111141118111111111111111"
        self.todo_url = "https://app.notion.com/p/22222222222242228222222222222222"
        self.memo_url = "https://app.notion.com/p/33333333333343338333333333333333"
        self.routine_url = "https://app.notion.com/p/44444444444444448444444444444444"
        self.inactive_url = "https://app.notion.com/p/55555555555545558555555555555555"
        self.meal_url = "https://app.notion.com/p/66666666666646668666666666666666"
        self.snapshot = {
            "year": 2026,
            "yearBasis": "date",
            "fetchedAt": "2026-12-03T12:00:00+09:00",
            "activePageUrls": {
                "projects": [self.project_url],
                "todos": [self.todo_url, self.memo_url, self.routine_url],
                "diaries": [self.memo_url],
                "health": [self.meal_url],
            },
            "projects": [{"url": self.project_url, "프로젝트": "가족", "상태": "진행중"}],
            "todos": [
                {
                    "url": self.todo_url,
                    "할 일": "병원 방문",
                    "구분": "일정",
                    "상태": "완료",
                    "MEMO": "예약 확인",
                    "프로젝트 DB": f'["{self.project_url}"]',
                    "date:기간:start": "2026-10-31T01:00:00.000Z",
                    "date:기간:end": "2026-10-31T02:30:00.000Z",
                    "date:기간:is_datetime": 1,
                },
                {
                    "url": self.memo_url,
                    "할 일": "오늘의 생각",
                    "구분": "생각/메모",
                    "상태": "완료",
                    "MEMO": "속성 메모",
                    "date:기간:start": "2026-01-19",
                    "date:기간:is_datetime": 0,
                },
                {
                    "url": self.routine_url,
                    "할 일": "데일리 루틴 2026-09-23",
                    "구분": "루틴",
                    "상태": "완료",
                    "date:기간:start": "2026-09-23",
                    "date:기간:is_datetime": 0,
                },
                {
                    "url": self.inactive_url,
                    "할 일": "휴지통 페이지",
                    "구분": "할일",
                    "상태": "시작 전",
                    "date:기간:start": "2026-06-01",
                    "date:기간:is_datetime": 0,
                },
            ],
            "diaries": [],
            "health": [
                {
                    "url": self.meal_url,
                    "이름": "아침식단",
                    "기록종류": "식단",
                    "구분": '["아침"]',
                    "내용": "밥과 국",
                    "코멘트": "",
                    "칼로리": 520,
                    "date:날짜:start": "2026-01-01T15:00:00.000Z",
                    "date:날짜:is_datetime": 1,
                }
            ],
            "pageContents": {
                self.memo_url: "## 기록\n\n마음에 남은 내용",
                self.routine_url: "- [x] 약 먹기\n- [ ] 비타민 1회차\n- [x] 비타민 2회차",
            },
        }
        self.state = {
            "schemaVersion": 3,
            "events": [],
            "todos": [],
            "tags": [],
            "routines": [],
            "routineLogs": {},
            "diaries": {},
            "weeklyNotes": {},
            "meals": [],
            "workouts": [],
            "inbody": [],
            "healthWeeks": {},
            "prefs": {"theme": "laze", "view": "daily", "todoView": "list", "date": "2026-12-03"},
        }

    def test_memo_becomes_diary_and_inactive_page_is_excluded(self) -> None:
        merged = merge_notion_snapshot(self.state, self.snapshot)
        state = merged["state"]

        self.assertEqual([row["externalId"] for row in state["todos"]], [self.todo_url])
        self.assertEqual(state["diaries"]["2026-01-19"][0]["id"], "diary_notion_33333333333343338333333333333333")
        self.assertIn("# 오늘의 생각", state["diaries"]["2026-01-19"][0]["text"])
        self.assertIn("마음에 남은 내용", state["diaries"]["2026-01-19"][0]["text"])
        self.assertEqual(merged["report"]["imported"]["diaries"], 1)

    def test_kst_datetime_duration_and_meal_type_are_mapped(self) -> None:
        state = merge_notion_snapshot(self.state, self.snapshot)["state"]
        todo = state["todos"][0]
        meal = state["meals"][0]

        self.assertEqual(todo["kind"], "schedule")
        self.assertEqual(todo["notionKind"], "일정")
        self.assertEqual((todo["date"], todo["startTime"], todo["durationMin"]), ("2026-10-31", "10:00", 90))
        self.assertTrue(todo["done"])
        self.assertEqual(todo["tagIds"], [state["tags"][0]["id"]])
        self.assertEqual((meal["date"], meal["time"], meal["mealType"], meal["kcal"]), ("2026-01-02", "00:00", "아침", 520))

    def test_routine_checkboxes_and_reimport_preserve_existing_rows(self) -> None:
        first = merge_notion_snapshot(self.state, self.snapshot)
        state = first["state"]
        logs = state["routineLogs"]["2026-09-23"]
        self.assertEqual(logs, {"routine_notion_" + __import__("hashlib").sha1("약 먹기".encode()).hexdigest()[:12]: True, "routine_notion_" + __import__("hashlib").sha1("비타민".encode()).hexdigest()[:12]: False})

        second = merge_notion_snapshot(state, self.snapshot)
        self.assertEqual(len(second["state"]["todos"]), 1)
        self.assertEqual(len(second["state"]["meals"]), 1)
        self.assertEqual(len(second["state"]["diaries"]["2026-01-19"]), 1)
        self.assertEqual(second["report"]["imported"]["todos"], 0)
        self.assertEqual(second["report"]["preservedExisting"]["routineLogs"], 2)

    def test_merged_snapshot_passes_database_preflight(self) -> None:
        state = merge_notion_snapshot(self.state, self.snapshot)["state"]
        counts = preflight(state)
        self.assertEqual(counts["todos"], 1)
        self.assertEqual(counts["meals"], 1)
        self.assertEqual(counts["routine_logs"], 2)


if __name__ == "__main__":
    unittest.main()
