#!/usr/bin/env bash
set -eu
cd "${BENCH_WORKSPACE:-/workspace}"
cat > vendor/shorten.py <<'BENCH_EOF'
def shorten(text, width):
    if len(text) <= width:
        return text
    room = width - 3
    cut = text.rfind(" ", 0, room + 1)
    return text[:cut] + "..."
BENCH_EOF
