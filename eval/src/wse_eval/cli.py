"""``python -m wse_eval`` — evaluate search quality against a running search-api.

    run   — metrics of the golden set for one configuration (``--endpoint``, defaults of the service + ``--param``)
    pool  — union of the top ``--depth`` hits of several configurations per query: candidates for judging;
            a configuration may name its endpoint: ``--param-set "endpoint=semantic"``

Exit codes: 0 — done; 1 — search-api unreachable or answered with an error; 2 — bad arguments or golden set.
"""

from __future__ import annotations

import argparse
import json
import sys
from collections.abc import Sequence
from pathlib import Path

import httpx
import yaml

from wse_eval.golden import load_golden
from wse_eval.runner import ENDPOINTS, EvalReport, check_request, run_eval, search

DEFAULT_QUERIES = Path("eval/queries.yaml")


def main(argv: Sequence[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    try:
        queries = load_golden(args.queries)
        params_sets = [_params(raw) for raw in (args.param_set or [""])] if args.command == "pool" else []
        params = _params(",".join(args.param or [])) if args.command == "run" else {}
        # bad arguments are exit code 2 before any request, not "search-api unreachable" (1) halfway through a pool
        if args.command == "run":
            if "endpoint" in params:  # pool reads it from --param-set; here it would go to search-api as a query param
                raise ValueError("set the endpoint with --endpoint, not --param endpoint=...")
            check_request(params, args.endpoint)
        for params_set in params_sets:
            overrides = dict(params_set)
            check_request(overrides, overrides.pop("endpoint", "search"))
    except (OSError, ValueError, KeyError, yaml.YAMLError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    try:
        with httpx.Client(base_url=args.api, timeout=args.timeout) as client:
            if args.command == "run":
                report = run_eval(
                    client,
                    queries,
                    params=params,
                    k=args.k,
                    repeat=args.repeat,
                    label=args.label,
                    endpoint=args.endpoint,
                )
                _print_report(report, per_query=args.per_query)
                if args.out:
                    args.out.parent.mkdir(parents=True, exist_ok=True)
                    args.out.write_text(json.dumps(_report_json(report), ensure_ascii=False, indent=2), "utf-8")
            else:
                pool: dict[str, list[str]] = {}
                for query in queries:
                    found: dict[str, None] = {}
                    for params_set in params_sets:
                        overrides = dict(params_set)
                        endpoint = overrides.pop("endpoint", "search")
                        ranked, _ = search(client, query.text, size=args.depth, params=overrides, endpoint=endpoint)
                        found.update(dict.fromkeys(ranked))
                    pool[query.id] = list(found)
                print(yaml.safe_dump(pool, allow_unicode=True, sort_keys=False))
    except (httpx.HTTPError, RuntimeError, ValueError) as exc:  # ValueError: a hit URL is not a /wiki/ page
        print(f"error: {exc}", file=sys.stderr)
        return 1
    except KeyError as exc:  # 200 with another body: not search-api, or an incompatible version of it
        print(f"error: the search-api answer has no field {exc}: is --api a search-api?", file=sys.stderr)
        return 1
    return 0


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="python -m wse_eval", description="Search quality evaluation")
    sub = parser.add_subparsers(dest="command", required=True)
    for name in ("run", "pool"):
        command = sub.add_parser(name)
        command.add_argument("--api", default="http://localhost:8000", help="search-api base URL")
        command.add_argument("--queries", type=Path, default=DEFAULT_QUERIES, help="golden set YAML")
        command.add_argument("--timeout", type=float, default=10.0, help="HTTP timeout, s")
    run = sub.choices["run"]
    run.add_argument("--endpoint", choices=ENDPOINTS, default="search", help="search (BM25), semantic (kNN), hybrid")
    run.add_argument("--param", action="append", help="override key=value (needs debug mode), repeatable")
    run.add_argument(
        "--k", type=int, default=10, choices=range(1, 51), metavar="1..50", help="cutoff (search-api max page)"
    )
    run.add_argument(
        "--repeat", type=_positive, default=1, help="requests per query: stability check and latency samples"
    )
    run.add_argument("--label", default="", help="name of the configuration in the report")
    run.add_argument("--out", type=Path, help="write the full report as JSON")
    run.add_argument("--per-query", action="store_true", help="print metrics of every query")
    pool = sub.choices["pool"]
    pool.add_argument("--param-set", action="append", help="one configuration: key=value,key=value; repeatable")
    pool.add_argument(
        "--depth", type=int, default=20, choices=range(1, 51), metavar="1..50", help="top hits per configuration"
    )
    return parser


def _positive(raw: str) -> int:
    value = int(raw)
    if value < 1:
        raise argparse.ArgumentTypeError(f"must be >= 1, got {value}")  # argparse exits with 2: a bad argument
    return value


def _params(raw: str) -> dict[str, str]:
    params: dict[str, str] = {}
    for pair in filter(None, (part.strip() for part in raw.split(","))):
        key, sep, value = pair.partition("=")
        if not sep or not key:
            raise ValueError(f"expected key=value, got {pair!r}")
        params[key.strip()] = value.strip()
    return params


def _print_report(report: EvalReport, *, per_query: bool) -> None:
    s, k = report.summary, report.k
    print(f"| config | nDCG@{k} | MRR@{k} | Recall@{k} | P@{k} | P50 ms | P99 ms | stable |")
    print("|---|---|---|---|---|---|---|---|")
    print(
        f"| {report.label or _describe(report.endpoint, report.params)} | {s.ndcg:.3f} | {s.mrr:.3f} | {s.recall:.3f} | "
        f"{s.precision:.3f} | {report.p50_ms:.1f} | {report.p99_ms:.1f} | {'yes' if report.stable else 'NO'} |"
    )
    if per_query:
        print(f"\n| id | query | nDCG@{k} | RR | Recall@{k} | P@{k} | top-3 |")
        print("|---|---|---|---|---|---|---|")
        for run in report.runs:
            m = run.metrics
            print(
                f"| {run.query.id} | {run.query.text} | {m.ndcg:.3f} | {m.mrr:.3f} | {m.recall:.3f} | "
                f"{m.precision:.3f} | {', '.join(run.ranked[:3])} |"
            )


def _describe(endpoint: str, params: dict[str, str]) -> str:
    return f"{endpoint}: " + (", ".join(f"{key}={value}" for key, value in params.items()) or "defaults")


def _report_json(report: EvalReport) -> dict[str, object]:
    s = report.summary
    return {
        "label": report.label,
        "endpoint": report.endpoint,
        "params": report.params,
        "k": report.k,
        "summary": {"ndcg": s.ndcg, "mrr": s.mrr, "recall": s.recall, "precision": s.precision},
        "latency_ms": {"p50": report.p50_ms, "p99": report.p99_ms, "samples": len(report.latencies_ms)},
        "stable": report.stable,
        "queries": [
            {
                "id": run.query.id,
                "text": run.query.text,
                "ranked": list(run.ranked),
                "ndcg": run.metrics.ndcg,
                "rr": run.metrics.mrr,
                "recall": run.metrics.recall,
                "precision": run.metrics.precision,
                "stable": run.stable,
            }
            for run in report.runs
        ],
    }
