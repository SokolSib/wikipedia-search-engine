#!/usr/bin/env bash
# Smoke test of the running compose stack as a browser sees it (go 6, AC-7): the UI and /api through nginx.
# CI starts `docker compose up -d --wait web embedding-service` (web + search-api + elasticsearch + embedding-service;
# no crawler, no index), so search answers 503 index_unavailable - which proves the request went
# nginx -> search-api -> Elasticsearch; /api/ready must also see the embedding-service (model loaded, gRPC SERVING).
# Usage: scripts/compose-smoke.sh [base_url]   (default http://localhost:8080)
set -euo pipefail

BASE="${1:-http://localhost:8080}"

fail() { echo "FAIL: $*" >&2; exit 1; }

wait_for() {  # url, seconds
  local url="$1" deadline=$((SECONDS + $2))
  until curl -fsS -o /dev/null "$url"; do
    (( SECONDS < deadline )) || fail "$url did not answer 200 in $2 s"
    sleep 2
  done
}

status_of() { curl -s -o /dev/null -w '%{http_code}' "$1"; }

wait_for "$BASE/healthz" 60
echo "ok   nginx /healthz"

page="$(curl -fsS -D /tmp/headers "$BASE/")"
grep -q '<div id="root"></div>' <<<"$page" || fail "/ is not the UI"
grep -qi '^content-security-policy:' /tmp/headers || fail "/ has no Content-Security-Policy"
echo "ok   UI index.html with CSP"

asset="$(grep -o '/assets/[^"]*\.js' <<<"$page" | head -n 1)"
[[ -n "$asset" ]] || fail "no script in index.html"
[[ "$(status_of "$BASE$asset")" == 200 ]] || fail "$asset is not served"
[[ "$(status_of "$BASE/some/deep/link?q=x")" == 200 ]] || fail "SPA fallback does not serve index.html"
echo "ok   bundle $asset and SPA fallback"

wait_for "$BASE/api/health" 120   # search-api starts after Elasticsearch is healthy
[[ "$(curl -fsS "$BASE/api/health")" == '{"status":"ok"}' ]] || fail "/api/health body"
echo "ok   /api/health through nginx (prefix /api stripped)"

body="$(curl -s -w '\n%{http_code}' "$BASE/api/search?q=distributed%20systems")"
[[ "$(tail -n 1 <<<"$body")" == 503 ]] || fail "/api/search: expected 503 without an index, got: $body"
grep -q '"index_unavailable"' <<<"$body" || fail "/api/search: expected index_unavailable, got: $body"
echo "ok   /api/search -> search-api -> Elasticsearch (503 index_unavailable: no indexer in this run)"

body="$(curl -s -w '\n%{http_code}' "$BASE/api/ready")"
grep -q '"elasticsearch":"ok"' <<<"$body" || fail "/api/ready: Elasticsearch is not reachable from search-api: $body"
echo "ok   /api/ready sees Elasticsearch"

# The model warms up after the container starts: poll until search-api sees the embedding-service as ok.
deadline=$((SECONDS + 120))
until grep -q '"embedding":"ok"' <<<"$(curl -s "$BASE/api/ready")"; do
  (( SECONDS < deadline )) || fail "/api/ready: embedding-service is not ok in 120 s: $(curl -s "$BASE/api/ready")"
  sleep 2
done
echo "ok   /api/ready sees the embedding-service (gRPC health SERVING)"

[[ "$(status_of "$BASE/api/search?q=x&unknown=1")" == 422 ]] || fail "query string does not reach search-api intact"
echo "ok   query string passes nginx unchanged (422 on an unknown parameter)"

echo "compose smoke: all checks passed"
