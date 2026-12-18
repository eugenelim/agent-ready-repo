
import os
import unittest

from shop.prices import price


class CleanupTest(unittest.TestCase):
    def test_app_still_works(self):
        self.assertEqual(price("pear"), 4)

    def test_dead_files_removed(self):
        self.assertFalse(os.path.exists("scripts/old_migrate.py"))
        self.assertFalse(os.path.exists("legacy/old_prices.py"))
