import io
import logging
import tempfile
import unittest
from contextlib import redirect_stderr
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

from address_entry import AddressEntryError
from company_status import CompanyStatus
from capture_address_video import (
    BASE_DIR,
    clean_profile_dir,
    display_path,
    empty_result,
    ensure_qwfv_attachment,
    parse_args,
    process_company,
    qwfv_attached,
    summarize,
    wait_for_qwfv_attachment,
)


class FakeLocator:
    def __init__(self, qautocomplete="on", error=None):
        self.qautocomplete = qautocomplete
        self.error = error

    def get_attribute(self, name):
        if self.error is not None:
            raise self.error
        if name != "qautocomplete":
            return None
        return self.qautocomplete


class FakeForm:
    def __init__(self, qautocomplete="on", error=None):
        self.postcode = FakeLocator(qautocomplete, error)
        self.city = FakeLocator(qautocomplete, error)
        self.street = FakeLocator(qautocomplete, error)


class FakePage:
    def __init__(self):
        self.reload_calls = []
        self.wait_calls = []

    def reload(self, **kwargs):
        self.reload_calls.append(kwargs)

    def wait_for_timeout(self, timeout):
        self.wait_calls.append(timeout)


class QwfvAttachmentTests(unittest.TestCase):
    def test_qwfv_attached_requires_all_form_fields(self):
        self.assertTrue(qwfv_attached(FakeForm("on")))
        self.assertFalse(qwfv_attached(FakeForm("")))
        self.assertFalse(qwfv_attached(FakeForm(error=RuntimeError("detached"))))

    def test_wait_for_qwfv_attachment_returns_ready_form_without_waiting(self):
        page = FakePage()
        form = FakeForm("on")

        self.assertTrue(wait_for_qwfv_attachment(page, form, timeout_ms=0))
        self.assertEqual(page.wait_calls, [])

    def test_wait_for_qwfv_attachment_times_out(self):
        page = FakePage()

        self.assertFalse(
            wait_for_qwfv_attachment(page, FakeForm(""), timeout_ms=0)
        )
        self.assertEqual(page.wait_calls, [])

    def test_ensure_qwfv_attachment_returns_ready_form(self):
        page = FakePage()
        form = FakeForm("on")

        result = ensure_qwfv_attachment(
            page,
            form,
            {"id": 1},
            SimpleNamespace(navigation_timeout_ms=1000),
            Mock(),
        )

        self.assertIs(result, form)
        self.assertEqual(page.reload_calls, [])

    def test_ensure_qwfv_attachment_reloads_until_ready(self):
        page = FakePage()
        stale_form = FakeForm("")
        ready_form = FakeForm("on")
        checkout_options = SimpleNamespace(navigation_timeout_ms=1000)

        with patch(
            "capture_address_video.wait_for_qwfv_attachment",
            side_effect=[False, True],
        ), patch(
            "capture_address_video.cart_checkout.advance_to_address_form",
            return_value=ready_form,
        ) as advance:
            result = ensure_qwfv_attachment(
                page,
                stale_form,
                {"id": 1},
                checkout_options,
                Mock(),
            )

        self.assertIs(result, ready_form)
        self.assertEqual(len(page.reload_calls), 1)
        self.assertEqual(
            page.reload_calls[0],
            {"wait_until": "domcontentloaded", "timeout": 1000},
        )
        advance.assert_called_once()

    def test_ensure_qwfv_attachment_raises_after_reload_attempts(self):
        page = FakePage()
        checkout_options = SimpleNamespace(navigation_timeout_ms=1000)

        with patch(
            "capture_address_video.wait_for_qwfv_attachment",
            return_value=False,
        ), patch(
            "capture_address_video.cart_checkout.advance_to_address_form",
            return_value=FakeForm(""),
        ):
            with self.assertRaises(AddressEntryError):
                ensure_qwfv_attachment(
                    page,
                    FakeForm(""),
                    {"id": 1},
                    checkout_options,
                    Mock(),
                    attempts=2,
                )

        self.assertEqual(len(page.reload_calls), 2)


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
            {"status": "unsupported_platform"},
            {"status": "error"},
        ]
        self.assertEqual(
            summarize(results),
            {
                "total": 6,
                "success": 1,
                "address_incomplete": 1,
                "no_website": 1,
                "qwfv_not_confirmed": 1,
                "unsupported_platform": 1,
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


class UnsupportedPlatformTests(unittest.TestCase):
    def run_process(self, error):
        row = {"id": 2, "company_name": "Shop GbR", "web": "https://shop.example"}
        conn = Mock()
        logger = logging.getLogger("test-unsupported-platform")
        args = SimpleNamespace(
            video_dir=tempfile.mkdtemp(), width=1280, height=720, server="http://x"
        )
        with patch("capture_address_video.browser.new_page", return_value=Mock()), patch(
            "capture_address_video.cart_checkout.reach_checkout", side_effect=error
        ), patch("capture_address_video.mark_db_status", return_value=7) as mark, patch(
            "capture_address_video.UploadVideo"
        ) as upload, patch(
            "capture_address_video.browser.start_screencast"
        ) as start:
            result = process_company(
                Mock(), conn, row, Mock(address={}), args, Mock(), Mock(), "ext", logger
            )
        return result, mark, upload, start

    def test_non_magento_shop_is_skipped_with_own_status(self):
        from cart_checkout import UnsupportedPlatformError

        result, mark, upload, start = self.run_process(
            UnsupportedPlatformError("shopware", ["window.shopwareAnalytics"])
        )
        self.assertEqual(result["status"], "unsupported_platform")
        self.assertEqual(result["platform"], "shopware")
        self.assertEqual(result["platform_markers"], ["window.shopwareAnalytics"])
        self.assertEqual(result["db_status"], 7)
        self.assertEqual(result["stage"], "checkout")
        self.assertIn("Magento", result["error"])
        mark.assert_called_once()
        self.assertEqual(mark.call_args.args[2], CompanyStatus.UNSUPPORTED_PLATFORM)
        start.assert_not_called()
        upload.assert_not_called()

    def test_ordinary_checkout_error_is_not_unsupported_platform(self):
        from cart_checkout import CheckoutError

        result, mark, _, _ = self.run_process(CheckoutError("form not found"))
        self.assertEqual(result["status"], "checkout_failed")
        self.assertEqual(mark.call_args.args[2], CompanyStatus.ERROR)


class CaptureArgsTests(unittest.TestCase):
    def test_replace_video_requires_company(self):
        with redirect_stderr(io.StringIO()):
            with self.assertRaises(SystemExit):
                parse_args(["--replace-video"])

    def test_replace_video_accepts_company(self):
        args = parse_args(["--replace-video", "--company", "Example"])
        self.assertTrue(args.replace_video)
        self.assertEqual(args.company, "Example")


if __name__ == "__main__":
    unittest.main()
