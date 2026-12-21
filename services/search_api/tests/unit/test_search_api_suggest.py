"""``/suggest`` (go 6, D-go6-15 A): тело запроса, применение исправлений опечаток, правила сервиса и HTTP-контракт."""

from __future__ import annotations

from collections.abc import Iterator

import pytest
from fastapi.testclient import TestClient
from search_api_fakes import (
    FakeSearchIndex,
    article,
    correction,
    lifespan_of,
    services,
    suggest_service,
)
from wse_search_api.api.application import create_api
from wse_search_api.business.suggest.corrections import apply_corrections
from wse_search_api.business.suggest.suggest_query_builder import CORRECTION, build_suggest_body
from wse_search_api.business.suggest.suggest_service import SuggestLimits
from wse_search_api.domain.errors import InvalidQueryError, SearchUnavailableError
from wse_search_api.domain.suggestion import CorrectionField, SuggestPage, SuggestParams


def test_body_asks_title_prefix_and_a_term_fix_in_one_search() -> None:
    body = build_suggest_body("apache luc", size=5, params=SuggestParams(), timeout_ms=500)

    assert body["query"] == {"match_bool_prefix": {"title": {"query": "apache luc", "operator": "and"}}}
    assert body["size"] == 5
    assert body["_source"] == ["title", "url"]
    assert body["timeout"] == "500ms"
    assert body["suggest"]["text"] == "apache luc"
    assert body["suggest"][CORRECTION]["term"] == {
        "field": "body",
        "suggest_mode": "missing",
        "max_edits": 2,
        "size": 1,
    }


def test_body_takes_the_correction_field_and_edits_from_params() -> None:
    params = SuggestParams(correction_field=CorrectionField.TITLE, max_edits=1)

    term = build_suggest_body("x", size=1, params=params, timeout_ms=100)["suggest"][CORRECTION]["term"]

    assert term["field"] == "title"
    assert term["max_edits"] == 1


@pytest.mark.parametrize(
    ("text", "fixes", "expected"),
    [
        ("how elasticsearh works", [correction(4, 12, "elasticsearch")], "how elasticsearch works"),
        ("serch engne", [correction(6, 5, "engine"), correction(0, 5, "search")], "search engine"),
        ("lucene", [], None),
        ("Lucene", [correction(0, 6, "lucene")], None),  # отличается только регистр: исправлять нечего
        ("abc", [correction(1, 10, "zzz")], None),  # за пределами текста: пропускается
        ("aaa bbb", [correction(0, 3, "xxx"), correction(2, 3, "yyy")], "xxx bbb"),  # перекрытие: второе пропускается
        # смещения Elasticsearch — в code unit UTF-16: эмодзи считается за 2, "distribted" начинается с 3
        ("\U0001f600 distribted", [correction(3, 10, "distributed")], "\U0001f600 distributed"),
        ("\U0001f600x", [correction(1, 2, "y")], None),  # режет суррогатную пару: пропускается
    ],
)
def test_apply_corrections(text: str, fixes: list, expected: str | None) -> None:  # type: ignore[type-arg]
    assert apply_corrections(text, fixes) == expected


@pytest.mark.parametrize(
    ("text", "fix", "typing", "expected"),
    [
        ("how elast", correction(4, 5, "east"), True, None),  # набираемый префикс не укорачивается до слова
        ("how elast", correction(4, 5, "east"), False, "how east"),  # "how elast " - слово дописано
        ("how elast", correction(4, 5, "elastic"), True, "how elastic"),
        ("elast now", correction(0, 5, "east"), True, "east now"),  # не последнее слово: уже дописанное
        ("Elasticsearh", correction(0, 12, "elasticsearch"), True, "Elasticsearch"),  # регистр пользователя сохраняется
        ("BM25 LUCEN", correction(5, 5, "lucene"), True, "BM25 LUCENE"),
    ],
)
def test_apply_corrections_to_the_word_being_typed(text: str, fix: object, typing: bool, expected: str | None) -> None:
    assert apply_corrections(text, [fix], last_word_typing=typing) == expected  # type: ignore[list-item]


async def test_service_knows_the_last_word_is_finished_by_the_trailing_space() -> None:
    page = SuggestPage(articles=(), corrections=(correction(4, 5, "east"),), took_ms=1)

    typing = await suggest_service(FakeSearchIndex(suggest_page=page)).suggest("how elast", size=None)
    finished = await suggest_service(FakeSearchIndex(suggest_page=page)).suggest("how elast ", size=None)

    assert typing.did_you_mean is None
    assert finished.did_you_mean == "how east"


async def test_short_query_is_answered_empty_without_elasticsearch() -> None:
    index = FakeSearchIndex()

    result = await suggest_service(index, limits=SuggestLimits(min_chars=2)).suggest("  a ", size=None)

    assert result.articles == ()
    assert result.did_you_mean is None
    assert index.bodies == []


async def test_articles_win_over_the_fix() -> None:
    page = SuggestPage(articles=(article("Elasticsearch"),), corrections=(correction(0, 5, "elastic"),), took_ms=1)
    index = FakeSearchIndex(suggest_page=page)

    result = await suggest_service(index).suggest("elast", size=None)

    assert [a.title for a in result.articles] == ["Elasticsearch"]
    assert result.did_you_mean is None  # слово набирается, его префикс — не опечатка


async def test_without_articles_the_fix_is_offered() -> None:
    page = SuggestPage(articles=(), corrections=(correction(0, 12, "elasticsearch"),), took_ms=1)
    index = FakeSearchIndex(suggest_page=page)

    result = await suggest_service(index).suggest("  elasticsearh ", size=3)

    assert result.did_you_mean == "elasticsearch"
    assert index.bodies[0]["suggest"]["text"] == "elasticsearh"  # нормализован до Elasticsearch
    assert index.bodies[0]["size"] == 3


@pytest.mark.parametrize("size", [0, 11])
async def test_size_out_of_range_is_rejected(size: int) -> None:
    with pytest.raises(InvalidQueryError, match="size"):
        await suggest_service(limits=SuggestLimits(max_size=10)).suggest("lucene", size=size)


async def test_too_long_query_is_rejected() -> None:
    with pytest.raises(InvalidQueryError, match="longer"):
        await suggest_service(limits=SuggestLimits(max_query_chars=5)).suggest("abcdefgh", size=None)


@pytest.fixture
def index() -> FakeSearchIndex:
    page = SuggestPage(articles=(article("Apache Lucene"), article("Apache License")), corrections=(), took_ms=1)
    return FakeSearchIndex(suggest_page=page)


@pytest.fixture
def client(index: FakeSearchIndex) -> Iterator[TestClient]:
    with TestClient(create_api(lifespan_of(services(index)), version="test")) as client:
        yield client


def test_http_contract(client: TestClient) -> None:
    response = client.get("/suggest", params={"q": "apache l"})

    assert response.status_code == 200
    assert response.json() == {
        "articles": [
            {"title": "Apache Lucene", "url": "https://en.wikipedia.org/wiki/Apache_Lucene"},
            {"title": "Apache License", "url": "https://en.wikipedia.org/wiki/Apache_License"},
        ],
        "did_you_mean": None,
    }


def test_http_empty_q_is_not_an_error(client: TestClient, index: FakeSearchIndex) -> None:
    response = client.get("/suggest", params={"q": ""})

    assert response.status_code == 200
    assert response.json() == {"articles": [], "did_you_mean": None}
    assert index.bodies == []


@pytest.mark.parametrize("params", [{"q": "x", "k": "5"}, {"q": "x", "size": "0"}, {"size": "3"}])
def test_http_bad_parameters_are_422(client: TestClient, params: dict[str, str]) -> None:
    response = client.get("/suggest", params=params)

    assert response.status_code == 422
    assert response.json()["error"]["code"] == "validation_error"


def test_http_unreachable_elasticsearch_is_503(index: FakeSearchIndex) -> None:
    index.error = SearchUnavailableError("Elasticsearch is unreachable")
    with TestClient(create_api(lifespan_of(services(index)), version="test")) as client:
        response = client.get("/suggest", params={"q": "lucene"})

    assert response.status_code == 503
    assert response.json()["error"]["code"] == "search_unavailable"
