"""Что получает embedding-сервис для страницы (решение владельца go 4, D-go4-1 B). Чистая функция, без IO.

all-MiniLM-L6-v2 читает только первые 256 токенов (~150-190 слов): статья целиком (медиана 3,5 тысячи слов)
не помещается, а body из задания начинается с инфобокса ("Original author ... Developer ... Release ...").
Вводные абзацы (lead) статьи Wikipedia её резюмируют, поэтому по умолчанию берётся ``title + ". " + lead``;
``body`` (начало body) — альтернатива и запасной вариант для страницы без вводных абзацев. Разбиение всей статьи
на чанки — кандидат на go 5 (eval /semantic).
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum

from wse_indexer.business.index.html_extractor import truncate


class TextSource(StrEnum):
    LEAD = "lead"
    BODY = "body"


@dataclass(frozen=True, slots=True)
class EmbeddingTextRules:
    source: TextSource = TextSource.LEAD
    max_chars: int = 1500  # модель читает 256 токенов (~1000-1300 символов английского); остальное обрезает сама


@dataclass(frozen=True, slots=True)
class EmbeddingText:
    text: str
    from_body: bool  # запрошен lead, но у страницы его нет


def embedding_text(title: str, lead: str | None, body: str, rules: EmbeddingTextRules) -> EmbeddingText:
    use_lead = rules.source is TextSource.LEAD and bool(lead)
    content = lead if use_lead and lead else body
    head = title.rstrip(".")  # "Washington, D.C." -> "Washington, D.C. Washington is ...", not "D.C.."
    text = f"{head}. {content}" if content else title
    return EmbeddingText(
        text=truncate(text, rules.max_chars), from_body=rules.source is TextSource.LEAD and not use_lead
    )
