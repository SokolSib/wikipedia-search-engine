"""HTML сохранённой страницы -> title и body (ДЗ курса Indexer, шаги 2-3). Чистые функции, без IO.

- Title: весь текст ``h1#firstHeading`` (у курсивных заголовков нет ``span.mw-page-title-main``), его текстовые узлы
  склеены как есть, пробелы схлопнуты — так краулер хранит ``pages.title``, поэтому ``<i>X</i>-Men`` — это "X-Men".
- Body: текст ``body.content_selector`` (``#mw-content-text``) без ``script`` и ``style`` — решение владельца
  go 2 (D-go2-4 A, "минимум задания"); дополнительные селекторы и целые хвостовые разделы (See also, References, …)
  можно вырезать конфигурацией. Текстовые узлы соединяются пробелом (иначе соседние ячейки таблиц и пункты списков
  слиплись бы), пробелы схлопываются в одну строку, а пробел, который разделитель оставляет перед пунктуацией,
  удаляется.
- Lead (go 4, текст для вектора, D-go4-1 B): абзацы до первого заголовка раздела — в Parsoid HTML, который отдаёт
  Wikipedia, это первая ``<section>`` из ``.mw-parser-output``, в классическом HTML — ``<p>`` до первого ``h2``.
  Знаки сносок (``[1]``) убираются только из lead; в body они остаются (D-go2-4 A).
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from selectolax.lexbor import LexborHTMLParser, LexborNode

TITLE_SELECTOR = "h1#firstHeading"
# MediaWiki 1.44+: <div class="mw-heading mw-heading2"><h2 id="See_also">See also</h2>…</div>; старый HTML:
# голый <h2>.
_SECTION_HEADINGS = "div.mw-heading2, h2"
_SPACES = re.compile(r"\s+")
# Только когда знак завершает слово: "by Elastic ." -> "by Elastic.", а у "legacy .NET" пробел остаётся.
_SPACE_BEFORE = re.compile(r" ([.,;:!?)\]}])(?=\s|$)")
_SPACE_AFTER = re.compile(r"([(\[{]) ")
_PARSER_OUTPUT = ".mw-parser-output"
# Сноски [1], служебные inline-теги [citation needed], координаты: не текст статьи.
_LEAD_NOISE = (
    "sup.reference, sup.mw-ref, .mw-ref, sup.noprint, .Inline-Template, #coordinates, .geo-inline-hidden, "
    "style, script, .mw-empty-elt"
)


@dataclass(frozen=True, slots=True)
class ExtractionRules:
    content_selector: str = "#mw-content-text"
    exclude_selectors: tuple[str, ...] = ("script", "style")
    exclude_sections: tuple[str, ...] = ()  # заголовки разделов 2-го уровня, вырезаются со всем до следующего
    max_chars: int = 0  # 0 = без лимита


@dataclass(frozen=True, slots=True)
class Extracted:
    title: str | None
    body: str | None  # None: нет контейнера контента
    lead: str | None = None  # None: нет абзаца до первого раздела


def extract(html: str, rules: ExtractionRules) -> Extracted:
    tree = LexborHTMLParser(html)
    lead = extract_lead(tree, rules)  # до body: extract_body удаляет узлы из дерева
    return Extracted(title=extract_title(tree), body=extract_body(tree, rules), lead=lead)


def extract_title(tree: LexborHTMLParser) -> str | None:
    node = tree.css_first(TITLE_SELECTOR)
    if node is None:
        return None
    # Без разделителя: "<i>X</i>-Men" должно остаться "X-Men" (в заголовке нет ячеек и пунктов списков, которые
    # надо разделять). Та же нормализация, что в page_parser краулера, поэтому h1 и pages.title совпадают
    # при сравнении (title_mismatches).
    return " ".join(node.text(separator="").split()) or None


def extract_body(tree: LexborHTMLParser, rules: ExtractionRules) -> str | None:
    container = tree.css_first(rules.content_selector)
    if container is None:
        return None
    doomed = [node for selector in rules.exclude_selectors for node in container.css(selector)]
    if rules.exclude_sections:
        doomed += _section_nodes(container, {title.casefold() for title in rules.exclude_sections})
    _remove(doomed)
    return truncate(normalize_text(container.text(separator=" ")), rules.max_chars)


def extract_lead(tree: LexborHTMLParser, rules: ExtractionRules) -> str | None:
    container = tree.css_first(rules.content_selector)
    if container is None:
        return None
    root = container.css_first(_PARSER_OUTPUT) or container
    paragraphs = [_paragraph_text(node) for node in _lead_paragraphs(root)]
    lead = " ".join(text for text in paragraphs if text)
    return lead or None


def _lead_paragraphs(root: LexborNode) -> list[LexborNode]:
    children = list(root.iter())
    first_section = next((child for child in children if child.tag == "section"), None)
    if first_section is not None:  # Parsoid: <section> на каждый заголовок, первая — это lead
        return [child for child in first_section.iter() if child.tag == "p"]
    lead: list[LexborNode] = []
    for child in children:  # классический HTML: соседи до первого заголовка 2-го уровня
        if _is_section_heading(child):
            break
        if child.tag == "p":
            lead.append(child)
    return lead


def _paragraph_text(node: LexborNode) -> str:
    copy = LexborHTMLParser(node.html or "")  # отдельное дерево: в body остаются узлы, выброшенные здесь
    _remove(list(copy.css(_LEAD_NOISE)))
    for line_break in copy.css("br"):
        line_break.replace_with(" ")
    root = copy.body
    # Внутри одного абзаца текстовые узлы склеиваются как есть: "<b>Wiki</b>pedia", "<a>open</a>-source",
    # "<a>X</a>'s" должны остаться словами (body соединяет узлы пробелом ради ячеек таблиц и пунктов списков;
    # в абзаце их нет).
    return normalize_text(root.text(separator="")) if root is not None else ""


def normalize_text(text: str) -> str:
    """Одна строка: серии пробелов -> один пробел; нет пробела перед ``.,;:!?)]}`` в конце слова и после ``([{``."""
    line = _SPACES.sub(" ", text).strip()
    return _SPACE_AFTER.sub(r"\1", _SPACE_BEFORE.sub(r"\1", line))


def _section_nodes(container: LexborNode, titles: set[str]) -> list[LexborNode]:
    """Подходящий заголовок 2-го уровня и следующие за ним соседи до следующего заголовка 2-го уровня."""
    found: list[LexborNode] = []
    for heading in container.css(_SECTION_HEADINGS):
        if heading.tag == "h2" and _is_wrapped_heading(heading):
            continue  # обрабатывается через обёртку div
        # Реальная разметка: <div class="mw-heading2"><h2>See also</h2><span class="mw-editsection">[edit]</span></div>
        # — сравниваем только текст h2.
        title_node = heading.css_first("h2") if heading.tag == "div" else heading
        if title_node is None or normalize_text(title_node.text(separator=" ")).casefold() not in titles:
            continue
        found.append(heading)
        sibling = heading.next
        while sibling is not None and not _is_section_heading(sibling):
            found.append(sibling)
            sibling = sibling.next
    return found


def _remove(nodes: list[LexborNode]) -> None:
    """Удаляет только самые внешние узлы: узел внутри уже удалённого поддерева повторно трогать нельзя."""
    marked = {node.mem_id for node in nodes}
    outermost: dict[int, LexborNode] = {}
    for node in nodes:  # первый проход только читает дерево
        parent = node.parent
        while parent is not None and parent.mem_id not in marked:
            parent = parent.parent
        if parent is None:
            outermost[node.mem_id] = node
    for node in outermost.values():  # непересекающиеся поддеревья: освобождать можно в любом порядке
        node.decompose()


def _is_wrapped_heading(node: LexborNode) -> bool:
    parent = node.parent
    return (
        parent is not None and parent.tag == "div" and "mw-heading2" in (parent.attributes.get("class") or "").split()
    )


def _is_section_heading(node: LexborNode) -> bool:
    if node.tag == "h2":
        return True
    return node.tag == "div" and "mw-heading2" in (node.attributes.get("class") or "").split()


def truncate(text: str, max_chars: int) -> str:
    """Не больше ``max_chars`` символов, обрезка по границе слова, если она есть; 0 = без лимита."""
    if not max_chars or len(text) <= max_chars:
        return text
    if text[max_chars] == " ":
        return text[:max_chars]
    cut = text[:max_chars]
    space = cut.rfind(" ")
    return cut[:space] if space > 0 else cut
