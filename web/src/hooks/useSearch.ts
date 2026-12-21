// Результаты режима для текущей страницы. BM25 запрашивает у сервера страницу; kNN и RRF один раз запрашивают top k
// (search.vector_top_k), а браузер нарезает из него страницы (D-go6-4 A). Время измеряется в браузере.
import { keepPreviousData, useQueries, useQuery } from '@tanstack/react-query';
import * as api from '../api/searchApi';
import { config } from '../config';
import type { SearchMode } from '../domain/modes';
import { offsetOf, pageCount, slicePage } from '../domain/paging';
import type { Hit } from '../domain/ranks';

export interface ListResult {
  hits: Hit[];
  total: number; // BM25: число подходящих документов; kNN/RRF: длина top k
  ms: number;
}

const options = (signal: AbortSignal) => ({ signal, timeoutMs: config.http.timeout_ms });

async function timed<T>(call: () => Promise<T>): Promise<{ body: T; ms: number }> {
  const started = performance.now();
  const body = await call();
  return { body, ms: Math.round(performance.now() - started) };
}

/** Полный ранжированный список режима (top k) — для мест и сравнения. */
export function topListQuery(mode: SearchMode, q: string) {
  const k = config.search.vector_top_k;
  return {
    queryKey: ['top', mode, q, k] as const,
    queryFn: async ({ signal }: { signal: AbortSignal }): Promise<ListResult> => {
      if (mode === 'bm25') {
        const { body, ms } = await timed(() => api.search(q, 0, k, options(signal)));
        return { hits: body.hits, total: body.total, ms };
      }
      const call = mode === 'semantic' ? api.semantic : api.hybrid;
      const { body, ms } = await timed(() => call(q, k, options(signal)));
      return { hits: body.hits, total: body.hits.length, ms };
    },
    enabled: q.length > 0,
  };
}

export interface PageResult extends ListResult {
  /** Страница этих хитов: пока грузится следующая страница BM25, показывается предыдущая (keepPreviousData). */
  page: number;
  pages: number;
}

/** Последняя страница BM25, которую отдаёт search-api: from + size должно укладываться в paging.max_window. */
export function lastServerPage(size = config.search.page_size, window = config.search.max_window): number {
  return Math.max(1, Math.floor(window / size));
}

export function useSearchPage(mode: SearchMode, q: string, requestedPage: number) {
  const size = config.search.page_size;
  const serverPaged = mode === 'bm25';
  // Глубокая ссылка за пределы окна дала бы 400: запрашиваем последнюю страницу, затем view переводит туда URL.
  const page = serverPaged ? Math.min(requestedPage, lastServerPage(size)) : requestedPage;
  const bm25 = useQuery({
    queryKey: ['page', 'bm25', q, page, size] as const,
    queryFn: async ({ signal }): Promise<ListResult & { page: number }> => {
      const { body, ms } = await timed(() => api.search(q, offsetOf(page, size), size, options(signal)));
      return { hits: body.hits, total: body.total, ms, page };
    },
    enabled: serverPaged && q.length > 0,
    placeholderData: keepPreviousData,
  });
  const top = useQuery({
    ...topListQuery(mode, q),
    enabled: !serverPaged && q.length > 0,
    placeholderData: keepPreviousData,
  });
  const source = serverPaged ? bm25 : top;
  const data: PageResult | undefined = source.data && {
    hits: serverPaged ? source.data.hits : slicePage(source.data.hits, page, size),
    total: source.data.total,
    ms: source.data.ms,
    // kNN/RRF вырезают текущую страницу из списка, поэтому хиты всегда из `page`; BM25 может ещё показывать старую.
    page: serverPaged && bm25.data ? bm25.data.page : page,
    // BM25 не может выйти за окно search-api (from + size <= paging.max_window): такие страницы не предлагаются.
    pages: serverPaged
      ? Math.min(pageCount(source.data.total, size), lastServerPage(size))
      : pageCount(source.data.total, size),
  };
  return {
    data,
    error: source.error,
    isPending: source.isPending && q.length > 0,
    isStale: source.isPlaceholderData,
    retry: () => void source.refetch(),
  };
}

/** Три полных списка рядом: для сравнения и мест BM25 / kNN у хитов hybrid. */
export function useTopLists(q: string, modes: readonly SearchMode[], enabled = true) {
  const results = useQueries({
    queries: modes.map((mode) => ({ ...topListQuery(mode, q), enabled: enabled && q.length > 0 })),
  });
  return modes.map((mode, index) => ({ mode, result: results[index]! }));
}
