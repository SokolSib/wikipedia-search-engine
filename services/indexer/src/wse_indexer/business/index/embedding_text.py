"""What the embedding service gets for a page (owner decision go 4, D-go4-1 B). Pure function, no IO.

all-MiniLM-L6-v2 reads only its first 256 tokens (~150-190 words): a whole article (median 3.5 thousand words) does not
fit, and the body of the assignment starts with the infobox ("Original author ... Developer ... Release ..."). The lead
paragraphs of a Wikipedia article summarize it, so the default is ``title + ". " + lead``; ``body`` (the start of the
body) is the alternative and the fallback for a page without lead paragraphs. Chunking the whole article is a go 5
candidate (eval of /semantic).
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum

from wse_indexer.business.index.html_extractor import truncate


class TextSource(StrEnum):
    LEAD = "lead"
    BODY = "body"


@dataclass(frozen=True, slots=True)
class EmbeddingTextRules:
    source: TextSource = TextSource.LEAD
    max_chars: int = 1500  # the model reads 256 tokens (~1000-1300 chars of English); the rest it cuts itself


@dataclass(frozen=True, slots=True)
class EmbeddingText:
    text: str
    from_body: bool  # the lead was asked for but the page has none


def embedding_text(title: str, lead: str | None, body: str, rules: EmbeddingTextRules) -> EmbeddingText:
    use_lead = rules.source is TextSource.LEAD and bool(lead)
    content = lead if use_lead and lead else body
    head = title.rstrip(".")  # "Washington, D.C." -> "Washington, D.C. Washington is ...", not "D.C.."
    text = f"{head}. {content}" if content else title
    return EmbeddingText(
        text=truncate(text, rules.max_chars), from_body=rules.source is TextSource.LEAD and not use_lead
    )
