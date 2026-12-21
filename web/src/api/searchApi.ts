// search-api behind /api (nginx in docker compose, the Vite proxy in dev; D-go6-2 A): the UI never calls Elasticsearch.
import type { RankedResponseDto, ReadyResponseDto, SearchResponseDto, SuggestResponseDto } from './dto';
import { getJson, withParams } from './http';

export const API_PREFIX = '/api';

export interface CallOptions {
  signal?: AbortSignal;
  timeoutMs: number;
}

export function search(q: string, from: number, size: number, options: CallOptions): Promise<SearchResponseDto> {
  return getJson(withParams(`${API_PREFIX}/search`, { q, from, size }), options);
}

export function semantic(q: string, k: number, options: CallOptions): Promise<RankedResponseDto> {
  return getJson(withParams(`${API_PREFIX}/semantic`, { q, k }), options);
}

export function hybrid(q: string, k: number, options: CallOptions): Promise<RankedResponseDto> {
  return getJson(withParams(`${API_PREFIX}/hybrid`, { q, k }), options);
}

export function suggest(q: string, size: number, options: CallOptions): Promise<SuggestResponseDto> {
  return getJson(withParams(`${API_PREFIX}/suggest`, { q, size }), options);
}

/** /ready answers 503 with the same body while something is not ready: that is data, not a failure. */
export function ready(options: CallOptions): Promise<ReadyResponseDto> {
  return getJson(`${API_PREFIX}/ready`, { ...options, acceptStatuses: [503] });
}
