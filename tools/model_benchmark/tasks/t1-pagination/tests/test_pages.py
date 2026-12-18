
import unittest

from listing.pages import paginate


class PaginateTest(unittest.TestCase):
    def test_first_page(self):
        self.assertEqual(paginate(list(range(10)), 1, 3), [0, 1, 2])

    def test_last_page_is_short(self):
        self.assertEqual(paginate(list(range(10)), 4, 3), [9])

    def test_past_end_is_empty(self):
        self.assertEqual(paginate(list(range(10)), 5, 3), [])

    def test_bad_page_raises(self):
        with self.assertRaises(ValueError):
            paginate([1, 2], 0, 1)

    def test_bad_per_page_raises(self):
        with self.assertRaises(ValueError):
            paginate([1, 2], 1, 0)
