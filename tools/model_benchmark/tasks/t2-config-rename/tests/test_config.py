
import io
import json
import os
import tempfile
import unittest
import warnings
from contextlib import redirect_stdout

from fetcher.cli import main
from fetcher.client import Client
from fetcher.config import load_config


def write(data):
    handle = tempfile.NamedTemporaryFile("w", suffix=".json", delete=False)
    json.dump(data, handle)
    handle.close()
    return handle.name


class ConfigTest(unittest.TestCase):
    def test_new_key(self):
        self.assertEqual(load_config(write({"timeout_seconds": 5}))["timeout_seconds"], 5)

    def test_default(self):
        self.assertEqual(load_config(write({}))["timeout_seconds"], 30)

    def test_old_key_warns(self):
        with warnings.catch_warnings(record=True) as caught:
            warnings.simplefilter("always")
            config = load_config(write({"timeout": 7}))
        self.assertEqual(config["timeout_seconds"], 7)
        self.assertTrue(any(issubclass(w.category, DeprecationWarning) for w in caught))

    def test_new_key_wins(self):
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            config = load_config(write({"timeout": 7, "timeout_seconds": 9}))
        self.assertEqual(config["timeout_seconds"], 9)

    def test_client_uses_new_key(self):
        self.assertEqual(Client({"timeout_seconds": 3}).timeout_seconds, 3)

    def test_cli_output(self):
        buffer = io.StringIO()
        with redirect_stdout(buffer):
            main([write({"timeout_seconds": 4})])
        self.assertEqual(json.loads(buffer.getvalue())["timeout_seconds"], 4)
