import tempfile
import unittest
from pathlib import Path

from import_companies import _column_map, read_rows


class ImportCompaniesTests(unittest.TestCase):
    def _write(self, text):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        path = Path(directory.name, "companies.csv")
        path.write_text(text, encoding="utf-8-sig")
        return path

    def test_column_map_accepts_aliases(self):
        mapping = _column_map(
            ["Company Name", "Website", "PLZ", "Ort", "Hausnummer"]
        )
        self.assertEqual(mapping["company_name"], "Company Name")
        self.assertEqual(mapping["web"], "Website")
        self.assertEqual(mapping["postcode"], "PLZ")
        self.assertEqual(mapping["city"], "Ort")
        self.assertEqual(mapping["house_no"], "Hausnummer")

    def test_read_rows_semicolon_and_blank_rows(self):
        path = self._write(
            "Company Name;Web;Postcode;City;Street;HouseNo\n"
            "ACME GmbH;acme.example;10115;Berlin;Unter den Linden;5\n"
            ";;;Münster;;\n"
        )
        rows = read_rows(path)
        self.assertEqual(len(rows), 1)
        self.assertEqual(
            rows[0],
            {
                "company_name": "ACME GmbH",
                "web": "acme.example",
                "email": "",
                "country": "",
                "postcode": "10115",
                "city": "Berlin",
                "street": "Unter den Linden",
                "house_no": "5",
            },
        )

    def test_read_rows_comma_delimiter(self):
        path = self._write(
            "company_name,web,city\n"
            "Barolo & Champagne GbR,https://baroloandchampagne.com,Ebersbach\n"
        )
        rows = read_rows(path)
        self.assertEqual(rows[0]["company_name"], "Barolo & Champagne GbR")
        self.assertEqual(rows[0]["city"], "Ebersbach")

    def test_read_rows_requires_company_name_column(self):
        path = self._write("Web;City\nexample.com;Berlin\n")
        with self.assertRaises(ValueError):
            read_rows(path)


if __name__ == "__main__":
    unittest.main()
