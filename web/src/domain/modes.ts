// Режимы поиска UI: три эндпоинта search-api плюс их сравнение бок о бок.
export const SEARCH_MODES = ['bm25', 'semantic', 'hybrid'] as const;
export type SearchMode = (typeof SEARCH_MODES)[number];
export type ViewMode = SearchMode | 'compare';

export const VIEW_MODES: readonly ViewMode[] = [...SEARCH_MODES, 'compare'];

export function isViewMode(value: string | null): value is ViewMode {
  return value !== null && (VIEW_MODES as readonly string[]).includes(value);
}

/** BM25 пагинируется на сервере (from/size); kNN и RRF возвращают top k, который пагинирует браузер (D-go6-4 A). */
export function pagesOnServer(mode: SearchMode): boolean {
  return mode === 'bm25';
}
