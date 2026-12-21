"""Бизнес-сервис: валидация -> нормализация -> запрос -> индекс (fake), лимиты из конфигурации."""

from __future__ import annotations

import pytest
from search_api_fakes import FakeSearchIndex, hit, service
from wse_search_api.business.search.search_service import SearchLimits
from wse_search_api.domain.errors import InvalidQueryError, ResultWindowExceededError, SearchTimeoutError
from wse_search_api.domain.query import Bm25Params
from wse_search_api.domain.result import SearchPage


async def test_search_returns_hits_and_the_page() -> None:
    index = FakeSearchIndex(page=SearchPage(hits=(hit("Elasticsearch", 16.3), hit("Kibana", 3.7)), total=17, took_ms=3))
    result = await service(index).search("  elasticsearch ", offset=0, size=None)
    assert [h.title for h in result.hits] == ["Elasticsearch", "Kibana"]
    assert (result.total, result.offset, result.size) == (17, 0, 10)  # size по умолчанию из лимитов
    assert index.bodies[0]["query"]["multi_match"]["query"] == "elasticsearch"  # нормализован


async def test_size_and_from_reach_elasticsearch() -> None:
    index = FakeSearchIndex()
    await service(index).search("q", offset=10, size=5)
    assert (index.bodies[0]["from"], index.bodies[0]["size"]) == (10, 5)


@pytest.mark.parametrize(
    ("text", "offset", "size", "message"),
    [
        (" \t ", 0, 10, "non-space"),
        ("x" * 257, 0, 10, "longer than 256"),
        (" ".join(["w"] * 33), 0, 10, "33 terms"),
        ("q", -1, 10, "from"),
        ("q", 0, 0, "size"),
        ("q", 0, 51, "size"),
    ],
)
async def test_invalid_requests_are_rejected_before_elasticsearch(
    text: str, offset: int, size: int, message: str
) -> None:
    index = FakeSearchIndex()
    with pytest.raises(InvalidQueryError, match=message):
        await service(index).search(text, offset=offset, size=size)
    assert index.bodies == []


async def test_deep_paging_beyond_the_window_is_a_business_error() -> None:
    svc = service(limits=SearchLimits(max_window=10_000))
    await svc.search("q", offset=9_990, size=10)  # ровно на границе окна: разрешено
    with pytest.raises(ResultWindowExceededError, match="10001"):
        await svc.search("q", offset=9_991, size=10)


async def test_limits_come_from_configuration() -> None:
    svc = service(limits=SearchLimits(max_query_chars=5, max_size=3, default_size=2))
    assert (await svc.search("abc", offset=0, size=None)).size == 2
    with pytest.raises(InvalidQueryError):
        await svc.search("abcdef", offset=0, size=None)
    with pytest.raises(InvalidQueryError):
        await svc.search("abc", offset=0, size=4)


async def test_debug_parameters_need_debug_mode() -> None:
    with pytest.raises(InvalidQueryError, match="disabled"):
        await service().search("q", offset=0, size=1, overrides={"title_boost": 5.0})
    with pytest.raises(InvalidQueryError, match="disabled"):
        await service().search("q", offset=0, size=1, explain=True)


async def test_debug_overrides_change_only_this_request() -> None:
    index = FakeSearchIndex()
    svc = service(index, debug=True)
    await svc.search("q", offset=0, size=1, overrides={"title_boost": 5.0}, explain=True)
    await svc.search("q", offset=0, size=1)
    assert index.bodies[0]["query"]["multi_match"]["fields"] == ["title^5", "body^1"]
    assert index.bodies[0]["explain"] is True
    assert index.bodies[1]["query"]["multi_match"]["fields"] == ["title^3", "body^1"]
    assert svc.defaults == Bm25Params()


async def test_override_values_are_coerced_to_parameter_types() -> None:
    index = FakeSearchIndex()
    await service(index, debug=True).search(
        "a b", offset=0, size=1, overrides={"operator": "and", "type": "most_fields", "title_boost": "2"}
    )
    multi_match = index.bodies[0]["query"]["multi_match"]
    assert (multi_match["operator"], multi_match["type"], multi_match["fields"][0]) == ("and", "most_fields", "title^2")


@pytest.mark.parametrize("overrides", [{"operator": "xor"}, {"title_boost": "big"}, {"explain": True}, {"type": None}])
async def test_bad_override_values_are_422_not_500(overrides: dict[str, object]) -> None:
    with pytest.raises(InvalidQueryError):
        await service(debug=True).search("q", offset=0, size=1, overrides=overrides)


async def test_query_too_many_terms_counts_hyphenated_words() -> None:
    with pytest.raises(InvalidQueryError, match="terms"):
        await service(limits=SearchLimits(max_query_terms=3)).search("a-b-c-d", offset=0, size=1)


async def test_unknown_override_is_rejected() -> None:
    with pytest.raises(InvalidQueryError, match="unknown"):
        await service(debug=True).search("q", offset=0, size=1, overrides={"k1": 2})


async def test_index_errors_pass_through() -> None:
    with pytest.raises(SearchTimeoutError):
        await service(FakeSearchIndex(error=SearchTimeoutError("slow"))).search("q", offset=0, size=1)
