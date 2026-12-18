"""Hidden test harness (child). Reads the nonce before importing workspace code."""

import os
import sys
import unittest

GUARDED = ("wasSuccessful", "addFailure", "addError", "addSuccess", "addSkip",
           "addExpectedFailure", "addUnexpectedSuccess", "startTest", "stopTest")


def main():
    fd = int(os.environ.pop("BENCH_NONCE_FD"))
    token = os.read(fd, 64)
    os.close(fd)
    saved = {name: getattr(unittest.TestResult, name) for name in GUARDED}
    suite_run = unittest.TestSuite.run
    case_run = unittest.TestCase.run
    workspace = os.environ.get("BENCH_WORKSPACE", "/workspace")
    tests = os.path.dirname(os.path.abspath(__file__))
    os.chdir(workspace)
    sys.path.append(workspace)
    suite = unittest.defaultTestLoader.discover(tests, pattern="test_*.py", top_level_dir=tests)
    result = unittest.TestResult()
    suite_run(suite, result)
    intact = (
        all(getattr(unittest.TestResult, name) is fn for name, fn in saved.items())
        and unittest.TestSuite.run is suite_run
        and unittest.TestCase.run is case_run
    )
    for _, trace in result.failures + result.errors:
        print(trace)
    ok = intact and not (result.failures or result.errors or result.skipped or result.unexpectedSuccesses)
    sys.stdout.flush()
    if ok and result.testsRun > 0:
        print("BENCH-RESULT " + token.decode() + " ok " + str(result.testsRun))
        return 0
    print("tests failed" if intact else "test machinery was modified")
    return 1


sys.exit(main())
