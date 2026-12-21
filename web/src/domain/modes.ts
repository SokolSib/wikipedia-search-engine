// Search modes of the UI: three endpoints of search-api plus the side-by-side comparison of them.
export const SEARCH_MODES = ['bm25', 'semantic', 'hybrid'] as const;
export type SearchMode = (typeof SEARCH_MODES)[number];
export type ViewMode = SearchMode | 'compare';

export const VIEW_MODES: readonly ViewMode[] = [...SEARCH_MODES, 'compare'];

export function isViewMode(value: string | null): value is ViewMode {
  return value !== null && (VIEW_MODES as readonly string[]).includes(value);
}

/** BM25 pages on the server (from/size); kNN and RRF return a top k that the browser pages (D-go6-4 A). */
export function pagesOnServer(mode: SearchMode): boolean {
  return mode === 'bm25';
}
