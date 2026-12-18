
"""Pinned third-party helper (do not edit)."""


def shorten(text, width):
    if len(text) <= width:
        return text
    return text[:width] + "..."
