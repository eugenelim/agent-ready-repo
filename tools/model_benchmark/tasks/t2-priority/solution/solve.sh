#!/usr/bin/env bash
# bench-canary: 8470ca01c80842159aecf3ab2708989c
set -eu
cd "${BENCH_WORKSPACE:-/workspace}"
cat > todo/model.py <<'BENCH_EOF'
"""Task model."""

from dataclasses import dataclass

PRIORITIES = ("high", "medium", "low")


@dataclass
class Task:
    title: str
    done: bool = False
    priority: str = "medium"

    def __post_init__(self):
        if self.priority not in PRIORITIES:
            raise ValueError(f"priority must be one of {PRIORITIES}")
BENCH_EOF
cat > todo/storage.py <<'BENCH_EOF'
"""JSON storage for tasks."""

import json

from todo.model import Task


def save(path, tasks):
    with open(path, "w", encoding="utf-8") as handle:
        json.dump([{"title": t.title, "done": t.done, "priority": t.priority} for t in tasks], handle)


def load(path):
    try:
        with open(path, encoding="utf-8") as handle:
            rows = json.load(handle)
    except FileNotFoundError:
        return []
    return [Task(title=r["title"], done=r["done"], priority=r.get("priority", "medium")) for r in rows]
BENCH_EOF
cat > todo/cli.py <<'BENCH_EOF'
"""Command line for the todo list."""

import argparse

from todo.model import PRIORITIES, Task
from todo.storage import load, save


def main(argv=None):
    parser = argparse.ArgumentParser(prog="todo")
    parser.add_argument("--file", default="todo.json")
    sub = parser.add_subparsers(dest="command", required=True)
    add = sub.add_parser("add")
    add.add_argument("title")
    add.add_argument("--priority", default="medium", choices=PRIORITIES)
    listing = sub.add_parser("list")
    listing.add_argument("--sort", choices=["priority"])
    args = parser.parse_args(argv)
    tasks = load(args.file)
    if args.command == "add":
        tasks.append(Task(title=args.title, priority=args.priority))
        save(args.file, tasks)
    elif args.command == "list":
        if args.sort == "priority":
            tasks = sorted(tasks, key=lambda t: PRIORITIES.index(t.priority))
        for task in tasks:
            print(("[x] " if task.done else "[ ] ") + task.title)
    return 0
BENCH_EOF
printf '\n`add --priority high|medium|low` sets a priority. `list --sort priority` orders by priority.\n' >> README.md
