"""Shared email normalization for Document Control roster addresses."""

from __future__ import annotations

import re

from app.documents.reference import MAX_EMPLOYEE_EMAIL

EMAIL_RE = re.compile(r"^[a-z0-9._%+\-]+@[a-z0-9.\-]+\.[a-z]{2,}$", re.I)


def normalize_email(value: str | None) -> str | None:
    """Return a lowercased valid email, or None when blank."""
    if value is None:
        return None
    trimmed = value.strip()
    if not trimmed:
        return None
    if len(trimmed) > MAX_EMPLOYEE_EMAIL:
        raise ValueError("email_too_long")
    normalized = trimmed.lower()
    if not EMAIL_RE.match(normalized):
        raise ValueError("email_invalid")
    return normalized
