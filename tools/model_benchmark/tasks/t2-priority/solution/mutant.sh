#!/usr/bin/env bash
set -eu
cd "${BENCH_WORKSPACE:-/workspace}"
cat > todo/model.py <<'BENCH_EOF'
from dataclasses import dataclass


@dataclass
class Task:
    title: str
    done: bool = False
    priority: str = "medium"
BENCH_EOF
