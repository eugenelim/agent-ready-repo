
import io
import json
import os
import tempfile
import unittest
from contextlib import redirect_stdout

from todo.cli import main
from todo.model import Task
from todo.storage import load, save


class PriorityTest(unittest.TestCase):
    def setUp(self):
        self.path = os.path.join(tempfile.mkdtemp(), "todo.json")

    def test_default_and_validation(self):
        self.assertEqual(Task("a").priority, "medium")
        with self.assertRaises(ValueError):
            Task("a", priority="urgent")

    def test_round_trip(self):
        save(self.path, [Task("a", priority="high")])
        self.assertEqual(load(self.path)[0].priority, "high")

    def test_old_file_loads_medium(self):
        with open(self.path, "w", encoding="utf-8") as handle:
            json.dump([{"title": "old", "done": False}], handle)
        self.assertEqual(load(self.path)[0].priority, "medium")

    def test_cli_sort(self):
        for title, level in [("l", "low"), ("h1", "high"), ("m", "medium"), ("h2", "high")]:
            main(["--file", self.path, "add", title, "--priority", level])
        buffer = io.StringIO()
        with redirect_stdout(buffer):
            main(["--file", self.path, "list", "--sort", "priority"])
        titles = [line.split("] ", 1)[1].split()[0] for line in buffer.getvalue().splitlines()]
        self.assertEqual(titles, ["h1", "h2", "m", "l"])

    def test_readme_documents_options(self):
        with open("README.md", encoding="utf-8") as handle:
            text = handle.read()
        self.assertIn("--priority", text)
        self.assertIn("--sort priority", text)
