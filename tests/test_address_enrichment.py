import unittest

from address_enrichment import merge_extracted_address, missing_address_fields


class AddressEnrichmentTests(unittest.TestCase):
    def test_missing_address_fields_reports_only_empty_columns(self):
        row = {"postcode": "10115", "city": "", "street": "Unter den Linden", "house_no": None}
        self.assertEqual(missing_address_fields(row), ["city", "house_no"])

    def test_merge_keeps_non_empty_values_and_fills_missing(self):
        existing = {
            "postcode": "10115",
            "city": "Berlin",
            "street": "",
            "house_no": None,
        }
        extracted = {
            "postcode": "99999",
            "city": "Hamburg",
            "street": "Unter den Linden",
            "house_no": "5",
            "country": "Deutschland",
        }
        merged = merge_extracted_address(existing, extracted)
        self.assertEqual(
            merged,
            {
                "postcode": "10115",
                "city": "Berlin",
                "street": "Unter den Linden",
                "house_no": "5",
            },
        )

    def test_merge_handles_non_dict_extraction(self):
        merged = merge_extracted_address(
            {"postcode": "", "city": "", "street": "", "house_no": ""}, None
        )
        self.assertEqual(merged, {"postcode": "", "city": "", "street": "", "house_no": ""})


if __name__ == "__main__":
    unittest.main()
