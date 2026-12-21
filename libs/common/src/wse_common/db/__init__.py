"""Доступ к PostgreSQL: явный SQL из файлов пакета, async-пул, транзакциями владеет бизнес-слой."""

from wse_common.db.abstractions import UnitOfWork
from wse_common.db.conninfo import make_conninfo
from wse_common.db.executor import DbExecutor
from wse_common.db.sql_reader import SqlScript, SqlScriptNotFoundError, SqlScriptReader

__all__ = ["DbExecutor", "SqlScript", "SqlScriptNotFoundError", "SqlScriptReader", "UnitOfWork", "make_conninfo"]
