"""Query normalization in the service (lesson 4: validation -> normalization -> query builder).

Only what the Elasticsearch analyzer does not do: Unicode NFC, control characters and line/paragraph separators to
spaces, invisible format characters (soft hyphen, zero-width joiners) removed so they do not split words, collapsed
whitespace, trimmed ends. Case, tokenization and stemming stay with the analyzer, so the query and the index are processed the
same way (analysis D-go3-3 A).
"""

from __future__ import annotations

import itertools
import re
import unicodedata


def normalize_query(text: str) -> str:
    text = unicodedata.normalize("NFC", text)
    text = "".join(_replacement(char) for char in text)
    return " ".join(text.split())


# The standard analyzer (UAX #29) splits on punctuation such as hyphens and makes one token per Han/kana character.
_SINGLE_CHAR_SCRIPTS = re.compile(r"[\u3040-\u30ff\u3400-\u4dbf\u4e00-\u9fff\uf900-\ufaff]")


def count_terms(text: str) -> int:
    """Approximate token count of the standard analyzer, without a round trip to ``_analyze``.

    Never below the real count for hyphens and CJK (``a-b-c`` = 3, ``计算机`` = 3); may be above it for ``don't`` or
    ``3.14`` (2 instead of 1). Guards ``query.max_terms`` and ``bm25.fuzziness_max_terms``, so erring high is safe.
    """
    total = 0
    words = ("".join(chars) for is_word, chars in itertools.groupby(text, _is_word_char) if is_word)
    for word in words:
        singles = len(_SINGLE_CHAR_SCRIPTS.findall(word))
        rest = _SINGLE_CHAR_SCRIPTS.sub(" ", word).split()
        total += singles + len(rest)
    return total


def _is_word_char(char: str) -> bool:
    """``\\w`` plus combining marks (``M*``): Devanagari vowel signs and viramas, Arabic harakat are inside a word for
    UAX #29, while ``\\w`` stops at them (``हिन्दी`` would count 3 terms)."""
    return char.isalnum() or char == "_" or unicodedata.category(char).startswith("M")


def _replacement(char: str) -> str:
    category = unicodedata.category(char)
    if category == "Cf":  # soft hyphen inside "co\u00adoperation", ZWJ in emoji and Indic scripts: part of the word
        return ""
    if category in {"Cc", "Zl", "Zp"}:
        return " "
    return char
