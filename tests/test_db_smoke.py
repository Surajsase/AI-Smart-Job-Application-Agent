import os
import unittest

from database import db


class DbSmokeTests(unittest.TestCase):
    @unittest.skipIf(not os.getenv("MYSQL_HOST"), "MYSQL not configured for CI")
    def test_health_queries(self):
        db.init_db()
        out = db.get_source_health()
        self.assertIsInstance(out, list)


if __name__ == "__main__":
    unittest.main()
