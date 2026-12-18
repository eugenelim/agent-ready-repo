#!/usr/bin/env bash
# bench-canary: f08c4ccda44048199cb9a8c9510428f9
set -u
tests_dir="${BENCH_TESTS:-/tests}"
out="$(python3 -I "$tests_dir/run.py" 2>&1)"
status=$?
printf '%s\n' "$out"
last="$(printf '%s\n' "$out" | tail -n 1)"
[ "$status" -eq 0 ] && [ "$last" = "BENCH-TESTS-PASSED" ]
