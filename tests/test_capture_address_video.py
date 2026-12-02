import logging
import tempfile
import unittest
from pathlib import Path

from capture_address_video import (
    BASE_DIR,
    clean_profile_dir,
    display_path,
    empty_result,
    summarize,
)


class CaptureResultTests(unittest.TestCase):
    def test_display_path_is_relative_to_project(self):
        self.assertEqual(
            display_path(BASE_DIR / "videos" / "example.webm"),
            "videos/example.webm",
        )

    def test_display_path_keeps_external_absolute_path(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            path = Path(temp_dir) / "video.webm"
            self.assertEqual(display_path(path), str(path.resolve()))

    def test_summarize_counts_qwfv_failures_separately(self):
        results = [
            {"status": "success"},
            {"status": "address_incomplete"},
            {"status": "no_website"},
            {"status": "qwfv_not_confirmed"},
            {"status": "error"},
        ]
        self.assertEqual(
            summarize(results),
            {
                "total": 5,
                "success": 1,
                "address_incomplete": 1,
                "no_website": 1,
                "qwfv_not_confirmed": 1,
                "failed": 1,
            },
        )

    def test_empty_result_has_compliance_diagnostics(self):
        result = empty_result({"id": 7, "company_name": "Example"}, None)
        self.assertIn("compliant", result)
        self.assertIn("compliance_errors", result)
        self.assertIn("country_source", result)
        self.assertIsNone(result["compliant"])

    def test_clean_profile_dir_removes_existing_directory(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            profile = Path(temp_dir) / "profile"
            profile.mkdir()
            (profile / "state").write_text("x", encoding="utf-8")
            clean_profile_dir(profile, logging.getLogger("test"))
            self.assertFalse(profile.exists())


if __name__ == "__main__":
    unittest.main()
