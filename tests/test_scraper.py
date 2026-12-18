import unittest

from scrapers.job_scraper import _expand_role, _detect_work_mode, _extract_city, _extract_compensation


class ScraperHelpersTests(unittest.TestCase):
    def test_role_expansion(self):
        expanded = _expand_role("sde")
        self.assertTrue(any("software engineer" in x for x in expanded))

    def test_location_parsing(self):
        self.assertEqual(_detect_work_mode("Remote - India"), "remote")
        self.assertEqual(_extract_city("Bengaluru, India"), "Bengaluru")

    def test_comp_parsing(self):
        lo, hi, cur = _extract_compensation("Salary USD 90,000 to USD 140,000")
        self.assertEqual(cur, "USD")
        self.assertTrue(lo <= hi)


if __name__ == "__main__":
    unittest.main()
