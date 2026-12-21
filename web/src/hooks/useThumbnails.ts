// Заглавные изображения показанных статей; любой сбой оставляет плитки с буквами (сам поиск страдать не должен).
import { useQuery } from '@tanstack/react-query';
import { fetchThumbnails } from '../api/wikipediaApi';
import { config } from '../config';
import { wikiTitleOf } from '../domain/articles';

const EMPTY = new Map<string, string>();

/** url -> URL изображения для переданных URL статей. */
export function useThumbnails(urls: readonly string[]): Map<string, string> {
  const settings = config.thumbnails;
  const titles = urls
    .map((url) => [url, wikiTitleOf(url)] as const)
    .filter((pair): pair is [string, string] => !!pair[1]);
  const query = useQuery({
    queryKey: ['thumbnails', settings.size_px, titles.map(([, title]) => title)] as const,
    queryFn: async ({ signal }) => {
      const images = await fetchThumbnails(
        titles.map(([, title]) => title),
        { apiUrl: settings.api_url, sizePx: settings.size_px, timeoutMs: config.http.timeout_ms, signal },
      );
      return new Map(titles.flatMap(([url, title]) => (images.has(title) ? [[url, images.get(title)!] as const] : [])));
    },
    enabled: settings.enabled && titles.length > 0,
    retry: false,
    staleTime: Infinity,
    gcTime: 30 * 60_000,
  });
  return query.data ?? EMPTY;
}
