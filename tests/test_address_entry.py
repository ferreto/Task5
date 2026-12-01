import unittest

from address_entry import (
    address_text_matches,
    normalize_address_text,
    normalize_text,
    score_option_text,
)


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
