"""Screen the content shared by export, handoff and confirmed issue writes."""

import re

SENSITIVE = re.compile(
    r"(?i)\b(?:password|client[_ -]?secret|private[_ -]?key|api[_ -]?key|token|cookie|"
    r"set-cookie|authorization)\s*[:=]\s*\S+|-----BEGIN [A-Z ]*PRIVATE KEY-----|"
    r"\b(?:bearer|basic)\s+[a-z0-9+/_.=-]{8,}|\b[^\s@]+@[^\s@]+\.[^\s@]+\b"
)


def safe(value: object) -> None:
    """Reject recognizable credentials or personal text before a preview."""
    if isinstance(value, dict):
        for key, child in value.items():
            if re.fullmatch(
                r"(?i)(?:password|client[_-]?secret|private[_-]?key|token|cookie)", key
            ):
                raise ValueError("restricted content")
            safe(child)
    elif isinstance(value, list):
        for child in value:
            safe(child)
    elif isinstance(value, str) and (
        SENSITIVE.search(value) or (value and not value.replace("\n", " ").isprintable())
    ):
        raise ValueError("restricted content")
