"""Ошибки индексатора: каждая завершает прогон (exit code 1); alias продолжает указывать на предыдущий индекс."""

from __future__ import annotations


class IndexerError(Exception):
    """Прогон не может продолжаться."""


class IndexerBusyError(IndexerError):
    """Lock держит другой прогон индексатора: два прогона гонялись бы за номер версии и alias."""


class AliasTakenError(IndexerError):
    """Имя alias уже занято конкретным индексом (не alias), например созданным руками через ``PUT wiki_pages``."""


class IndexBuildError(IndexerError):
    """Новый индекс неполон (сбои bulk, расхождение count, не готов, схема потеряна): он удаляется, alias не трогается."""


class AliasSwitchRejectedError(IndexerError):
    """Elasticsearch отклонил атомарную смену alias (например, alias сдвинулся с начала прогона): ничего не изменено."""


class SearchIndexUnavailableError(IndexerError):
    """Elasticsearch недоступен или ответил неожиданной ошибкой."""


class EmbeddingUnavailableError(IndexerError):
    """embedding-service недоступен, не стал готов вовремя или не ответил за timeout."""


class EmbeddingError(IndexerError):
    """embedding-service отклонил текст или упал, либо у вектора не тот размер (модель != mapping)."""
