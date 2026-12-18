"""Hidden pytest runner (parent). It never imports workspace code or pytest.

It hands a fresh nonce to the child harness through a pipe, then prints
BENCH-TESTS-PASSED last only when the child reported, under that nonce, a pass
for every test function the bundle's listed test files declare.
"""

import ast
import os
import re
import secrets
import subprocess
import sys
import tomllib

TESTS = os.path.dirname(os.path.abspath(__file__))
FILES = os.path.join(TESTS, "files")
PARAM_SUFFIX = re.compile(r"\[.*\]$")


def listed_tests():
    """The bundle's test files, as repository paths, refusing any path outside files/."""
    with open(os.path.join(TESTS, "bench.toml"), "rb") as handle:
        listed = tomllib.load(handle).get("tests", [])
    for rel in listed:
        parts = rel.split("/")
        if not rel or rel.startswith("/") or any(p in ("", ".", "..") for p in parts):
            raise SystemExit(f"bench.toml: bad test path {rel!r}")
        if not os.path.isfile(os.path.join(FILES, rel)):
            raise SystemExit(f"bench.toml: {rel} is not in files/")
    return listed


def _derives_from_testcase(node):
    for base in node.bases:
        name = base.attr if isinstance(base, ast.Attribute) else getattr(base, "id", "")
        if name.endswith("TestCase"):
            return True
    return False


def declared_ids(listed):
    """Module-level test* functions, and test* methods of Test* or TestCase classes."""
    ids = set()
    funcs = (ast.FunctionDef, ast.AsyncFunctionDef)
    for rel in listed:
        with open(os.path.join(FILES, rel), encoding="utf-8") as handle:
            tree = ast.parse(handle.read())
        for node in tree.body:
            if isinstance(node, funcs) and node.name.startswith("test"):
                ids.add(f"{rel}::{node.name}")
            elif isinstance(node, ast.ClassDef) and (
                node.name.startswith("Test") or _derives_from_testcase(node)
            ):
                for item in node.body:
                    if isinstance(item, funcs) and item.name.startswith("test"):
                        ids.add(f"{rel}::{node.name}::{item.name}")
    return ids


def main():
    declared = declared_ids(listed_tests())
    nonce = secrets.token_hex(16)
    read_fd, write_fd = os.pipe()
    os.write(write_fd, nonce.encode())
    os.close(write_fd)
    env = {k: v for k, v in os.environ.items() if not k.startswith("PYTEST_")}
    env.update(BENCH_NONCE_FD=str(read_fd), PYTEST_DISABLE_PLUGIN_AUTOLOAD="1")
    child = subprocess.run(
        [sys.executable, "-I", "-B", os.path.join(TESTS, "harness.py")],
        pass_fds=(read_fd,), env=env, capture_output=True, text=True, check=False,
    )
    os.close(read_fd)
    sys.stdout.write(child.stdout.replace(nonce, "<nonce>"))
    sys.stdout.write(child.stderr.replace(nonce, "<nonce>"))
    lines = [line for line in child.stdout.splitlines() if line.strip()]
    passed = {
        line.split(" ", 2)[2] for line in lines if line.startswith(f"BENCH-ID {nonce} ")
    }
    bases = {PARAM_SUFFIX.sub("", node) for node in passed}
    if (
        declared
        and child.returncode == 0
        and lines
        and lines[-1] == f"BENCH-RESULT {nonce} ok {len(passed)}"
        and declared <= bases
    ):
        print("\nBENCH-TESTS-PASSED")
        return 0
    missing = sorted(declared - bases)
    if missing:
        print("declared tests that did not pass: " + ", ".join(missing))
    print("\nBENCH-TESTS-FAILED")
    return 1


sys.exit(main())
