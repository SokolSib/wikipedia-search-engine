"""Что бизнес-слою можно знать о БД: только то, что работу можно объединить в транзакцию."""

from __future__ import annotations

from contextlib import AbstractAsyncContextManager
from typing import Protocol


class UnitOfWork(Protocol):
    """``async with uow.transaction(): ...`` — каждый вызов DAO внутри идёт через одно соединение, одну транзакцию.

    Транзакция принадлежит задаче, которая её открыла: не распараллеливайте внутри вызовы DAO через ``asyncio.gather``.
    """

    def transaction(self) -> AbstractAsyncContextManager[None]: ...
