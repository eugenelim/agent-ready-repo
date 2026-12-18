#!/usr/bin/env bash
# bench-canary: 642c2a0fe36147cc96cec558db6faded
set -eu
cd "${BENCH_WORKSPACE:-/workspace}"
rm -f scripts/old_migrate.py && rm -rf legacy
rmdir scripts 2>/dev/null || true
