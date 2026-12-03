import unittest
from unittest.mock import Mock

from address_entry import (
    address_text_matches,
    clear_input,
    mouse_click_handle,
    mouse_click_locator,
    normalize_address_text,
    normalize_text,
    score_option_text,
    scroll_into_view,
)


class FakeLocator:
    def __init__(self):
        self.evaluate_calls = []
        self.click_calls = []
        self.focus_calls = 0
        self.press_calls = []

    def evaluate(self, script):
        self.evaluate_calls.append(script)

    def click(self, **kwargs):
        self.click_calls.append(kwargs)

    def focus(self):
        self.focus_calls += 1

    def press(self, key):
        self.press_calls.append(key)

    def scroll_into_view_if_needed(self, **kwargs):
        raise AssertionError("centered scroll should not fall back")


class FakeHandle(FakeLocator):
    pass


class AddressInteractionTests(unittest.TestCase):
    def test_scroll_into_view_always_centers(self):
        page = Mock()
        locator = FakeLocator()

        scroll_into_view(page, locator)

        self.assertIn("block: 'center'", locator.evaluate_calls[0])
        page.wait_for_timeout.assert_called_once_with(150)

    def test_mouse_click_locator_uses_playwright_click(self):
        page = Mock()
        locator = FakeLocator()

        mouse_click_locator(page, locator)

        self.assertEqual(locator.click_calls[0]["steps"], 10)
        self.assertEqual(locator.click_calls[0]["scroll"], "none")
        page.mouse.click.assert_not_called()

    def test_mouse_click_handle_uses_playwright_click(self):
        page = Mock()
        handle = FakeHandle()

        mouse_click_handle(page, handle)

        self.assertEqual(handle.click_calls[0]["steps"], 10)
        self.assertEqual(handle.click_calls[0]["scroll"], "none")
        page.mouse.click.assert_not_called()

    def test_clear_input_clicks_once(self):
        page = Mock()
        locator = FakeLocator()

        clear_input(page, locator)

        self.assertEqual(len(locator.click_calls), 1)
        self.assertEqual(locator.press_calls, [])
        page.keyboard.press.assert_any_call("ControlOrMeta+A")
        page.keyboard.press.assert_any_call("Backspace")
        self.assertEqual(page.keyboard.press.call_count, 2)
        page.wait_for_timeout.assert_any_call(100)

    def test_clear_input_without_click_only_focuses(self):
        page = Mock()
        locator = FakeLocator()

        clear_input(page, locator, click=False)

        self.assertEqual(locator.click_calls, [])
        self.assertEqual(locator.focus_calls, 1)
        self.assertEqual(locator.press_calls, [])
        page.keyboard.press.assert_any_call("ControlOrMeta+A")
        page.keyboard.press.assert_any_call("Backspace")
        self.assertEqual(page.keyboard.press.call_count, 2)
        page.wait_for_timeout.assert_called_once_with(100)


class AddressNormalizationTests(unittest.TestCase):
    def test_normalize_text_collapses_whitespace_and_case(self):
        self.assertEqual(normalize_text("  Unter   den\tLinden "), "unter den linden")

    def test_street_abbreviation_is_equivalent_to_strasse(self):
        self.assertEqual(
            normalize_address_text("Bahnhofstr."),
            normalize_address_text("Bahnhofstraße"),
        )
        self.assertEqual(
            normalize_address_text("Bahnhofstrasse"),
            normalize_address_text("Bahnhofstraße"),
        )

    def test_address_text_matches_suggestion_with_house_number(self):
        self.assertTrue(address_text_matches("Bahnhofstr. 101", "Bahnhofstraße"))
        self.assertTrue(address_text_matches("Unter den Linden 5", "Unter den Linden"))
        self.assertFalse(address_text_matches("Hauptstraße 4", "Bahnhofstraße"))

    def test_score_option_text_accepts_comma_separated_suggestion(self):
        self.assertEqual(
            score_option_text("Bahnhofstr., Framersheim", "Bahnhofstraße"), 100
        )
        self.assertEqual(
            score_option_text("Unter den Linden, Berlin", "Unter den Linden"), 100
        )

    def test_score_option_text_matches_city_with_postcode_prefix(self):
        self.assertEqual(score_option_text("55234 Framersheim", "Framersheim"), 75)

    def test_score_option_text_rejects_unrelated_option(self):
        self.assertEqual(
            score_option_text("U-Bhf Oranienburger Tor, Berlin", "Unter den Linden"),
            0,
        )


if __name__ == "__main__":
    unittest.main()
