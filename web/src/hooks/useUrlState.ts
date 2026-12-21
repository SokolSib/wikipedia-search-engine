// Состояние поиска из адресной строки; navigate() добавляет запись в историю, чтобы Back возвращал к прошлому поиску.
import { useCallback, useSyncExternalStore } from 'react';
import { config } from '../config';
import { parseSearchState, toSearchString, type SearchState } from '../domain/urlState';

const subscribe = (onChange: () => void) => {
  window.addEventListener('popstate', onChange);
  return () => window.removeEventListener('popstate', onChange);
};
const snapshot = () => window.location.search;

export function useUrlState(): [SearchState, (next: SearchState, options?: { replace?: boolean }) => void] {
  const search = useSyncExternalStore(subscribe, snapshot, () => '');
  const state = parseSearchState(search, config.search.default_mode);
  const navigate = useCallback((next: SearchState, options?: { replace?: boolean }) => {
    const url = `${window.location.pathname}${toSearchString(next, config.search.default_mode)}`;
    if (url === `${window.location.pathname}${window.location.search}`) return;
    window.history[options?.replace ? 'replaceState' : 'pushState'](null, '', url);
    window.dispatchEvent(new PopStateEvent('popstate'));
  }, []);
  return [state, navigate];
}
