// The search lives in the address: ?q=…&mode=…&page=… — links are shareable and Back works.
import { isViewMode, type ViewMode } from './modes';

export interface SearchState {
  q: string;
  mode: ViewMode;
  page: number;
}

export function parseSearchState(search: string, defaultMode: ViewMode): SearchState {
  const params = new URLSearchParams(search);
  const mode = params.get('mode');
  const page = Number(params.get('page'));
  return {
    q: params.get('q') ?? '',
    mode: isViewMode(mode) ? mode : defaultMode,
    page: Number.isInteger(page) && page >= 1 ? page : 1,
  };
}

export function toSearchString(state: SearchState, defaultMode: ViewMode): string {
  const params = new URLSearchParams();
  if (state.q) params.set('q', state.q);
  if (state.mode !== defaultMode) params.set('mode', state.mode);
  if (state.page > 1) params.set('page', String(state.page));
  const text = params.toString();
  return text ? `?${text}` : '';
}
