// Подсказки поля поиска (D-go6-15 A): запрашиваются после паузы в наборе, начиная с suggest.min_chars символов.
import { keepPreviousData, useQuery } from '@tanstack/react-query';
import { suggest } from '../api/searchApi';
import { config } from '../config';
import { normalizeQuery } from '../domain/query';
import { useDebounced } from './useDebounced';

export function useSuggest(text: string, active: boolean) {
  const settings = config.suggest;
  const normalized = normalizeQuery(text, config.search.max_query_len);
  // Пробел после последнего слова сообщает search-api, что слово закончено: только тогда его можно «исправить» на
  // более короткое (набираемый префикс — не опечатка).
  const finished = normalized.length > 0 && /\s$/u.test(text);
  const sent = useDebounced(finished ? `${normalized} ` : normalized, settings.debounce_ms);
  const q = sent.trimEnd();
  const enabled = settings.enabled && active && q.length >= settings.min_chars;
  const query = useQuery({
    queryKey: ['suggest', sent, settings.size] as const,
    queryFn: ({ signal }) => suggest(sent, settings.size, { signal, timeoutMs: config.http.timeout_ms }),
    enabled,
    retry: false, // следующее нажатие клавиши всё равно запросит заново
    placeholderData: keepPreviousData,
    staleTime: 5 * 60_000,
  });
  // `fresh`: ответ относится к `q`, а не предыдущий ответ, оставленный на экране, пока грузится новый.
  return { q, data: enabled ? query.data : undefined, fresh: enabled && !query.isPlaceholderData };
}
