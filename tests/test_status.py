import unittest

from company_status import CompanyStatus, is_ok, label


class CompanyStatusTests(unittest.TestCase):
    def test_qwfv_not_confirmed_status(self):
        self.assertEqual(int(CompanyStatus.QWFV_NOT_CONFIRMED), 6)
        self.assertEqual(CompanyStatus.QWFV_NOT_CONFIRMED.label, "qwfv_not_confirmed")
        self.assertEqual(label(6), "qwfv_not_confirmed")
        self.assertFalse(is_ok(CompanyStatus.QWFV_NOT_CONFIRMED))

    def test_unsupported_platform_status(self):
        self.assertEqual(int(CompanyStatus.UNSUPPORTED_PLATFORM), 7)
        self.assertEqual(
            CompanyStatus.UNSUPPORTED_PLATFORM.label, "unsupported_platform"
        )
        self.assertEqual(label(7), "unsupported_platform")
        self.assertFalse(is_ok(CompanyStatus.UNSUPPORTED_PLATFORM))


if __name__ == "__main__":
    unittest.main()
