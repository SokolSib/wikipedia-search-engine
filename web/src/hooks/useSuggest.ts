// Search-box suggestions (D-go6-15 A): asked after a pause in typing, from suggest.min_chars characters on.
import { keepPreviousData, useQuery } from '@tanstack/react-query';
import { suggest } from '../api/searchApi';
import { config } from '../config';
import { normalizeQuery } from '../domain/query';
import { useDebounced } from './useDebounced';

export function useSuggest(text: string, active: boolean) {
  const settings = config.suggest;
  const normalized = normalizeQuery(text, config.search.max_query_len);
  // A space after the last word tells search-api the word is finished: only then may it be "corrected" into a
  // shorter one (a prefix being typed is not a misspelling).
  const finished = normalized.length > 0 && /\s$/u.test(text);
  const sent = useDebounced(finished ? `${normalized} ` : normalized, settings.debounce_ms);
  const q = sent.trimEnd();
  const enabled = settings.enabled && active && q.length >= settings.min_chars;
  const query = useQuery({
    queryKey: ['suggest', sent, settings.size] as const,
    queryFn: ({ signal }) => suggest(sent, settings.size, { signal, timeoutMs: config.http.timeout_ms }),
    enabled,
    retry: false, // the next keystroke asks again anyway
    placeholderData: keepPreviousData,
    staleTime: 5 * 60_000,
  });
  // `fresh`: the answer is for `q`, not the previous answer kept on screen while the new one loads.
  return { q, data: enabled ? query.data : undefined, fresh: enabled && !query.isPlaceholderData };
}
