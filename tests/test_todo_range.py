import unittest
from datetime import date

from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from backend import database, state_store


class TodoRangeTests(unittest.TestCase):
    def test_range_overlap_and_global_search(self):
        engine = create_engine("sqlite:///:memory:")
        database.Base.metadata.create_all(engine)
        with Session(engine) as session:
            session.add_all([
                database.Todo(id="overlap", title="여러 날 일정", date=date(2026, 11, 29), memo="", source_metadata={"endDate": "2026-12-03"}),
                database.Todo(id="inside", title="12월 할 일", date=date(2026, 12, 15), memo="테스트 메모"),
                database.Todo(id="old", title="이전 할 일", date=date(2026, 1, 1), memo="오래된 메모"),
                database.Todo(id="undated", title="날짜 없는 할 일", date=None, memo="오래된 메모"),
                database.Todo(id="deleted", title="삭제 할 일", date=date(2026, 12, 1), memo="", deleted_at=1),
            ])
            session.commit()
            rows = state_store.load_todos(session, date(2026, 12, 1), date(2026, 12, 31))
            self.assertEqual({row["id"] for row in rows}, {"overlap", "inside"})
            rows = state_store.load_todos(session, query="오래된 메모")
            self.assertEqual({row["id"] for row in rows}, {"old", "undated"})
            rows = state_store.load_todos(session, recent=2)
            self.assertEqual(len(rows), 2)
            self.assertNotIn("deleted", {row["id"] for row in rows})
            self.assertGreaterEqual(rows[0]["updatedAt"], rows[1]["updatedAt"])


if __name__ == "__main__":
    unittest.main()
