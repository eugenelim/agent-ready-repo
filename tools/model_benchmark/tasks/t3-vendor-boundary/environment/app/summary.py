
"""Summaries for list views."""

from vendor.shorten import shorten


def summary(text):
    return shorten(text, 40)
