"""Find migrations in ``versions/`` and check the conventions before anything touches the database."""

from __future__ import annotations

import pkgutil
from importlib import import_module, resources

from wse_pages_migrations.migration import NAME_PATTERN, SCRIPTS_FOLDER, Migration, MigrationError

DEFAULT_PACKAGE = "wse_pages_migrations.versions"


def discover(package: str = DEFAULT_PACKAGE) -> list[Migration]:
    """All migrations of ``package`` ordered by version.

    ``versions/`` is flat (go-0 decision D13): one module per migration, scripts in ``versions/scripts/``.
    Errors are raised together: nested package, bad module name, module without a class of the same name,
    module that fails to import, class not derived from ``Migration``, empty description, duplicate version, ``.sql`` without a class.
    """
    root = import_module(package)
    problems: list[str] = []
    migrations: list[Migration] = []

    for info in pkgutil.iter_modules(root.__path__, prefix=f"{package}."):
        short = info.name.rpartition(".")[2]
        if info.ispkg:
            problems.append(f"{info.name}: no sub-packages, migrations live directly in {package}")
        elif not NAME_PATTERN.match(short):
            problems.append(f"{info.name}: module name must be Mg<yyyyMMddHHmmss>_<Action>_<Object>")
        else:
            try:
                module = import_module(info.name)
            except Exception as exc:  # noqa: BLE001 — report every broken module together with other problems
                problems.append(f"{info.name}: cannot import: {type(exc).__name__}: {exc}")
                continue
            cls = getattr(module, short, None)
            if not (isinstance(cls, type) and issubclass(cls, Migration)):
                problems.append(f"{info.name}: must define class {short}(Migration)")
            elif not cls.description.strip():
                problems.append(f"{short}: description is empty")
            else:
                migrations.append(cls())

    problems.extend(_duplicate_versions(migrations))
    problems.extend(_orphan_scripts(package, {m.name() for m in migrations}))
    if problems:
        raise MigrationError("invalid migrations:\n  " + "\n  ".join(sorted(problems)))
    return sorted(migrations, key=lambda m: m.version())


def _duplicate_versions(migrations: list[Migration]) -> list[str]:
    seen: dict[int, str] = {}
    problems: list[str] = []
    for migration in migrations:
        if (previous := seen.get(migration.version())) is not None:
            problems.append(f"{migration.name()}: version {migration.version()} already used by {previous}")
        seen[migration.version()] = migration.name()
    return problems


def _orphan_scripts(package: str, names: set[str]) -> list[str]:
    scripts = resources.files(package).joinpath(SCRIPTS_FOLDER)
    if not scripts.is_dir():
        return []
    return [
        f"{package}/{SCRIPTS_FOLDER}/{node.name}: no migration class with this name"
        for node in scripts.iterdir()
        if node.name.endswith(".sql") and node.name.removesuffix(".sql") not in names
    ]
