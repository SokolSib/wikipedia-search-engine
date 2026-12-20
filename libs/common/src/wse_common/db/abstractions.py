"""What the business layer may know about the database: only that work can be grouped into a transaction."""

from __future__ import annotations

from contextlib import AbstractAsyncContextManager
from typing import Protocol


class UnitOfWork(Protocol):
    """``async with uow.transaction(): ...`` — every DAO call inside runs on one connection, one transaction.

    A transaction belongs to the task that opened it: do not fan out DAO calls with ``asyncio.gather`` inside it.
    """

    def transaction(self) -> AbstractAsyncContextManager[None]: ...
