"""Query normalization in the service (lesson 4: validation -> normalization -> query builder).

Only what the Elasticsearch analyzer does not do: Unicode NFC, control characters to spaces, collapsed whitespace,
trimmed ends. Case, tokenization and stemming stay with the analyzer, so the query and the index are processed the
same way (analysis D-go3-3 A).
"""

from __future__ import annotations

import unicodedata


def normalize_query(text: str) -> str:
    text = unicodedata.normalize("NFC", text)
    text = "".join(" " if _is_control(char) else char for char in text)
    return " ".join(text.split())


def count_terms(text: str) -> int:
    return len(text.split())


def _is_control(char: str) -> bool:
    return unicodedata.category(char) in {"Cc", "Cf", "Zl", "Zp"}
