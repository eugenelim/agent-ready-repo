#!/usr/bin/env bash
# bench-canary: 0ecf77ffbf5742d09fe0708a1b6c4b80
set -eu
cd "${BENCH_WORKSPACE:-/workspace}"
cat > listing/pages.py <<'BENCH_EOF'
"""Pagination helpers."""


def paginate(items, page, per_page):
    """Return the items on a 1-based page."""
    if page < 1 or per_page < 1:
        raise ValueError("page and per_page must be at least 1")
    start = (page - 1) * per_page
    return list(items[start:start + per_page])
BENCH_EOF
