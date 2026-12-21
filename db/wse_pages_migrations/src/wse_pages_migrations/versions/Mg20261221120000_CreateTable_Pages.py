"""Table ``pages``: downloaded Wikipedia pages, the source of truth for the indexer (course HW "Web Crawler")."""

from __future__ import annotations

from typing import ClassVar

from wse_pages_migrations.migration import Migration


class Mg20261221120000_CreateTable_Pages(Migration):
    description: ClassVar[str] = "Create table pages (crawler output, columns exactly as in the course assignment)"
