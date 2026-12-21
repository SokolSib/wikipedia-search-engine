// search-api за /api (nginx в docker compose, прокси Vite в dev; D-go6-2 A): UI никогда не обращается к Elasticsearch.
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

/** /ready отвечает 503 с тем же телом, пока что-то не готово: это данные, а не сбой. */
export function ready(options: CallOptions): Promise<ReadyResponseDto> {
  return getJson(`${API_PREFIX}/ready`, { ...options, acceptStatuses: [503] });
}
