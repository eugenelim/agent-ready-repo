
"""Command-line entry point."""

import argparse
import json

from fetcher.client import Client
from fetcher.config import load_config


def main(argv=None):
    parser = argparse.ArgumentParser()
    parser.add_argument("config")
    args = parser.parse_args(argv)
    client = Client(load_config(args.config))
    print(json.dumps({"timeout": client.timeout, "base_url": client.base_url}))
    return 0
