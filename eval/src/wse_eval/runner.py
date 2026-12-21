"""Прогоняет golden set на запущенном search-api по HTTP и агрегирует метрики и задержку.

Каждый запрос отправляется ``repeat`` раз: метрики берутся из первого ответа, каждый повтор должен вернуть то же
ранжирование (RULES §7.2: baseline, запущенный дважды, даёт те же метрики), замеры задержки — все запросы
(на стороне клиента, мс). Параметры, отличные от умолчаний сервиса, отправляются как debug-переопределения
(``debug.allow_param_overrides: true``). Endpoint-ы (go 5): ``search`` (BM25, ``from``/``size``), ``semantic`` (kNN)
и ``hybrid`` (RRF) — последние два принимают ``k``.
"""

from __future__ import annotations

import time
from collections.abc import Mapping
from dataclasses import dataclass

import httpx

from wse_eval.golden import GoldenQuery, slug
from wse_eval.metrics import QueryMetrics, evaluate, mean, percentile


@dataclass(frozen=True, slots=True)
class QueryRun:
    query: GoldenQuery
    ranked: tuple[str, ...]
    metrics: QueryMetrics
    stable: bool  # каждый повтор вернул то же ранжирование


@dataclass(frozen=True, slots=True)
class EvalReport:
    label: str
    params: dict[str, str]
    k: int
    runs: tuple[QueryRun, ...]
    latencies_ms: tuple[float, ...]
    endpoint: str = "search"

    @property
    def summary(self) -> QueryMetrics:
        return mean([run.metrics for run in self.runs])

    @property
    def p50_ms(self) -> float:
        return percentile(self.latencies_ms, 50)

    @property
    def p99_ms(self) -> float:
        return percentile(self.latencies_ms, 99)

    @property
    def stable(self) -> bool:
        return all(run.stable for run in self.runs)


def run_eval(
    client: httpx.Client,
    queries: list[GoldenQuery],
    *,
    params: Mapping[str, str],
    k: int = 10,
    repeat: int = 1,
    label: str = "",
    endpoint: str = "search",
) -> EvalReport:
    if repeat < 1:
        raise ValueError("repeat must be >= 1")
    runs: list[QueryRun] = []
    latencies: list[float] = []
    for query in queries:
        rankings = []
        for _ in range(repeat):
            ranked, elapsed_ms = search(client, query.text, size=k, params=params, endpoint=endpoint)
            rankings.append(ranked)
            latencies.append(elapsed_ms)
        first = rankings[0]
        runs.append(
            QueryRun(
                query=query,
                ranked=first,
                metrics=evaluate(first, query.judgments, k),
                stable=all(ranking == first for ranking in rankings),
            )
        )
    return EvalReport(
        label=label, params=dict(params), k=k, runs=tuple(runs), latencies_ms=tuple(latencies), endpoint=endpoint
    )


ENDPOINTS = ("search", "semantic", "hybrid")
WINDOW_PARAMS = ("q", "from", "size", "k")  # задаются самим eval из --k / --depth


def check_request(params: Mapping[str, str], endpoint: str) -> None:
    """``ValueError`` до любого запроса: неизвестный endpoint или ``--param``, который сдвинул бы оцениваемое окно
    (``from=5`` оценил бы страницу 2, тогда как отчёт заявляет top K)."""
    if endpoint not in ENDPOINTS:
        raise ValueError(f"endpoint must be one of {', '.join(ENDPOINTS)}, got {endpoint!r}")
    if clash := sorted(set(params) & set(WINDOW_PARAMS)):
        raise ValueError(f"parameters {', '.join(clash)} are set by eval (--k, --depth), not by --param")


def search(
    client: httpx.Client, text: str, *, size: int, params: Mapping[str, str], endpoint: str = "search"
) -> tuple[tuple[str, ...], float]:
    check_request(params, endpoint)
    window = {"from": 0, "size": size} if endpoint == "search" else {"k": size}
    started = time.perf_counter()
    response = client.get(f"/{endpoint}", params={"q": text, **window, **params})
    elapsed_ms = (time.perf_counter() - started) * 1000
    if response.status_code != httpx.codes.OK:
        raise RuntimeError(f"{endpoint} {text!r} -> HTTP {response.status_code}: {response.text}")
    return tuple(slug(hit["url"]) for hit in response.json()["hits"]), elapsed_ms
