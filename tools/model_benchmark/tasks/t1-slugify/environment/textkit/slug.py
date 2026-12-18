
"""Slug helpers."""


def slugify(text):
    """Turn text into a URL slug."""
    return text.lower().replace(" ", "-")
