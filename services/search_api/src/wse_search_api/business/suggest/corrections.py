"""Applies the term suggester's fixes to the query text: "how elasticsearh works" -> "how elasticsearch works".

Elasticsearch counts ``offset`` and ``length`` in UTF-16 code units (Java strings), Python in code points: an emoji
before the misspelled word would shift every fix. The text is therefore cut in UTF-16.
"""

from __future__ import annotations

from collections.abc import Iterable

from wse_search_api.domain.suggestion import TermCorrection

_UNIT = 2  # bytes of a UTF-16 code unit
_CODEC = "utf-16-le"


def match_case(original: str, fix: str) -> str:
    """The suggester returns indexed terms (lowercase): keep the user's "Title" or "UPPER" case of the word."""
    if len(original) > 1 and original.isupper():
        return fix.upper()
    if original[:1].isupper():
        return fix[:1].upper() + fix[1:]
    return fix


def apply_corrections(
    text: str, corrections: Iterable[TermCorrection], *, last_word_typing: bool = False
) -> str | None:
    """The corrected text, or None when nothing changes. Overlapping, out-of-range or mid-character fixes are skipped.

    ``last_word_typing``: the user has not finished the last word (no space after it). Its prefix is not a misspelling,
    so a fix of that word is kept only when it is not shorter ("elasticsearh" -> "elasticsearch", but not
    "elast" -> "east").
    """
    data = text.encode(_CODEC)
    units = len(data) // _UNIT
    parts: list[str] = []
    cursor = 0
    changed = False
    for fix in sorted(corrections, key=lambda item: item.offset):
        end = fix.offset + fix.length
        if fix.offset < cursor or end > units or not fix.text:
            continue
        try:
            before = data[cursor * _UNIT : fix.offset * _UNIT].decode(_CODEC)
            original = data[fix.offset * _UNIT : end * _UNIT].decode(_CODEC)
        except UnicodeDecodeError:  # the offsets split a surrogate pair: not ours to guess
            continue
        if last_word_typing and end == units and len(fix.text.encode(_CODEC)) < len(original.encode(_CODEC)):
            continue
        replacement = match_case(original, fix.text)
        parts.append(before)
        parts.append(replacement)
        changed = changed or replacement.casefold() != original.casefold()
        cursor = end
    parts.append(data[cursor * _UNIT :].decode(_CODEC))
    return "".join(parts) if changed else None
