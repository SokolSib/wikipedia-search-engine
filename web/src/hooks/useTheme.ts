// Тема светлая / тёмная / системная: хранится в localStorage, ставится как data-theme на <html> (index.html ставит её
// до первой отрисовки). "system" убирает атрибут, и решает prefers-color-scheme.
import { useCallback, useEffect, useState } from 'react';

export type Theme = 'light' | 'dark' | 'system';
export const THEME_KEY = 'wse-theme';

function savedTheme(): Theme {
  try {
    const value = window.localStorage.getItem(THEME_KEY);
    return value === 'light' || value === 'dark' ? value : 'system';
  } catch {
    return 'system';
  }
}

export function useTheme(): [Theme, (theme: Theme) => void] {
  const [theme, setTheme] = useState<Theme>(savedTheme);
  useEffect(() => {
    const root = document.documentElement;
    if (theme === 'system') delete root.dataset.theme;
    else root.dataset.theme = theme;
  }, [theme]);
  const choose = useCallback((next: Theme) => {
    try {
      if (next === 'system') window.localStorage.removeItem(THEME_KEY);
      else window.localStorage.setItem(THEME_KEY, next);
    } catch {
      // приватный режим: выбор живёт до перезагрузки
    }
    setTheme(next);
  }, []);
  return [theme, choose];
}
