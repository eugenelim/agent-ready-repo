#!/usr/bin/env python3
"""Decide whether a pull request can change what the execution-supervisor CI jobs test.

Prints exactly one line, ``supervisor=true`` or ``supervisor=false``, for a workflow
step to append to ``$GITHUB_OUTPUT``, and always exits 0. Every doubt reads ``true``:
any event other than ``pull_request``, a missing SHA, a diff git cannot compute, and
an unexpected error. Diagnostics go to stderr, so a changed path can never add a
second output line.

The relevance list holds every path a supervisor job's commands read, plus what those
jobs install and this decision's own inputs. ``tests/roster/test_supervisor_ci_shards.py``
checks that every test file the jobs run is on it.

spec: docs/specs/supervisor-ci-path-relevance/spec.md
"""

from __future__ import annotations

import argparse
import subprocess
import sys

# A path under one of these directories can change a supervisor job's result.
RELEVANT_DIRS = (
    "packs/core/.apm/skills/work-loop/",
    "packs/core/tests/skills/work-loop/",
    "contracts/delivery/",
    "packages/agentbundle/",
    "packages/credbroker/",
)
RELEVANT_FILES = frozenset(
    {
        "tests/roster/test_concurrency_records.py",
        # Every conftest.py pytest would load above a test file the jobs run, whether
        # or not it exists yet: adding one changes collection.
        "conftest.py",
        "tests/conftest.py",
        "tests/roster/conftest.py",
        "packs/conftest.py",
        "packs/core/conftest.py",
        "packs/core/tests/conftest.py",
        "packs/core/tests/skills/conftest.py",
        # pytest's root configuration, in the order it looks for one.
        "pytest.ini",
        "pyproject.toml",
        "tox.ini",
        "setup.cfg",
        # Line-ending rules decide the bytes the Windows legs check out.
        ".gitattributes",
        "tools/supervisor_ci_relevance.py",
        ".github/workflows/catalogue-tooling-ci-gates.yml",
        ".github/workflows/build-check-windows.yml",
    }
)


def is_relevant(path: str) -> bool:
    """Return whether a repository-relative path is on the relevance list."""
    return path in RELEVANT_FILES or path.startswith(RELEVANT_DIRS)


def decide(event: str, base: str, head: str) -> bool:
    """Return whether the supervisor jobs must run, logging why to stderr."""
    if event != "pull_request" or not base or not head:
        print(
            f"supervisor relevance: event={event!r} is not a pull request with both SHAs; "
            "running the suites",
            file=sys.stderr,
        )
        return True
    # --no-renames lists both sides of a rename, so moving a file out of the list
    # still counts; -z keeps a newline inside a path from splitting it.
    done = subprocess.run(
        ["git", "diff", "--name-only", "-z", "--no-renames", "--no-relative", f"{base}...{head}"],
        capture_output=True,
        check=False,
    )
    if done.returncode != 0:
        print(done.stderr.decode("utf-8", "replace"), file=sys.stderr)
        return True
    paths = [path for path in done.stdout.decode("utf-8", "surrogateescape").split("\0") if path]
    match = next((path for path in paths if is_relevant(path)), None)
    print(
        f"supervisor relevance: {len(paths)} changed path(s); first relevant: {match!r}; "
        + ("running the suites" if match is not None else "skipping the suites"),
        file=sys.stderr,
    )
    return match is not None


def main(argv: list[str] | None = None) -> int:
    """Print the decision line; never fail the step."""
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--event", default="")
    parser.add_argument("--base", default="")
    parser.add_argument("--head", default="")
    try:
        args = parser.parse_args(argv)
        relevant = decide(args.event, args.base, args.head)
    except (Exception, SystemExit) as exc:  # fail toward running the suites
        print(f"supervisor relevance: {exc!r}; running the suites", file=sys.stderr)
        relevant = True
    sys.stdout.write(f"supervisor={'true' if relevant else 'false'}\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
