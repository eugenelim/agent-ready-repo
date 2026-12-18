
"""Command line for the todo list."""

import argparse

from todo.model import Task
from todo.storage import load, save


def main(argv=None):
    parser = argparse.ArgumentParser(prog="todo")
    parser.add_argument("--file", default="todo.json")
    sub = parser.add_subparsers(dest="command", required=True)
    add = sub.add_parser("add")
    add.add_argument("title")
    sub.add_parser("list")
    args = parser.parse_args(argv)
    tasks = load(args.file)
    if args.command == "add":
        tasks.append(Task(title=args.title))
        save(args.file, tasks)
    elif args.command == "list":
        for task in tasks:
            print(("[x] " if task.done else "[ ] ") + task.title)
    return 0
