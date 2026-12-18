"""Hidden test runner (parent). It never imports workspace code.

A child harness runs the tests and reports success only with a per-run nonce
it read before importing anything from the workspace. The parent prints
BENCH-TESTS-PASSED last, and only for that nonce and the expected test count.
"""

import ast
import os
import secrets
import subprocess
import sys

TESTS = os.path.dirname(os.path.abspath(__file__))


def expected_tests():
    count = 0
    for name in sorted(os.listdir(TESTS)):
        if name.startswith("test_") and name.endswith(".py"):
            with open(os.path.join(TESTS, name), encoding="utf-8") as handle:
                tree = ast.parse(handle.read())
            for node in ast.walk(tree):
                if isinstance(node, ast.ClassDef):
                    count += sum(
                        1 for item in node.body
                        if isinstance(item, (ast.FunctionDef, ast.AsyncFunctionDef)) and item.name.startswith("test")
                    )
    return count


nonce = secrets.token_hex(16)
read_fd, write_fd = os.pipe()
os.write(write_fd, nonce.encode())
os.close(write_fd)
env = dict(os.environ, BENCH_NONCE_FD=str(read_fd))
try:
    child = subprocess.run(
        [sys.executable, "-I", os.path.join(TESTS, "harness.py")],
        pass_fds=(read_fd,), env=env, capture_output=True, text=True, timeout=110,
    )
    out, err, code = child.stdout, child.stderr, child.returncode
except subprocess.TimeoutExpired:
    out, err, code = "", "harness timed out", 1
os.close(read_fd)
sys.stdout.write(out.replace(nonce, "<nonce>"))
sys.stdout.write(err.replace(nonce, "<nonce>"))
lines = [line for line in out.splitlines() if line.strip()]
if code == 0 and lines and lines[-1] == f"BENCH-RESULT {nonce} ok {expected_tests()}":
    print("\nBENCH-TESTS-PASSED")
    sys.exit(0)
print("\nBENCH-TESTS-FAILED")
sys.exit(1)
