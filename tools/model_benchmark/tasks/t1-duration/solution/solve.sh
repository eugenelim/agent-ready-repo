#!/usr/bin/env bash
# bench-canary: e1a89931335746ad9c344af53f1fdf59
set -eu
cd "${BENCH_WORKSPACE:-/workspace}"
cat > timing/duration.py <<'BENCH_EOF'
"""Duration parsing."""

import re

_PATTERN = re.compile(r"(?:(\d+)h)?(?:(\d+)m)?(?:(\d+)s)?")


def parse_duration(text):
    """Return the number of seconds in a duration like 1h30m."""
    match = _PATTERN.fullmatch(text)
    if not text or match is None:
        raise ValueError(f"not a duration: {text!r}")
    hours, minutes, seconds = (int(part) if part else 0 for part in match.groups())
    return hours * 3600 + minutes * 60 + seconds
BENCH_EOF
