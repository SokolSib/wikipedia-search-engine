"""Одна каноническая форма для каждого URL статьи, применяется до дедупликации (анализ D-go1-4).

``https://en.wikipedia.org/wiki/<Title>``, где ``<Title>`` — в форме MediaWiki: пробелы -> ``_``, повторные
``_`` схлопываются, первая буква заглавная, percent-encoding как в MediaWiki ``wfUrlencode`` (``;@$!*(),/~:``
остаются как есть). Фрагменты отбрасываются; query string, другой хост или не-статейный namespace означают
"не статья". Одна и та же функция нормализует ссылки, seed и ``<link rel="canonical">``, так что все три
сравниваются как равные.
"""

from __future__ import annotations

import re
from collections.abc import Iterable
from urllib.parse import quote, unquote, urljoin, urlsplit

ARTICLE_PREFIX = "/wiki/"
_MEDIAWIKI_SAFE = ";@$!*(),/~:"
_UNDERSCORES = re.compile(r"_+")


class UrlNormalizer:
    def __init__(self, allowed_host: str, excluded_namespaces: Iterable[str]) -> None:
        self._host = allowed_host.lower()
        self._excluded = {_namespace_key(ns) for ns in excluded_namespaces}

    def normalize(self, href: str, base_url: str | None = None) -> str | None:
        """Канонический URL статьи для ``href`` (относительно ``base_url``) или ``None``, если это не статья."""
        try:
            absolute = urljoin(base_url, href.strip()) if base_url else href.strip()
            parts = urlsplit(absolute)
        except ValueError:  # некорректный (напр. битый IPv6-литерал) -> не статья
            return None
        if parts.scheme not in {"http", "https"} or (parts.hostname or "") != self._host or parts.query:
            return None
        if not parts.path.startswith(ARTICLE_PREFIX):
            return None
        title = _title(parts.path.removeprefix(ARTICLE_PREFIX))
        if not title or self._is_excluded(title):
            return None
        return f"https://{self._host}{ARTICLE_PREFIX}{quote(title, safe=_MEDIAWIKI_SAFE)}"

    def _is_excluded(self, title: str) -> bool:
        namespace, colon, _ = title.partition(":")
        if not colon:
            return False
        key = _namespace_key(namespace)
        # "Talk" и любой "<Namespace> talk" — страницы обсуждения, а не статьи.
        return key in self._excluded or key == "talk" or key.endswith(" talk")


def _title(raw: str) -> str:
    title = _UNDERSCORES.sub("_", unquote(raw).replace(" ", "_")).strip("_")
    return title[:1].upper() + title[1:]


def _namespace_key(namespace: str) -> str:
    return namespace.replace("_", " ").strip().casefold()
