"""HTML of a stored page -> title and body (course HW Indexer, steps 2-3). Pure functions, no IO.

- Title: the whole text of ``h1#firstHeading`` (italic titles have no ``span.mw-page-title-main``).
- Body: text of ``body.content_selector`` (``#mw-content-text``) without ``script`` and ``style`` — owner decision
  go 2 (D-go2-4 A, "minimum of the assignment"); more selectors and whole tail sections (See also, References, …)
  can be cut by configuration. Text nodes are joined with a space (adjacent table cells and list items would glue
  otherwise), whitespace is collapsed to one line, and the space a separator leaves before punctuation is removed.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

from selectolax.lexbor import LexborHTMLParser, LexborNode

TITLE_SELECTOR = "h1#firstHeading"
# MediaWiki 1.44+: <div class="mw-heading mw-heading2"><h2 id="See_also">See also</h2>…</div>; older HTML: a bare <h2>.
_SECTION_HEADINGS = "div.mw-heading2, h2"
_SPACES = re.compile(r"\s+")
# Only when the mark ends a word: "by Elastic ." -> "by Elastic.", but "legacy .NET" keeps its space.
_SPACE_BEFORE = re.compile(r" ([.,;:!?)\]}])(?=\s|$)")
_SPACE_AFTER = re.compile(r"([(\[{]) ")


@dataclass(frozen=True, slots=True)
class ExtractionRules:
    content_selector: str = "#mw-content-text"
    exclude_selectors: tuple[str, ...] = ("script", "style")
    exclude_sections: tuple[str, ...] = ()  # level-2 section titles cut with everything up to the next one
    max_chars: int = 0  # 0 = no limit


@dataclass(frozen=True, slots=True)
class Extracted:
    title: str | None
    body: str | None  # None: the content container is missing


def extract(html: str, rules: ExtractionRules) -> Extracted:
    tree = LexborHTMLParser(html)
    return Extracted(title=extract_title(tree), body=extract_body(tree, rules))


def extract_title(tree: LexborHTMLParser) -> str | None:
    node = tree.css_first(TITLE_SELECTOR)
    if node is None:
        return None
    return normalize_text(node.text(separator=" ")) or None


def extract_body(tree: LexborHTMLParser, rules: ExtractionRules) -> str | None:
    container = tree.css_first(rules.content_selector)
    if container is None:
        return None
    doomed = [node for selector in rules.exclude_selectors for node in container.css(selector)]
    if rules.exclude_sections:
        doomed += _section_nodes(container, {title.casefold() for title in rules.exclude_sections})
    _remove(doomed)
    return _truncate(normalize_text(container.text(separator=" ")), rules.max_chars)


def normalize_text(text: str) -> str:
    """One line: whitespace runs -> one space; no space before ``.,;:!?)]}`` ending a word, none after ``([{``."""
    line = _SPACES.sub(" ", text).strip()
    return _SPACE_AFTER.sub(r"\1", _SPACE_BEFORE.sub(r"\1", line))


def _section_nodes(container: LexborNode, titles: set[str]) -> list[LexborNode]:
    """A matching level-2 heading and its following siblings up to the next level-2 heading."""
    found: list[LexborNode] = []
    for heading in container.css(_SECTION_HEADINGS):
        if heading.tag == "h2" and _is_wrapped_heading(heading):
            continue  # handled through its wrapper div
        # Real markup: <div class="mw-heading2"><h2>See also</h2><span class="mw-editsection">[edit]</span></div> —
        # compare the h2 text only.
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
    """Decompose only the outermost nodes: a node inside an already removed subtree must not be touched again."""
    marked = {node.mem_id for node in nodes}
    outermost: dict[int, LexborNode] = {}
    for node in nodes:  # first pass only reads the tree
        parent = node.parent
        while parent is not None and parent.mem_id not in marked:
            parent = parent.parent
        if parent is None:
            outermost[node.mem_id] = node
    for node in outermost.values():  # disjoint subtrees: safe to free in any order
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


def _truncate(text: str, max_chars: int) -> str:
    if not max_chars or len(text) <= max_chars:
        return text
    if text[max_chars] == " ":
        return text[:max_chars]
    cut = text[:max_chars]
    space = cut.rfind(" ")
    return cut[:space] if space > 0 else cut
