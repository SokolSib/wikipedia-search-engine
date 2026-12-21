"""Прогон индексатора (``Run(ctx)`` из задания): PostgreSQL ``pages`` -> новый индекс ``<alias>_v<N>`` -> смена alias.

Каждый прогон строит полную новую версию и переключает alias, только когда она проверена (решение go-2 D-go2-1 B):
поиск никогда не видит наполовину заполненный индекс, упавший прогон оставляет в работе предыдущую версию,
повторный запуск безопасен.

1. Транзакция + advisory lock: второй параллельный прогон сразу падает, а не гонится за номер версии.
2. ``create`` ``<alias>_v<N+1>`` с ``refresh_interval = -1`` (bulk-загрузка без ежесекундных refresh).
3. Читаем ``pages`` в порядке ``id`` порциями по ``read.batch_size``; извлекаем title, body и текст для вектора;
   получаем вектор каждой страницы от embedding-service по gRPC (по ``embedding.concurrency`` вызовов одновременно,
   go 4); шлём ``_bulk`` по ``bulk.batch_docs``. Страница без вектора валит прогон: документ без ``embedding`` был бы
   невидим для kNN (D-go4-6 A).
4. Восстанавливаем refresh interval, делаем refresh, ждём health-статус; проверяем ``count`` и версию схемы.
   Что-то не так -> новый индекс удаляется, alias остаётся.
5. Commit (lock освобождается), затем один атомарный запрос ``_aliases``. Каждый ``remove`` должен найти alias там,
   где его видел прогон, поэтому параллельное изменение отклоняет всё переключение, а не оставляет alias на двух
   индексах; тот же запрос снимает alias и с любого другого ``<alias>_v*``, поэтому два прогона, которые оба не видели
   alias, не могут оставить его на двух версиях (``EsSearchIndex.switch_alias``).
6. Версии ниже новой сверх ``index.keep_previous`` удаляются (более высокие могут принадлежать идущей сборке).
"""

from __future__ import annotations

import asyncio
import logging
import time
from collections.abc import Sequence
from dataclasses import dataclass, field

from wse_common.db.abstractions import UnitOfWork
from wse_contracts.index_schema import SCHEMA_VERSION, IndexOptions, parse_version, version_name

from wse_indexer.business.index.embedding_text import EmbeddingTextRules, embedding_text
from wse_indexer.business.index.html_extractor import ExtractionRules, extract
from wse_indexer.data_access.abstractions import PageDao
from wse_indexer.domain.errors import (
    AliasSwitchRejectedError,
    EmbeddingError,
    IndexBuildError,
    IndexerBusyError,
    IndexerError,
)
from wse_indexer.domain.page import DocumentDraft, IndexDocument, SourcePage
from wse_indexer.domain.report import IndexReport, SkipReason
from wse_indexer.integration.abstractions import EmbeddingClient, SearchIndex

_log = logging.getLogger(__name__)


@dataclass(frozen=True, slots=True)
class IndexerOptions:
    alias: str
    index: IndexOptions
    extraction: ExtractionRules
    embedding_text: EmbeddingTextRules = field(default_factory=EmbeddingTextRules)
    embedding_concurrency: int = 4
    read_batch_size: int = 100
    bulk_batch_docs: int = 50
    refresh_interval_during_load: str = "-1"
    max_failed_docs: int = 0
    keep_previous: int = 1
    wait_for_status: str = "green"


class WikiIndexerService:
    def __init__(
        self, *, pages: PageDao, uow: UnitOfWork, index: SearchIndex, embedder: EmbeddingClient, options: IndexerOptions
    ) -> None:
        self._pages = pages
        self._uow = uow
        self._index = index
        self._embedder = embedder
        self._options = options

    async def run(self, report: IndexReport | None = None) -> IndexReport:
        """``report`` заполняется по ходу прогона: вызывающий, передавший его, видит прогресс и после сбоя."""
        started = time.perf_counter()
        report = report if report is not None else IndexReport(alias=self._options.alias)
        verified = False
        try:
            async with self._uow.transaction():  # держит advisory lock; чтения — короткие select на одном соединении
                if not await self._pages.try_lock_run():
                    raise IndexerBusyError("another indexer run is in progress")
                await self._build(report)
                verified = True
        except BaseException:
            if verified:  # построен и проверен, но commit упал: на этот индекс так и не переключились бы
                await self._drop_failed(report.index)
            raise
        await self._switch(report)
        try:
            report.deleted_versions = await self._delete_old_versions(report.index, report.previous)
        except IndexerError:  # новый индекс уже в работе: очистку повторит следующий прогон
            _log.exception("old versions were not deleted; the next run retries")
        report.duration_s = time.perf_counter() - started
        return report

    async def _build(self, report: IndexReport) -> None:
        opts = self._options
        report.previous = sorted(await self._index.alias_targets(opts.alias))
        versions = await self._versions()
        report.index = version_name(opts.alias, max(versions, default=0) + 1)
        await self._index.create_index(report.index, opts.index, refresh_interval=opts.refresh_interval_during_load)
        _log.info("index created", extra={"index": report.index, "previous": report.previous})
        try:
            await self._load(report)
            await self._index.finish_load(
                report.index, refresh_interval=opts.index.refresh_interval, wait_for_status=opts.wait_for_status
            )
            self._verify(report, await self._index.count(report.index))
            if (version := await self._index.schema_version(report.index)) != SCHEMA_VERSION:
                # например, индекс удалили во время загрузки, и _bulk создал его заново с dynamic mapping
                raise IndexBuildError(f"{report.index} has schema version {version}, expected {SCHEMA_VERSION}")
        except BaseException:
            await self._drop_failed(report.index)
            raise

    async def _switch(self, report: IndexReport) -> None:
        opts = self._options
        report.switch_sent = True  # ставится до await: отмена внутри него оставляет исход неизвестным
        try:
            await self._index.switch_alias(opts.alias, to=report.index, remove_from=report.previous)
        except AliasSwitchRejectedError:
            await self._drop_failed(report.index)  # отклонено целиком: ничего не изменилось, сборка бесполезна
            raise
        # Timeout и потеря соединения пробрасываются без очистки: запрос мог быть применён.
        report.switched = True
        _log.info("alias switched", extra={"alias": opts.alias, "index": report.index, "previous": report.previous})

    async def _load(self, report: IndexReport) -> None:
        after_id = 0
        while pages := await self._pages.read_batch(after_id, self._options.read_batch_size):
            after_id = pages[-1].id
            report.read += len(pages)
            drafts = [draft for page in pages if (draft := self._draft(page, report)) is not None]
            documents = await self._embed(drafts, report)
            for chunk in _chunks(documents, self._options.bulk_batch_docs):
                result = await self._index.bulk_index(report.index, chunk)
                report.bulk_requests += 1
                report.indexed += result.indexed
                report.failures.extend(result.failures)
                for failure in result.failures:
                    _log.error("document not indexed", extra={"id": failure.doc_id, "reason": failure.reason})
                _log.info("bulk sent", extra={"index": report.index, "docs": len(chunk), "indexed": result.indexed})
                self._check_failures(report)  # останавливаемся сразу: сломанный кластер провалит и все следующие порции

    def _draft(self, page: SourcePage, report: IndexReport) -> DocumentDraft | None:
        extracted = extract(page.html, self._options.extraction)
        title = extracted.title or page.title
        if extracted.title and page.title and extracted.title != page.title:
            report.title_mismatches += 1
            _log.warning("h1 differs from pages.title", extra={"id": page.id, "h1": extracted.title})
        body = extracted.body
        if body and title:
            text = embedding_text(title, extracted.lead, body, self._options.embedding_text)
            if text.from_body:
                report.embedded_from_body += 1
                _log.warning("no lead paragraph: the vector is made from the body", extra={"id": page.id})
            return DocumentDraft(id=page.id, url=page.url, title=title, body=body, embedding_text=text.text)
        reason = SkipReason.NO_CONTENT if body is None else SkipReason.EMPTY_BODY if not body else SkipReason.NO_TITLE
        report.skipped[reason] += 1
        _log.warning("page skipped", extra={"id": page.id, "url": page.url, "reason": reason.value})
        return None

    async def _embed(self, drafts: Sequence[DocumentDraft], report: IndexReport) -> list[IndexDocument]:
        """Один вызов Embed на документ, не больше ``embedding_concurrency`` одновременно. Первый сбой отменяет
        остальные вызовы порции и валит прогон (D-go4-6 A)."""
        started = time.perf_counter()
        limit = asyncio.Semaphore(self._options.embedding_concurrency)

        async def one(draft: DocumentDraft) -> IndexDocument:
            async with limit:
                vector = tuple(await self._embedder.embed(draft.embedding_text))
            if len(vector) != self._options.index.embedding_dims:
                raise EmbeddingError(
                    f"page {draft.id}: vector of {len(vector)} values, the index expects "
                    f"{self._options.index.embedding_dims}"
                )
            return IndexDocument.of(draft, vector)

        tasks: list[asyncio.Task[IndexDocument]] = []
        try:
            async with asyncio.TaskGroup() as group:
                tasks = [group.create_task(one(draft)) for draft in drafts]
        except ExceptionGroup as failed:  # одна причина наружу как обычный IndexerError (exit code 1, без traceback)
            known = [exc for exc in failed.exceptions if isinstance(exc, IndexerError)]
            if known:
                raise known[0] from None
            raise EmbeddingError(f"embedding failed: {failed.exceptions[0]!r}") from failed
        finally:  # отчёт упавшего прогона тоже показывает полученные векторы и потраченное время
            report.embedded += sum(1 for task in tasks if task.done() and not task.cancelled() and not task.exception())
            report.embedding_s += time.perf_counter() - started
        return [task.result() for task in tasks]

    def _check_failures(self, report: IndexReport) -> None:
        if len(report.failures) > self._options.max_failed_docs:
            raise IndexBuildError(
                f"{len(report.failures)} documents failed (bulk.max_failed_docs = {self._options.max_failed_docs})"
            )

    def _verify(self, report: IndexReport, count: int) -> None:
        self._check_failures(report)
        if report.indexed == 0:
            # Пустая таблица pages (краулер ещё не запускался) не должна заменить рабочий индекс пустым.
            raise IndexBuildError("no documents were indexed: the alias keeps its current index")
        if count != report.indexed:
            raise IndexBuildError(f"{report.index} holds {count} documents, {report.indexed} were indexed")

    async def _versions(self) -> list[int]:
        names = await self._index.list_indices(f"{self._options.alias}_v*")
        return [v for name in names if (v := parse_version(self._options.alias, name)) is not None]

    async def _delete_old_versions(self, current: str, previous: list[str]) -> list[str]:
        """Оставляет ``keep_previous`` версий для отката: сначала индексы, на которые alias указывал до этого прогона
        (более новый остаток упавшего прогона так и не был проверен), затем остальные по номеру версии."""
        alias = self._options.alias
        numbered = sorted(
            ((v, name) for name in await self._index.list_indices(f"{alias}_v*") if (v := parse_version(alias, name))),
            reverse=True,
        )
        current_version = parse_version(alias, current) or 0
        older = [name for v, name in numbered if v < current_version]  # выше: её может строить другой прогон
        ranked = [name for name in older if name in previous] + [name for name in older if name not in previous]
        doomed = ranked[self._options.keep_previous :]
        for name in doomed:
            await self._index.delete_index(name)
            _log.info("old version deleted", extra={"index": name})
        return doomed

    async def _drop_failed(self, name: str) -> None:
        # Сначала в лог: если процесс убьют во время удаления, имя остатка уже будет в логе.
        _log.warning("deleting index %s that will not serve; if this run is killed now, delete it by hand", name)
        try:
            await self._index.delete_index(name)
        except IndexerError:
            _log.exception("could not delete incomplete index %s: delete it by hand", name)


def _chunks(documents: Sequence[IndexDocument], size: int) -> list[Sequence[IndexDocument]]:
    return [documents[i : i + size] for i in range(0, len(documents), size)]
