"""Что индексатор читает (сохранённая страница) и что пишет (поисковый документ)."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class SourcePage:
    """Строка ``pages``: HTML — источник истины и никогда не покидает PostgreSQL (ограничение курса 2)."""

    id: int
    url: str
    title: str | None  # текст h1, сохранённый краулером: только запасной вариант, title индексатор извлекает сам
    html: str


@dataclass(frozen=True, slots=True)
class DocumentDraft:
    """Документ до получения вектора: текстовые поля и текст, который embedding-сервис превращает в вектор."""

    id: int
    url: str
    title: str
    body: str
    embedding_text: str


@dataclass(frozen=True, slots=True)
class IndexDocument:
    """Документ индекса ``wiki_pages`` — ровно поля из задания (``_id`` = ``id``)."""

    id: int
    url: str
    title: str
    body: str
    embedding: tuple[float, ...]  # от embedding-service по gRPC (ДЗ Embedding Service); у индексатора нет модели

    @classmethod
    def of(cls, draft: DocumentDraft, embedding: tuple[float, ...]) -> IndexDocument:
        return cls(id=draft.id, url=draft.url, title=draft.title, body=draft.body, embedding=embedding)


@dataclass(frozen=True, slots=True)
class BulkFailure:
    doc_id: int
    reason: str


@dataclass(frozen=True, slots=True)
class BulkResult:
    indexed: int
    failures: tuple[BulkFailure, ...] = ()
