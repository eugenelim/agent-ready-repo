
import unittest

from textkit.slug import slugify


class SlugTest(unittest.TestCase):
    def test_example(self):
        self.assertEqual(slugify("  Héllo,  World!! "), "hello-world")

    def test_accents(self):
        self.assertEqual(slugify("Crème Brûlée"), "creme-brulee")

    def test_digits_kept(self):
        self.assertEqual(slugify("Top 10 Tips"), "top-10-tips")

    def test_only_symbols(self):
        self.assertEqual(slugify("!!!"), "")

    def test_underscores_and_dashes(self):
        self.assertEqual(slugify("a__b--c"), "a-b-c")
