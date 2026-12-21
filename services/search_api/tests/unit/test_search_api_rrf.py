"""Reciprocal rank fusion (урок 6): только позиции, веса, стабильные равенства."""

from __future__ import annotations

import pytest
from search_api_fakes import hit
from wse_search_api.business.hybrid.rrf import Ranking, fuse


def test_a_document_in_both_lists_sums_both_contributions() -> None:
    lexical = [hit("A", 30.0), hit("B", 20.0)]
    semantic = [hit("B", 0.9), hit("C", 0.8)]

    fused = fuse([Ranking(lexical, 1.0), Ranking(semantic, 1.0)], rank_constant=60, limit=10)

    assert [item.title for item in fused] == ["B", "A", "C"]
    assert fused[0].score == pytest.approx(1 / 62 + 1 / 61)
    assert fused[1].score == pytest.approx(1 / 61)
    assert fused[2].score == pytest.approx(1 / 62)


def test_raw_scores_do_not_matter() -> None:
    lexical = [hit("A", 1000.0), hit("B", 0.001)]
    fused = fuse([Ranking(lexical, 1.0)], rank_constant=60, limit=10)
    assert [item.score for item in fused] == pytest.approx([1 / 61, 1 / 62])


def test_weights_scale_a_list_and_zero_turns_it_off() -> None:
    lexical = [hit("A", 1.0)]
    semantic = [hit("B", 1.0)]

    weighted = fuse([Ranking(lexical, 1.0), Ranking(semantic, 2.0)], rank_constant=60, limit=10)
    assert [item.title for item in weighted] == ["B", "A"]

    only_lexical = fuse([Ranking(lexical, 1.0), Ranking(semantic, 0.0)], rank_constant=60, limit=10)
    assert [item.title for item in only_lexical] == ["A"]


def test_a_branch_turned_off_does_not_touch_the_tie_break() -> None:
    # Z и B равны на ранге 2 (B выигрывает по url); Z на ранге 1 в списке с весом 0 не должен
    # выиграть это равенство за Z
    lists = [Ranking([hit("X", 1.0), hit("Z", 1.0)], 1.0), Ranking([hit("Y", 1.0), hit("B", 1.0)], 1.0)]
    fused = fuse([*lists, Ranking([hit("Z", 1.0)], 0.0)], rank_constant=60, limit=10)
    assert [item.title for item in fused] == ["X", "Y", "B", "Z"]


def test_ties_go_to_the_best_rank_then_the_url() -> None:
    fused = fuse([Ranking([hit("Z", 1.0)], 1.0), Ranking([hit("A", 1.0)], 1.0)], rank_constant=60, limit=10)
    assert [item.title for item in fused] == ["A", "Z"]  # тот же ранг 1, тот же score: по url

    # c = 0: Z получает 2 / 2 на ранге 2, A — 1 / 1 на ранге 1, у обоих ровно 1.0; лучший ранг важнее url
    weighted = fuse(
        [Ranking([hit("B", 1.0), hit("Z", 1.0)], 2.0), Ranking([hit("A", 1.0)], 1.0)], rank_constant=0, limit=10
    )
    assert [(item.title, item.score) for item in weighted] == [("B", 2.0), ("A", 1.0), ("Z", 1.0)]


def test_limit_cuts_the_top() -> None:
    fused = fuse([Ranking([hit(name, 1.0) for name in "ABCDE"], 1.0)], rank_constant=1, limit=2)
    assert [item.title for item in fused] == ["A", "B"]
