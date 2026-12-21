"""Применяет исправления term suggester к тексту запроса: "how elasticsearh works" -> "how elasticsearch works".

Elasticsearch считает ``offset`` и ``length`` в code unit UTF-16 (строки Java), Python — в code point: эмодзи
перед словом с опечаткой сдвинул бы каждое исправление. Поэтому текст режется в UTF-16.
"""

from __future__ import annotations

from collections.abc import Iterable

from wse_search_api.domain.suggestion import TermCorrection

_UNIT = 2  # байт в code unit UTF-16
_CODEC = "utf-16-le"


def match_case(original: str, fix: str) -> str:
    """Suggester возвращает термы индекса (в нижнем регистре): сохраняем регистр слова
    пользователя "Title" или "UPPER"."""
    if len(original) > 1 and original.isupper():
        return fix.upper()
    if original[:1].isupper():
        return fix[:1].upper() + fix[1:]
    return fix


def apply_corrections(
    text: str, corrections: Iterable[TermCorrection], *, last_word_typing: bool = False
) -> str | None:
    """Исправленный текст или None, если ничего не меняется. Перекрывающиеся, выходящие за границы и режущие символ
    исправления пропускаются.

    ``last_word_typing``: пользователь не дописал последнее слово (после него нет пробела). Его префикс — не опечатка,
    поэтому исправление этого слова остаётся, только если оно не короче ("elasticsearh" -> "elasticsearch", но не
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
        except UnicodeDecodeError:  # смещения разрезают суррогатную пару: угадывать не нам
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
