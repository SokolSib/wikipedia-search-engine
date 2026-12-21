// Results of a mode for the current page. BM25 asks the server for the page; kNN and RRF ask once for the top k
// (search.vector_top_k) and the browser cuts pages from it (D-go6-4 A). Times are measured in the browser.
import { keepPreviousData, useQueries, useQuery } from '@tanstack/react-query';
import * as api from '../api/searchApi';
import { config } from '../config';
import type { SearchMode } from '../domain/modes';
import { offsetOf, pageCount, slicePage } from '../domain/paging';
import type { Hit } from '../domain/ranks';

export interface ListResult {
  hits: Hit[];
  total: number; // BM25: matching documents; kNN/RRF: length of the top k
  ms: number;
}

const options = (signal: AbortSignal) => ({ signal, timeoutMs: config.http.timeout_ms });

async function timed<T>(call: () => Promise<T>): Promise<{ body: T; ms: number }> {
  const started = performance.now();
  const body = await call();
  return { body, ms: Math.round(performance.now() - started) };
}

/** Full ranked list of a mode (top k), as used for ranks and the comparison. */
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
  /** The page these hits belong to: while the next BM25 page loads, the previous one is shown (keepPreviousData). */
  page: number;
  pages: number;
}

/** The last BM25 page search-api serves: from + size must stay within paging.max_window. */
export function lastServerPage(size = config.search.page_size, window = config.search.max_window): number {
  return Math.max(1, Math.floor(window / size));
}

export function useSearchPage(mode: SearchMode, q: string, requestedPage: number) {
  const size = config.search.page_size;
  const serverPaged = mode === 'bm25';
  // A deep link past the window would be a 400: ask for the last page, the view then moves the URL there.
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
    // kNN/RRF cut the current page from the list, so the hits are always of `page`; BM25 may still show the old one.
    page: serverPaged && bm25.data ? bm25.data.page : page,
    // BM25 cannot go past search-api's window (from + size <= paging.max_window): those pages are not offered.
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

/** The three full lists side by side: the comparison and the BM25 / kNN places of hybrid hits. */
export function useTopLists(q: string, modes: readonly SearchMode[], enabled = true) {
  const results = useQueries({
    queries: modes.map((mode) => ({ ...topListQuery(mode, q), enabled: enabled && q.length > 0 })),
  });
  return modes.map((mode, index) => ({ mode, result: results[index]! }));
}
