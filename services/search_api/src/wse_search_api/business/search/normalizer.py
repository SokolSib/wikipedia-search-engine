"""Query normalization in the service (lesson 4: validation -> normalization -> query builder).

Only what the Elasticsearch analyzer does not do: Unicode NFC, control characters and line/paragraph separators to
spaces, invisible format characters (soft hyphen, zero-width joiners) removed so they do not split words, collapsed
whitespace, trimmed ends. Case, tokenization and stemming stay with the analyzer, so the query and the index are processed the
same way (analysis D-go3-3 A).
"""

from __future__ import annotations

import unicodedata


def normalize_query(text: str) -> str:
    text = unicodedata.normalize("NFC", text)
    text = "".join(_replacement(char) for char in text)
    return " ".join(text.split())


def count_terms(text: str) -> int:
    return len(text.split())


def _replacement(char: str) -> str:
    category = unicodedata.category(char)
    if category == "Cf":  # soft hyphen inside "co\u00adoperation", ZWJ in emoji and Indic scripts: part of the word
        return ""
    if category in {"Cc", "Zl", "Zp"}:
        return " "
    return char
