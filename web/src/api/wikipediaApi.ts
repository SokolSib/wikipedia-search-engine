// Lead images of articles from the MediaWiki action API (D-go6-14 A): one request for a whole results page.
// `origin=*` is the anonymous CORS mode of MediaWiki; no cookies are sent.
import { getJson, withParams } from './http';

interface PageImagesResponse {
  query?: {
    normalized?: { from: string; to: string }[];
    redirects?: { from: string; to: string }[];
    pages?: { title: string; thumbnail?: { source: string } }[];
  };
}

export interface ThumbnailRequest {
  apiUrl: string;
  sizePx: number;
  timeoutMs: number;
  signal?: AbortSignal;
}

/** MediaWiki serves at most 50 titles per anonymous request. */
export const TITLES_PER_REQUEST = 50;

/** Title as asked -> image URL; titles without an image are absent. */
export async function fetchThumbnails(
  titles: readonly string[],
  request: ThumbnailRequest,
): Promise<Map<string, string>> {
  const chunks: string[][] = [];
  for (let i = 0; i < titles.length; i += TITLES_PER_REQUEST) chunks.push(titles.slice(i, i + TITLES_PER_REQUEST));
  const maps = await Promise.all(chunks.map((chunk) => fetchChunk(chunk, request)));
  return new Map(maps.flatMap((map) => [...map]));
}

async function fetchChunk(titles: readonly string[], request: ThumbnailRequest): Promise<Map<string, string>> {
  const result = new Map<string, string>();
  if (titles.length === 0) return result;
  const url = withParams(request.apiUrl, {
    action: 'query',
    format: 'json',
    formatversion: 2,
    origin: '*',
    redirects: 1,
    prop: 'pageimages',
    piprop: 'thumbnail',
    pithumbsize: request.sizePx,
    pilimit: titles.length,
    titles: titles.join('|'),
  });
  const body = await getJson<PageImagesResponse>(url, { signal: request.signal, timeoutMs: request.timeoutMs });
  const images = new Map(
    (body.query?.pages ?? []).flatMap((page) => (page.thumbnail ? [[page.title, page.thumbnail.source] as const] : [])),
  );
  const renamed = new Map(
    [...(body.query?.normalized ?? []), ...(body.query?.redirects ?? [])].map((r) => [r.from, r.to]),
  );
  for (const title of titles) {
    let final = title;
    for (let hops = 0; renamed.has(final) && hops < 3; hops += 1) final = renamed.get(final) ?? final;
    const image = images.get(final);
    if (image) result.set(title, image);
  }
  return result;
}
