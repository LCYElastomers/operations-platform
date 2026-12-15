"""Generate LCY-convention roster emails from first/last name.

Convention: ``firstname.lastname@lcygroup.com``

Does not prove the mailbox exists. Ambiguous names are flagged rather than guessed.
Never invent a local-part when first/last are incomplete or contain middle initials.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from app.documents.email_util import normalize_email
from app.documents.reference import LCY_EMAIL_DOMAIN

_WHITESPACE_RE = re.compile(r"\s+")
# Single-letter or initial tokens such as "W" / "W."
_INITIAL_RE = re.compile(r"^[A-Za-z]\.?$")
# Allowed characters in a generated local-part segment after normalization.
_LOCAL_SEGMENT_RE = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")


@dataclass(frozen=True, slots=True)
class GeneratedEmailProposal:
    """Result of proposing an LCY email from roster name parts."""

    email: str | None
    local_part: str | None
    status: str  # ok | ambiguous | missing_name | invalid
    reason: str | None = None


def _clean_display_part(value: str | None) -> str:
    if value is None:
        return ""
    return _WHITESPACE_RE.sub(" ", value.strip())


def _normalize_local_segment(value: str) -> str | None:
    """Lowercase a name segment for the local-part; preserve internal hyphens."""
    trimmed = value.strip().lower()
    if not trimmed:
        return None
    # Drop apostrophes (O'Brien -> obrien); keep hyphens for compound surnames.
    trimmed = trimmed.replace("'", "").replace("`", "")
    # Spaces inside a surname (Van Dyke) collapse without a separator.
    trimmed = trimmed.replace(" ", "")
    # Strip residual punctuation except hyphen.
    trimmed = re.sub(r"[^a-z0-9\-]", "", trimmed)
    trimmed = re.sub(r"-{2,}", "-", trimmed).strip("-")
    if not trimmed or not _LOCAL_SEGMENT_RE.match(trimmed):
        return None
    return trimmed


def _first_is_ambiguous(first_name: str) -> str | None:
    tokens = first_name.split()
    if not tokens:
        return "First name is blank."
    if len(tokens) > 1:
        return "First name includes a middle name or initial; confirm manually."
    if _INITIAL_RE.match(tokens[0]):
        return "First name looks like an initial only; confirm manually."
    return None


def propose_lcy_email(
    *,
    first_name: str | None,
    last_name: str | None,
    domain: str = LCY_EMAIL_DOMAIN,
) -> GeneratedEmailProposal:
    """Propose ``firstname.lastname@domain`` or flag why generation is unsafe."""
    first = _clean_display_part(first_name)
    last = _clean_display_part(last_name)
    if not first or not last:
        return GeneratedEmailProposal(
            email=None,
            local_part=None,
            status="missing_name",
            reason="First and last name are required to generate an email.",
        )

    ambiguous = _first_is_ambiguous(first)
    if ambiguous:
        return GeneratedEmailProposal(
            email=None,
            local_part=None,
            status="ambiguous",
            reason=ambiguous,
        )

    # Compound last names with spaces are OK (collapsed). Hyphens preserved.
    # Flag last names that look like they include a suffix we should not guess away.
    last_tokens = last.split()
    if any(tok.lower().rstrip(".") in {"jr", "sr", "ii", "iii", "iv", "2nd", "3rd", "4th"} for tok in last_tokens):
        return GeneratedEmailProposal(
            email=None,
            local_part=None,
            status="ambiguous",
            reason="Last name includes a generational suffix; confirm manually.",
        )

    first_seg = _normalize_local_segment(first)
    last_seg = _normalize_local_segment(last)
    if not first_seg or not last_seg:
        return GeneratedEmailProposal(
            email=None,
            local_part=None,
            status="invalid",
            reason="Name parts could not be normalized into a valid email local-part.",
        )

    local = f"{first_seg}.{last_seg}"
    candidate = f"{local}@{domain.lower().strip()}"
    try:
        email = normalize_email(candidate)
    except ValueError:
        return GeneratedEmailProposal(
            email=None,
            local_part=local,
            status="invalid",
            reason="Generated address failed email validation.",
        )
    return GeneratedEmailProposal(
        email=email,
        local_part=local,
        status="ok",
        reason=None,
    )


def notification_email_eligible(
    *,
    email: str | None,
    email_origin: str | None,
    email_verified: bool,
) -> bool:
    """Generated addresses require explicit verification before notify."""
    if not email:
        return False
    if email_origin == "generated" and not email_verified:
        return False
    return True
