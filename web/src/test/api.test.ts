import { afterEach, describe, expect, it, vi } from 'vitest';
import { errorText } from '../hooks/errorMessage';
import { shouldRetry } from '../hooks/queryClient';
import { ApiError } from '../api/errors';
import { getJson, withParams } from '../api/http';
import { ready, semantic } from '../api/searchApi';
import { fetchThumbnails } from '../api/wikipediaApi';

const json = (body: unknown, status = 200) =>
  new Response(JSON.stringify(body), { status, headers: { 'Content-Type': 'application/json' } });

afterEach(() => vi.unstubAllGlobals());

describe('http', () => {
  it('builds query strings without undefined values', () => {
    expect(withParams('/api/search', { q: 'a b', from: 0, size: undefined })).toBe('/api/search?q=a+b&from=0');
  });

  it('calls search-api under /api', async () => {
    const fetchMock = vi.fn().mockResolvedValue(json({ hits: [] }));
    vi.stubGlobal('fetch', fetchMock);
    await semantic('lucene', 50, { timeoutMs: 1000 });
    expect(fetchMock.mock.calls[0]?.[0]).toBe('/api/semantic?q=lucene&k=50');
  });

  it('turns the error body into ApiError with its code', async () => {
    vi.stubGlobal(
      'fetch',
      vi.fn().mockResolvedValue(json({ error: { code: 'embedding_unavailable', message: 'x' } }, 503)),
    );
    const error = await getJson('/api/semantic', { timeoutMs: 1000 }).catch((e: unknown) => e);
    expect(error).toBeInstanceOf(ApiError);
    expect(error).toMatchObject({ kind: 'http', status: 503, code: 'embedding_unavailable', retryable: true });
    expect(errorText(error)).toBe('embedding');
  });

  it('reports a refused connection as a network error', async () => {
    vi.stubGlobal('fetch', vi.fn().mockRejectedValue(new TypeError('Failed to fetch')));
    const error = await getJson('/api/search', { timeoutMs: 1000 }).catch((e: unknown) => e);
    expect(errorText(error)).toBe('network');
  });

  it('reports no answer in time as a timeout', async () => {
    vi.stubGlobal(
      'fetch',
      vi.fn(
        (_url: string, init: RequestInit) =>
          new Promise((_, reject) => init.signal?.addEventListener('abort', () => reject(init.signal?.reason))),
      ),
    );
    const error = await getJson('/api/search', { timeoutMs: 20 }).catch((e: unknown) => e);
    expect(errorText(error)).toBe('timeout');
  });

  it('accepts the 503 body of /ready as data', async () => {
    const body = { status: 'not_ready', checks: { elasticsearch: 'ok', index: 'ok', embedding: 'not ready: down' } };
    vi.stubGlobal('fetch', vi.fn().mockResolvedValue(json(body, 503)));
    await expect(ready({ timeoutMs: 1000 })).resolves.toEqual(body);
  });

  it('repeats only temporary failures', () => {
    expect(shouldRetry(0, new ApiError('network', 'x'), 1)).toBe(true);
    expect(shouldRetry(1, new ApiError('network', 'x'), 1)).toBe(false);
    expect(shouldRetry(0, new ApiError('http', 'x', 422, 'validation_error'), 1)).toBe(false);
    expect(shouldRetry(0, new ApiError('timeout', 'x'), 1)).toBe(false);
  });
});

describe('thumbnails', () => {
  it('asks once for all titles and follows normalization and redirects', async () => {
    const fetchMock = vi.fn().mockResolvedValue(
      json({
        query: {
          normalized: [{ from: 'apache lucene', to: 'Apache lucene' }],
          redirects: [{ from: 'Apache lucene', to: 'Apache Lucene' }],
          pages: [
            { title: 'Apache Lucene', thumbnail: { source: 'https://upload.wikimedia.org/l.png' } },
            { title: 'Swiftype' },
          ],
        },
      }),
    );
    vi.stubGlobal('fetch', fetchMock);
    const images = await fetchThumbnails(['apache lucene', 'Swiftype'], {
      apiUrl: 'https://en.wikipedia.org/w/api.php',
      sizePx: 96,
      timeoutMs: 1000,
    });
    expect(fetchMock).toHaveBeenCalledTimes(1);
    const url = new URL(fetchMock.mock.calls[0]?.[0] as string);
    expect(url.searchParams.get('titles')).toBe('apache lucene|Swiftype');
    expect(url.searchParams.get('origin')).toBe('*');
    expect([...images]).toEqual([['apache lucene', 'https://upload.wikimedia.org/l.png']]);
  });
});

describe('thumbnails beyond the MediaWiki limit', () => {
  it('asks in chunks of 50 titles', async () => {
    const fetchMock = vi.fn().mockImplementation(async () => json({ query: { pages: [] } }));
    vi.stubGlobal('fetch', fetchMock);
    const titles = Array.from({ length: 120 }, (_, i) => `T${i}`);
    await fetchThumbnails(titles, { apiUrl: 'https://en.wikipedia.org/w/api.php', sizePx: 96, timeoutMs: 1000 });
    const sizes = fetchMock.mock.calls.map(
      (call) => new URL(call[0] as string).searchParams.get('titles')!.split('|').length,
    );
    expect(sizes).toEqual([50, 50, 20]);
  });
});

describe('timeout without AbortSignal.any (older Safari)', () => {
  it('still reports a timeout', async () => {
    vi.stubGlobal('AbortSignal', Object.assign(Object.create(AbortSignal), { any: undefined, timeout: undefined }));
    vi.stubGlobal(
      'fetch',
      vi.fn(
        (_url: string, init: RequestInit) =>
          new Promise((_, reject) => init.signal?.addEventListener('abort', () => reject(init.signal?.reason))),
      ),
    );
    const caller = new AbortController();
    const error = await getJson('/api/search', { timeoutMs: 20, signal: caller.signal }).catch((e: unknown) => e);
    expect(errorText(error)).toBe('timeout');
  });
});
