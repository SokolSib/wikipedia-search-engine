"""Base class of a migration (analogue of FluentMigrator ``[Migration(N)]`` + ``Execute.EmbeddedScript``).

A migration is a module ``versions/Mg<yyyyMMddHHmmss>_<Action>_<Object>.py`` with one class of the same
name. By default ``up()`` runs ``versions/scripts/<ClassName>.sql``; a data migration may override ``up()``.
There is no ``down()``: a mistake is fixed by a new migration forward.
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
    #: One line: what and why. Stored in ``version_info.description``.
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
        """Text of ``scripts/<ClassName>.sql`` next to the module, or ``None``."""
        node = resources.files(self.package()).joinpath(SCRIPTS_FOLDER, f"{self.name()}.sql")
        return node.read_text(encoding="utf-8") if node.is_file() else None

    def checksum(self) -> str:
        """sha256 of what the migration executes, line endings normalised (decision D15).

        The SQL script, plus the class source when ``up()`` is overridden (a data migration may use the script
        and code together); a code-only migration hashes the class source.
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
        # Trusted package data; several statements are allowed because no parameters are passed.
        await conn.execute(script)
