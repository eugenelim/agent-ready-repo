#!/usr/bin/env bash
# bench-canary: ece4689dc6524043aaf84ee896b999b0
set -eu
cd "${BENCH_WORKSPACE:-/workspace}"
cat > textkit/slug.py <<'BENCH_EOF'
"""Slug helpers."""

import re
import unicodedata


def slugify(text):
    """Turn text into a URL slug."""
    ascii_text = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode("ascii")
    return re.sub(r"[^a-z0-9]+", "-", ascii_text.lower()).strip("-")
BENCH_EOF
