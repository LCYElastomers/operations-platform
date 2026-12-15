"""Document Control employee name parsing and display formatting.

OperatorHub often stores structured firstName/lastName while displayName uses
``LAST, FIRST``. Prefer structured fields when present. Do not invent splits
when parsing is uncertain.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

_COMMA_SPLIT_RE = re.compile(r"\s*,\s*")
_WHITESPACE_RE = re.compile(r"\s+")

# Particles kept lowercase inside a multi-part last name unless first token.
_LOWER_PARTICLES = frozenset({"da", "de", "del", "della", "di", "du", "la", "le", "van", "von"})
_SUFFIXES = frozenset(
    {
        "jr",
        "jr.",
        "sr",
        "sr.",
        "ii",
        "iii",
        "iv",
        "v",
        "2nd",
        "3rd",
        "4th",
    }
)
_ACRONYMS = frozenset({"http", "https", "api", "sql", "hr", "it", "qa", "ehs", "sop"})


@dataclass(frozen=True, slots=True)
class ParsedEmployeeName:
    first_name: str | None
    last_name: str | None
    full_name: str
    original: str
    status: str  # ok | needs_review
    reason: str | None = None


def compose_full_name(first_name: str | None, last_name: str | None) -> str:
    parts = [part.strip() for part in (first_name, last_name) if part and part.strip()]
    return _WHITESPACE_RE.sub(" ", " ".join(parts)).strip()


def title_case_name_part(value: str) -> str:
    """Title-case a name part while preserving initials and common particles."""
    text = _WHITESPACE_RE.sub(" ", (value or "").strip())
    if not text:
        return ""
    words: list[str] = []
    for index, word in enumerate(text.split(" ")):
        words.append(_title_word(word, is_first=index == 0))
    return " ".join(words)


def _title_word(word: str, *, is_first: bool) -> str:
    if not word:
        return word
    # Keep hyphenated / apostrophe compounds intact (Anne-Marie, O'Neil).
    separators = []
    if "-" in word:
        separators.append("-")
    if "'" in word:
        separators.append("'")
    if separators:
        # Split on both while retaining separators via regex.
        bits = re.split(r"([-'])", word)
        out: list[str] = []
        token_index = 0
        for bit in bits:
            if bit in {"-", "'"}:
                out.append(bit)
                continue
            out.append(
                _title_token(
                    bit,
                    is_first=is_first and token_index == 0,
                    previous_particle=bool(out),
                )
            )
            token_index += 1
        return "".join(out)
    return _title_token(word, is_first=is_first, previous_particle=False)


def _title_token(token: str, *, is_first: bool, previous_particle: bool) -> str:
    if not token:
        return token
    lower = token.lower()
    core = lower.rstrip(".")
    if core in _SUFFIXES or lower in _SUFFIXES:
        if core in {"ii", "iii", "iv", "v"}:
            return core.upper()
        if lower.endswith(".") and len(core) <= 2:
            return core.title() + "."
        return core.title()

    # Single-letter initials: "W." / "w"
    if len(token) == 1:
        return token.upper()
    if len(token) == 2 and token[1] == ".":
        return token[0].upper() + "."

    if lower in _LOWER_PARTICLES and (previous_particle or not is_first):
        return lower

    # McBride / MacArthur when source is ALL CAPS or lowercase.
    if (token.isupper() or token.islower()) and lower.startswith("mc") and len(lower) > 2:
        return "Mc" + lower[2:].capitalize()
    if (token.isupper() or token.islower()) and lower.startswith("mac") and len(lower) > 3:
        return "Mac" + lower[3:].capitalize()

    # Preserve known ALL-CAPS acronyms (HTTP); ordinary surnames are title-cased.
    if token.isupper() and lower in _ACRONYMS:
        return token
    if token.isupper() or token.islower():
        return token.capitalize()
    # Mixed source (already styled) — keep casing after first character.
    return token[0].upper() + token[1:]


def parse_last_comma_first(raw: str) -> ParsedEmployeeName:
    """Parse ``LAST, FIRST [MIDDLE...]`` without guessing on ambiguous input."""
    original = _WHITESPACE_RE.sub(" ", (raw or "").strip())
    if not original:
        return ParsedEmployeeName(
            first_name=None,
            last_name=None,
            full_name="",
            original="",
            status="needs_review",
            reason="blank_name",
        )

    if original.count(",") == 0:
        # Already "First Last" or unstructured — do not invent a split.
        return ParsedEmployeeName(
            first_name=None,
            last_name=None,
            full_name=original,
            original=original,
            status="needs_review",
            reason="no_comma",
        )

    if original.count(",") > 1:
        return ParsedEmployeeName(
            first_name=None,
            last_name=None,
            full_name=original,
            original=original,
            status="needs_review",
            reason="multiple_commas",
        )

    last_raw, first_raw = _COMMA_SPLIT_RE.split(original, maxsplit=1)
    last_raw = last_raw.strip()
    first_raw = first_raw.strip()
    if not last_raw or not first_raw:
        return ParsedEmployeeName(
            first_name=None,
            last_name=None,
            full_name=original,
            original=original,
            status="needs_review",
            reason="incomplete_comma_name",
        )

    first_name = title_case_name_part(first_raw)
    last_name = title_case_name_part(last_raw)
    full_name = compose_full_name(first_name, last_name)
    return ParsedEmployeeName(
        first_name=first_name,
        last_name=last_name,
        full_name=full_name,
        original=original,
        status="ok",
        reason=None,
    )


def names_from_operatorhub(
    *,
    first_name: str | None,
    last_name: str | None,
    display_name: str | None,
    preferred_name: str | None = None,
) -> ParsedEmployeeName:
    """Prefer structured OperatorHub first/last; fall back to displayName parse."""
    first = title_case_name_part(first_name or "")
    last = title_case_name_part(last_name or "")
    display = _WHITESPACE_RE.sub(" ", (display_name or "").strip())
    preferred = title_case_name_part(preferred_name or "")

    original = display or compose_full_name(first_name, last_name) or preferred

    if first and last:
        # Keep structured OH fields; preferred name may replace first for display.
        display_first = preferred or first
        full_name = compose_full_name(display_first, last)
        return ParsedEmployeeName(
            first_name=display_first,
            last_name=last,
            full_name=full_name,
            original=original or full_name,
            status="ok",
            reason=None,
        )

    if display and "," in display:
        parsed = parse_last_comma_first(display)
        if parsed.status == "ok":
            return ParsedEmployeeName(
                first_name=parsed.first_name,
                last_name=parsed.last_name,
                full_name=parsed.full_name,
                original=original or parsed.original,
                status="ok",
                reason=None,
            )
        return ParsedEmployeeName(
            first_name=first or None,
            last_name=last or None,
            full_name=display,
            original=original or display,
            status="needs_review",
            reason=parsed.reason,
        )

    if first or last:
        full_name = compose_full_name(first, last)
        return ParsedEmployeeName(
            first_name=first or None,
            last_name=last or None,
            full_name=full_name,
            original=original or full_name,
            status="needs_review" if not (first and last) else "ok",
            reason="incomplete_structured_name" if not (first and last) else None,
        )

    return ParsedEmployeeName(
        first_name=None,
        last_name=None,
        full_name=original,
        original=original,
        status="needs_review",
        reason="missing_name_parts",
    )
