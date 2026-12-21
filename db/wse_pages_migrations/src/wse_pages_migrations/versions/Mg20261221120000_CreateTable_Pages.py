"""Таблица ``pages``: скачанные страницы Википедии, источник истины для индексатора (ДЗ курса "Web Crawler")."""

from __future__ import annotations

from typing import ClassVar

from wse_pages_migrations.migration import Migration


class Mg20261221120000_CreateTable_Pages(Migration):
    description: ClassVar[str] = "Create table pages (crawler output, columns exactly as in the course assignment)"
