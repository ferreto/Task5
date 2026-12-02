import logging
import os
import tempfile
import threading
import unittest
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from address_entry import AddressScenarioOptions, run_address_scenario
from browser import launch_persistent

BASE_DIR = Path(__file__).resolve().parents[1]
EXTENSION_DIR = BASE_DIR / "extensions" / "qwfv-integration-chrome-extension-1.0.0"


@unittest.skipUnless(
    os.environ.get("QWFV_RUN_BROWSER_TESTS") == "1",
    "set QWFV_RUN_BROWSER_TESTS=1 to run the live QWFV extension smoke test",
)
class QwfvExtensionSmokeTests(unittest.TestCase):
    def test_framersheim_street_suggestion(self):
        from playwright.sync_api import sync_playwright

        site = Path(tempfile.mkdtemp(prefix="qwfv-smoke-site-"))
        profile = Path(tempfile.mkdtemp(prefix="qwfv-smoke-profile-"))
        (site / "index.html").write_text(
            """<!doctype html>
<html lang="de"><head><meta charset="utf-8"><title>QWFV smoke</title></head>
<body><form class="form form-shipping-address">
<select name="country_id"><option value="DE">Deutschland</option></select>
<input type="text" name="postcode">
<input type="text" name="city">
<input type="text" name="street[0]">
</form></body></html>""",
            encoding="utf-8",
        )
        server = ThreadingHTTPServer(
            ("127.0.0.1", 8768),
            partial(SimpleHTTPRequestHandler, directory=str(site)),
        )
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        logger = logging.getLogger("qwfv-smoke")
        options = AddressScenarioOptions(
            city_pause_min_ms=500,
            city_pause_max_ms=700,
            street_pause_min_ms=500,
            street_pause_max_ms=700,
            autofill_timeout_ms=3000,
            suggestion_timeout_ms=2500,
            type_delay_ms=90,
            form_timeout_ms=20000,
        )
        try:
            with sync_playwright() as playwright:
                context, _ = launch_persistent(
                    playwright,
                    profile,
                    EXTENSION_DIR,
                    {"width": 1280, "height": 800},
                    timeout_ms=20000,
                )
                try:
                    page = context.new_page()
                    page.goto("http://127.0.0.1:8768/", wait_until="domcontentloaded")
                    page.wait_for_timeout(1000)
                    result = run_address_scenario(
                        page,
                        {
                            "postcode": "55234",
                            "city": "Framersheim",
                            "street": "Bahnhofstraße",
                            "house_no": "101",
                        },
                        options,
                        logger,
                    )
                finally:
                    context.close()
        finally:
            server.shutdown()
        self.assertEqual(result["city_value"], "Framersheim")
        self.assertTrue(result["city_suggested"])
        self.assertTrue(result["street_suggested"])
        self.assertTrue(result["compliant"])
        self.assertEqual(result["compliance_errors"], [])
        self.assertIn("Bahnhofstr", result["street_value"])
        self.assertIn("101", result["house_no_value"])


if __name__ == "__main__":
    unittest.main()
