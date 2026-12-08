import copy
import unittest
from unittest.mock import patch

from fastapi import HTTPException

from backend import main


class TodoEndDateTests(unittest.TestCase):
    def setUp(self):
        self.state = {"todos": [{"id": "test", "title": "test", "date": "2027-01-09", "startTime": None, "durationMin": None, "important": False, "memo": "", "done": False}], "tags": []}

    def update(self, change):
        change(self.state)
        return copy.deepcopy(self.state)

    def test_all_day_and_multiday_time_are_retained(self):
        with patch.object(main, "update_state", side_effect=self.update):
            item = main.patch_item("test", {"endDate": "2027-01-10", "endTime": None})
            self.assertEqual(item["endDate"], "2027-01-10")
            item = main.patch_item("test", {"startTime": "19:00", "endDate": "2027-01-11", "endTime": "10:00"})
            self.assertEqual(item["endDate"], "2027-01-11")
            self.assertEqual(item["endTime"], "10:00")
            self.assertIsNone(item["durationMin"])

    def test_invalid_range_is_rejected(self):
        with patch.object(main, "update_state", side_effect=self.update):
            for changes in ({"endDate": "2027-01-08"}, {"startTime": "19:00", "endDate": "2027-01-09", "endTime": "18:00"}, {"startTime": "19:00", "endTime": None}):
                with self.subTest(changes=changes), self.assertRaises(HTTPException):
                    main.patch_item("test", changes)

    def test_create_ranges_and_validate_dates(self):
        with patch.object(main, "update_state", side_effect=self.update):
            all_day = main.create_todo({"title": "모임", "date": "2027-01-09", "endDate": "2027-01-10", "endTime": None})
            self.assertEqual(all_day["endDate"], "2027-01-10")
            self.assertIsNone(all_day["startTime"])
            timed = main.create_todo({"title": "모임", "date": "2027-01-09", "startTime": "19:00", "endDate": "2027-01-11", "endTime": "10:00"})
            self.assertEqual(timed["endTime"], "10:00")
            self.assertIsNone(timed["durationMin"])
            for changes in ({"endDate": "2027-01-08"}, {"startTime": "19:00", "endTime": "18:00"}, {"startTime": "19:00", "endTime": None}):
                with self.subTest(changes=changes), self.assertRaises(HTTPException):
                    main.create_todo({"title": "모임", "date": "2027-01-09", **changes})

