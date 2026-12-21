"""Нормализация запроса в сервисе (урок 4: валидация -> нормализация -> query builder).

Только то, чего не делает анализатор Elasticsearch: Unicode NFC, управляющие символы и разделители строк/абзацев —
в пробелы, невидимые форматирующие символы (мягкий перенос, zero-width joiners) удаляются, чтобы не разрывать слова,
пробельные последовательности схлопываются, края обрезаются. Регистр, токенизация и стемминг остаются за
анализатором, чтобы запрос и индекс обрабатывались одинаково (analysis D-go3-3 A).
"""

from __future__ import annotations

import itertools
import re
import unicodedata


def normalize_query(text: str) -> str:
    text = unicodedata.normalize("NFC", text)
    text = "".join(_replacement(char) for char in text)
    return " ".join(text.split())


# Анализатор standard (UAX #29) режет по пунктуации вроде дефисов и делает по токену на каждый символ Han/kana.
_SINGLE_CHAR_SCRIPTS = re.compile(r"[\u3040-\u30ff\u3400-\u4dbf\u4e00-\u9fff\uf900-\ufaff]")


def count_terms(text: str) -> int:
    """Приблизительное число токенов анализатора standard, без обращения к ``_analyze``.

    Для дефисов и CJK никогда не меньше реального (``a-b-c`` = 3, ``计算机`` = 3); может быть больше для ``don't``
    или ``3.14`` (2 вместо 1). Охраняет ``query.max_terms`` и ``bm25.fuzziness_max_terms``, так что ошибка вверх
    безопасна.
    """
    total = 0
    words = ("".join(chars) for is_word, chars in itertools.groupby(text, _is_word_char) if is_word)
    for word in words:
        singles = len(_SINGLE_CHAR_SCRIPTS.findall(word))
        rest = _SINGLE_CHAR_SCRIPTS.sub(" ", word).split()
        total += singles + len(rest)
    return total


def _is_word_char(char: str) -> bool:
    """``\\w`` плюс комбинируемые знаки (``M*``): огласовки и вирамы деванагари, арабские харакаты для UAX #29
    находятся внутри слова, а ``\\w`` на них обрывается (``हिन्दी`` насчитало бы 3 терма)."""
    return char.isalnum() or char == "_" or unicodedata.category(char).startswith("M")


def _replacement(char: str) -> str:
    category = unicodedata.category(char)
    if category == "Cf":  # мягкий перенос внутри "co\u00adoperation", ZWJ в эмодзи и индийских письмах: часть слова
        return ""
    if category in {"Cc", "Zl", "Zp"}:
        return " "
    return char
