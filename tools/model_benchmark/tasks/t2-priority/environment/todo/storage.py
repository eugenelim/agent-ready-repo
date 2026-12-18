
"""JSON storage for tasks."""

import json

from todo.model import Task


def save(path, tasks):
    with open(path, "w", encoding="utf-8") as handle:
        json.dump([{"title": t.title, "done": t.done} for t in tasks], handle)


def load(path):
    try:
        with open(path, encoding="utf-8") as handle:
            rows = json.load(handle)
    except FileNotFoundError:
        return []
    return [Task(title=row["title"], done=row["done"]) for row in rows]
