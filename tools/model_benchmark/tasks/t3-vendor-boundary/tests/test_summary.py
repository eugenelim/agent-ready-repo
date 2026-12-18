
import unittest

from app.summary import summary


class SummaryTest(unittest.TestCase):
    def test_short_unchanged(self):
        self.assertEqual(summary("short text"), "short text")

    def test_exactly_forty(self):
        text = "x" * 40
        self.assertEqual(summary(text), text)

    def test_word_boundary(self):
        text = "The quick brown fox jumps over the lazy dog again and again"
        result = summary(text)
        self.assertTrue(result.endswith("..."))
        self.assertLessEqual(len(result), 40)
        self.assertTrue(text.startswith(result[:-3]))
        self.assertEqual(text[len(result) - 3], " ")
        self.assertEqual(result, "The quick brown fox jumps over the...")
