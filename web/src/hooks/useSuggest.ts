// Search-box suggestions (D-go6-15 A): asked after a pause in typing, from suggest.min_chars characters on.
import { keepPreviousData, useQuery } from '@tanstack/react-query';
import { suggest } from '../api/searchApi';
import { config } from '../config';
import { normalizeQuery } from '../domain/query';
import { useDebounced } from './useDebounced';

export function useSuggest(text: string, active: boolean) {
  const settings = config.suggest;
  const q = useDebounced(normalizeQuery(text, config.search.max_query_len), settings.debounce_ms);
  const enabled = settings.enabled && active && q.length >= settings.min_chars;
  const query = useQuery({
    queryKey: ['suggest', q, settings.size] as const,
    queryFn: ({ signal }) => suggest(q, settings.size, { signal, timeoutMs: config.http.timeout_ms }),
    enabled,
    retry: false, // the next keystroke asks again anyway
    placeholderData: keepPreviousData,
    staleTime: 5 * 60_000,
  });
  return { q, data: enabled ? query.data : undefined };
}
