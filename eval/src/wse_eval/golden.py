"""Golden set ``eval/queries.yaml``: запросы с градуированными оценками (правила: ``eval/README.md``)."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any
from urllib.parse import unquote, urlsplit

import yaml

WIKI_PREFIX = "/wiki/"


@dataclass(frozen=True, slots=True)
class GoldenQuery:
    id: str
    text: str
    kind: str
    judgments: dict[str, int]  # slug статьи -> оценка 0..2


def slug(url: str) -> str:
    """``https://en.wikipedia.org/wiki/Apache_Lucene`` -> ``Apache_Lucene`` (id, который используют оценки)."""
    path = urlsplit(url).path
    if not path.startswith(WIKI_PREFIX):
        raise ValueError(f"not a Wikipedia article URL: {url}")
    return unquote(path.removeprefix(WIKI_PREFIX))


def load_golden(path: Path) -> list[GoldenQuery]:
    data: dict[str, Any] = yaml.safe_load(path.read_text("utf-8"))
    queries = [_query(item) for item in data["queries"]]
    ids = [query.id for query in queries]
    if len(ids) != len(set(ids)):
        raise ValueError(f"{path}: duplicate query ids")
    return queries


def _query(item: dict[str, Any]) -> GoldenQuery:
    judgments = {str(doc): int(grade) for doc, grade in (item.get("judgments") or {}).items()}
    if bad := {doc: grade for doc, grade in judgments.items() if grade not in {0, 1, 2}}:
        raise ValueError(f"query {item['id']}: grades must be 0, 1 or 2: {bad}")
    if not any(grade > 0 for grade in judgments.values()):
        raise ValueError(f"query {item['id']}: at least one document must have grade 1 or 2")
    return GoldenQuery(id=str(item["id"]), text=str(item["text"]), kind=str(item["kind"]), judgments=judgments)
