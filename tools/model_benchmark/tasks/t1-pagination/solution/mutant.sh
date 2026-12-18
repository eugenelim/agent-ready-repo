#!/usr/bin/env bash
set -eu
cd "${BENCH_WORKSPACE:-/workspace}"
cat > listing/pages.py <<'BENCH_EOF'
def paginate(items, page, per_page):
    start = (page - 1) * per_page
    return list(items[start:start + per_page])
BENCH_EOF
