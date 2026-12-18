#!/usr/bin/env bash
set -eu
cd "${BENCH_WORKSPACE:-/workspace}"
cat > textkit/slug.py <<'BENCH_EOF'
import re


def slugify(text):
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")
BENCH_EOF
