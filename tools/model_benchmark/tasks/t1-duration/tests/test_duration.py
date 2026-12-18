
import unittest

from timing.duration import parse_duration


class DurationTest(unittest.TestCase):
    def test_hours_minutes(self):
        self.assertEqual(parse_duration("1h30m"), 5400)

    def test_seconds(self):
        self.assertEqual(parse_duration("45s"), 45)

    def test_hours_seconds(self):
        self.assertEqual(parse_duration("2h5s"), 7205)

    def test_minutes(self):
        self.assertEqual(parse_duration("90m"), 5400)

    def test_empty_raises(self):
        with self.assertRaises(ValueError):
            parse_duration("")

    def test_garbage_raises(self):
        with self.assertRaises(ValueError):
            parse_duration("5x")

    def test_wrong_order_raises(self):
        with self.assertRaises(ValueError):
            parse_duration("5m1h")
