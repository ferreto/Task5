import os
import unittest
from unittest.mock import patch

import db


class FakeCursor:
    def __init__(self):
        self.query = None
        self.params = None

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, traceback):
        return False

    def execute(self, query, params):
        self.query = query
        self.params = params

    def fetchall(self):
        return []


class FakeConnection:
    def __init__(self):
        self.last_cursor = FakeCursor()

    def cursor(self):
        return self.last_cursor


class DatabaseSelectionTests(unittest.TestCase):
    def test_default_selection_skips_non_ok_statuses(self):
        connection = FakeConnection()
        db.select_companies_without_video(connection)
        self.assertIn("COALESCE(c.status, 0) = 0", connection.last_cursor.query)

    def test_retry_failed_removes_status_filter(self):
        connection = FakeConnection()
        db.select_companies_without_video(connection, retry_failed=True)
        self.assertNotIn("COALESCE(c.status, 0) = 0", connection.last_cursor.query)

    def test_default_selection_skips_existing_videos(self):
        connection = FakeConnection()
        db.select_companies_without_video(connection)
        self.assertIn("v.company_name IS NULL", connection.last_cursor.query)

    def test_replace_video_removes_video_filter_for_one_company(self):
        connection = FakeConnection()
        db.select_companies_without_video(
            connection, company="Example", replace_video=True
        )
        self.assertNotIn("v.company_name IS NULL", connection.last_cursor.query)
        self.assertIn("c.company_name = %s", connection.last_cursor.query)

    def test_replace_video_requires_company(self):
        with self.assertRaises(ValueError):
            db.select_companies_without_video(FakeConnection(), replace_video=True)


class DatabaseConfigTests(unittest.TestCase):
    def test_password_is_required(self):
        with patch.dict(os.environ, {}, clear=True):
            with self.assertRaises(RuntimeError):
                db.db_config()

    def test_defaults_match_compose(self):
        with patch.dict(os.environ, {"DB_PASSWORD": "secret"}, clear=True):
            config = db.db_config()
        self.assertEqual(config["host"], "127.0.0.1")
        self.assertEqual(config["port"], "55433")
        self.assertEqual(config["password"], "secret")


if __name__ == "__main__":
    unittest.main()
