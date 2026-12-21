"""SQL живёт в файлах ``.sql``, поставляемых внутри пакета (аналог EmbeddedResource в .NET)."""

from __future__ import annotations

from dataclasses import dataclass
from importlib import resources
from importlib.resources.abc import Traversable


class SqlScriptNotFoundError(FileNotFoundError):
    pass


@dataclass(frozen=True, slots=True)
class SqlScript:
    name: str  # путь относительно папки скриптов, напр. ``reading/get_page_by_url.sql``
    text: str


class SqlScriptReader:
    """Читает ``<package>/<folder>/<name>`` через ``importlib.resources``: работает из исходников, wheel и zip."""

    def __init__(self, package: str, folder: str = "scripts") -> None:
        self._package = package
        self._folder = folder
        self._cache: dict[str, SqlScript] = {}

    def read(self, name: str) -> SqlScript:
        if name not in self._cache:
            node = self._root().joinpath(*name.split("/"))
            if not node.is_file():
                raise SqlScriptNotFoundError(f"{self._package}/{self._folder}/{name}: SQL script not found in package")
            self._cache[name] = SqlScript(name=name, text=node.read_text(encoding="utf-8"))
        return self._cache[name]

    def names(self) -> list[str]:
        """Все ``.sql`` в папке (для тестов: каждый скрипт используется и попадает в пакет)."""
        root = self._root()
        return sorted(_walk(root, "")) if root.is_dir() else []

    def _root(self) -> Traversable:
        return resources.files(self._package).joinpath(self._folder)


def _walk(node: Traversable, prefix: str) -> list[str]:
    found: list[str] = []
    for child in node.iterdir():
        if child.is_dir():
            found.extend(_walk(child, f"{prefix}{child.name}/"))
        elif child.name.endswith(".sql"):
            found.append(f"{prefix}{child.name}")
    return found
