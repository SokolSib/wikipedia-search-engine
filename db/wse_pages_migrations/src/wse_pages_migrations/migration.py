"""Базовый класс миграции (аналог FluentMigrator ``[Migration(N)]`` + ``Execute.EmbeddedScript``).

Миграция — модуль ``versions/Mg<yyyyMMddHHmmss>_<Action>_<Object>.py`` с одним одноимённым классом.
По умолчанию ``up()`` выполняет ``versions/scripts/<ClassName>.sql``; миграция данных может переопределить ``up()``.
``down()`` нет: ошибка исправляется новой миграцией вперёд.
"""

from __future__ import annotations

import hashlib
import inspect
import re
from importlib import resources
from typing import Any, ClassVar

from psycopg import AsyncConnection

NAME_PATTERN = re.compile(r"^Mg(?P<version>\d{14})_(?P<action>[A-Z][A-Za-z0-9]*)_(?P<object>[A-Z][A-Za-z0-9_]*)$")
SCRIPTS_FOLDER = "scripts"


class MigrationError(Exception):
    pass


class Migration:
    #: Одна строка: что и зачем. Хранится в ``version_info.description``.
    description: ClassVar[str] = ""

    @classmethod
    def name(cls) -> str:
        return cls.__name__

    @classmethod
    def version(cls) -> int:
        match = NAME_PATTERN.match(cls.__name__)
        if match is None:
            raise MigrationError(f"{cls.__name__}: name must be Mg<yyyyMMddHHmmss>_<Action>_<Object>")
        return int(match.group("version"))

    @classmethod
    def package(cls) -> str:
        return cls.__module__.rpartition(".")[0]

    def script(self) -> str | None:
        """Текст ``scripts/<ClassName>.sql`` рядом с модулем или ``None``."""
        node = resources.files(self.package()).joinpath(SCRIPTS_FOLDER, f"{self.name()}.sql")
        return node.read_text(encoding="utf-8") if node.is_file() else None

    def checksum(self) -> str:
        """sha256 того, что выполняет миграция, с нормализованными окончаниями строк (решение D15).

        SQL-скрипт плюс исходник класса, если ``up()`` переопределён (миграция данных может использовать скрипт
        и код вместе); миграция только из кода хеширует исходник класса.
        """
        script = self.script()
        parts = [] if script is None else [script]
        if script is None or type(self).up is not Migration.up:
            parts.append(inspect.getsource(type(self)))
        source = "\n".join(parts).replace("\r\n", "\n")
        return hashlib.sha256(source.encode("utf-8")).hexdigest()

    async def up(self, conn: AsyncConnection[Any]) -> None:
        script = self.script()
        if script is None:
            raise MigrationError(f"{self.name()}: scripts/{self.name()}.sql not found and up() is not overridden")
        # Доверенные данные пакета; несколько statement допустимы, потому что параметры не передаются.
        await conn.execute(script)
