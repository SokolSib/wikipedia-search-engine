// Страница против фейкового search-api (fetch подменён): режимы, состояние URL, пагинация, подсказки, ошибки, тема.
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { render, screen, waitFor, within } from '@testing-library/react';
import userEvent from '@testing-library/user-event';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { App } from '../app/App';

const hits = (prefix: string, count: number) =>
  Array.from({ length: count }, (_, i) => ({
    title: `${prefix} ${i + 1}`,
    url: `https://en.wikipedia.org/wiki/${prefix}_${i + 1}`,
    score: 1 - i / 100,
  }));

type Route = (url: URL) => { status?: number; body: unknown } | undefined;

let calls: URL[] = [];

function serve(route: Route) {
  calls = [];
  vi.stubGlobal(
    'fetch',
    vi.fn(async (input: string) => {
      const url = new URL(input, 'http://localhost');
      calls.push(url);
      if (url.host === 'en.wikipedia.org') return Response.json({ query: { pages: [] } });
      if (url.pathname === '/api/ready') {
        return Response.json({ status: 'ready', checks: { elasticsearch: 'ok', index: 'ok', embedding: 'ok' } });
      }
      const answer = route(url) ?? { status: 404, body: { error: { code: 'not_found', message: 'x' } } };
      return Response.json(answer.body, { status: answer.status ?? 200 });
    }),
  );
}

const happy: Route = (url) => {
  const q = url.searchParams.get('q') ?? '';
  if (url.pathname === '/api/search') {
    const from = Number(url.searchParams.get('from'));
    const size = Number(url.searchParams.get('size'));
    return { body: { hits: hits('Bm', 23).slice(from, from + size), total: 23, from, size } };
  }
  if (url.pathname === '/api/semantic') return { body: { hits: hits('Bm', 23).reverse() } };
  if (url.pathname === '/api/hybrid') return { body: { hits: hits('Bm', 23) } };
  if (url.pathname === '/api/suggest') {
    return {
      body: q.startsWith('elasticsearh')
        ? { articles: [], did_you_mean: 'elasticsearch' }
        : {
            articles: [{ title: 'Apache Lucene', url: 'https://en.wikipedia.org/wiki/Apache_Lucene' }],
            did_you_mean: null,
          },
    };
  }
  return undefined;
};

function renderApp(path = '/') {
  window.history.replaceState(null, '', path);
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={client}>
      <App />
    </QueryClientProvider>,
  );
}

beforeEach(() => serve(happy));
afterEach(() => vi.unstubAllGlobals());

describe('search page', () => {
  it('starts with examples and searches the default mode (hybrid) on Enter', async () => {
    const user = userEvent.setup();
    renderApp();
    expect(screen.getByRole('heading', { name: 'Что ищем?' })).toBeInTheDocument();

    await user.type(screen.getByRole('combobox'), 'search engines{Enter}');

    expect(await screen.findByText('Топ-23 ближайших')).toBeInTheDocument();
    expect(window.location.search).toBe('?q=search+engines');
    expect(calls.some((url) => url.pathname === '/api/hybrid' && url.searchParams.get('k') === '50')).toBe(true);
    expect(screen.getByRole('button', { name: /Гибрид/ })).toHaveAttribute('aria-pressed', 'true');
  });

  it('pages BM25 on the server and keeps page and mode in the URL', async () => {
    const user = userEvent.setup();
    renderApp('/?q=lucene&mode=bm25');

    expect(await screen.findByText('Найдено: 23')).toBeInTheDocument();
    await user.click(screen.getByRole('button', { name: 'Страница 3' }));

    await waitFor(() => expect(screen.getByRole('link', { name: 'Bm 21' })).toBeInTheDocument());
    expect(window.location.search).toBe('?q=lucene&mode=bm25&page=3');
    const last = calls.filter((url) => url.pathname === '/api/search').at(-1);
    expect(last?.searchParams.get('from')).toBe('20');
    expect(last?.searchParams.get('size')).toBe('10');
  });

  it('pages kNN in the browser from one request of the top k', async () => {
    const user = userEvent.setup();
    renderApp('/?q=lucene&mode=semantic');

    expect(await screen.findByRole('link', { name: 'Bm 23' })).toBeInTheDocument();
    await user.click(screen.getByRole('button', { name: 'Далее' }));

    expect(await screen.findByRole('link', { name: 'Bm 13' })).toBeInTheDocument();
    expect(calls.filter((url) => url.pathname === '/api/semantic')).toHaveLength(1);
  });

  it('shows BM25 and kNN places next to hybrid hits', async () => {
    renderApp('/?q=lucene');
    const item = (await screen.findByRole('link', { name: 'Bm 1' })).closest('li')!;
    await waitFor(() => expect(within(item).getByText('kNN №23')).toBeInTheDocument());
    expect(within(item).getByText('BM25 №1')).toBeInTheDocument();
  });

  it('compares the three modes by place', async () => {
    renderApp('/?q=lucene&mode=compare');
    const row = (await screen.findByRole('link', { name: 'Bm 23' })).closest('tr')!;
    await waitFor(() =>
      expect(
        within(row)
          .getAllByRole('cell')
          .map((cell) => cell.textContent),
      ).toEqual(['23', '1', '23']),
    );
  });

  it('says plainly when semantic search is down and offers to retry', async () => {
    const user = userEvent.setup();
    serve((url) =>
      url.pathname === '/api/semantic'
        ? { status: 503, body: { error: { code: 'embedding_unavailable', message: 'down' } } }
        : happy(url),
    );
    renderApp('/?q=lucene&mode=semantic');

    expect(await screen.findByRole('alert')).toHaveTextContent('Поиск по смыслу сейчас недоступен');
    serve(happy);
    await user.click(screen.getByRole('button', { name: 'Повторить' }));
    expect(await screen.findByRole('link', { name: 'Bm 23' })).toBeInTheDocument();
  });

  it('tells that nothing matched', async () => {
    serve((url) => (url.pathname === '/api/hybrid' ? { body: { hits: [] } } : happy(url)));
    renderApp('/?q=zzzz');
    expect(await screen.findByText('По запросу «zzzz» ничего не найдено')).toBeInTheDocument();
  });
});

describe('suggestions', () => {
  it('lists articles and "search in mode"; the keyboard picks a mode', async () => {
    const user = userEvent.setup();
    renderApp();
    await user.type(screen.getByRole('combobox'), 'apache l');

    const list = await screen.findByRole('listbox');
    expect(await within(list).findByText('Apache Lucene')).toBeInTheDocument();
    expect(within(list).getAllByRole('option')).toHaveLength(4); // 1 статья + 3 режима

    await user.keyboard('{ArrowDown}{ArrowDown}{ArrowDown}{Enter}'); // статья, bm25, semantic
    await waitFor(() => expect(window.location.search).toBe('?q=apache+l&mode=semantic'));
  });

  it('offers the spelling fix and searches it', async () => {
    const user = userEvent.setup();
    renderApp();
    await user.type(screen.getByRole('combobox'), 'elasticsearh');

    await user.click(await screen.findByText('elasticsearch'));

    await waitFor(() => expect(window.location.search).toBe('?q=elasticsearch'));
    expect(screen.getByRole('combobox')).toHaveValue('elasticsearch');
  });

  it('closes on Escape and does not ask below min_chars', async () => {
    const user = userEvent.setup();
    renderApp();
    await user.type(screen.getByRole('combobox'), 'a');
    await new Promise((resolve) => setTimeout(resolve, 250));
    expect(calls.some((url) => url.pathname === '/api/suggest')).toBe(false);

    await user.type(screen.getByRole('combobox'), 'p');
    await screen.findByRole('listbox');
    await user.keyboard('{Escape}');
    expect(screen.queryByRole('listbox')).not.toBeInTheDocument();
  });
});

describe('theme', () => {
  it('remembers the chosen theme and applies it to the page', async () => {
    const user = userEvent.setup();
    renderApp();
    await user.click(screen.getByRole('button', { name: 'Тёмная' }));
    expect(screen.getByRole('button', { name: 'Тёмная' })).toHaveAttribute('aria-pressed', 'true');
    expect(document.documentElement.dataset.theme).toBe('dark');
    expect(window.localStorage.getItem('wse-theme')).toBe('dark');

    await user.click(screen.getByRole('button', { name: 'Как в системе' }));
    expect(document.documentElement.dataset.theme).toBeUndefined();
  });
});

describe('empty query', () => {
  it('is not sent: spaces and Enter keep the start screen', async () => {
    const user = userEvent.setup();
    renderApp();
    await user.type(screen.getByRole('combobox'), '   {Enter}');
    await user.click(screen.getByRole('button', { name: 'Найти' }));

    expect(screen.getByRole('heading', { name: 'Что ищем?' })).toBeInTheDocument();
    expect(window.location.search).toBe('');
    expect(calls.some((url) => ['/api/search', '/api/semantic', '/api/hybrid'].includes(url.pathname))).toBe(false);
  });
});

describe('review fixes', () => {
  it('Back puts the previous query back into the box', async () => {
    const user = userEvent.setup();
    renderApp('/?q=foo');
    await screen.findByText('Топ-23 ближайших');
    const box = screen.getByRole('combobox');
    await user.clear(box);
    await user.type(box, 'bar{Enter}');
    await waitFor(() => expect(window.location.search).toBe('?q=bar'));

    window.history.back();
    await waitFor(() => expect(window.location.search).toBe('?q=foo'));
    await waitFor(() => expect(box).toHaveValue('foo'));
  });

  it('a page past the last one goes to the last page', async () => {
    renderApp('/?q=lucene&mode=semantic&page=9');
    await waitFor(() => expect(window.location.search).toBe('?q=lucene&mode=semantic&page=3'));
    expect(await screen.findByRole('link', { name: 'Bm 3' })).toBeInTheDocument();
  });

  it('BM25 offers no page beyond the search window of search-api', async () => {
    serve((url) =>
      url.pathname === '/api/search'
        ? { body: { hits: hits('Bm', 10), total: 50_000, from: 0, size: 10 } }
        : happy(url),
    );
    renderApp('/?q=lucene&mode=bm25');
    expect(await screen.findByRole('button', { name: 'Страница 1000' })).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: 'Страница 5000' })).not.toBeInTheDocument();
  });

  it('search-api down behind nginx (502 without JSON) reads as "unavailable"', async () => {
    vi.stubGlobal(
      'fetch',
      vi.fn(async (input: string) =>
        input.startsWith('/api/ready')
          ? Response.json({ status: 'ready', checks: {} })
          : new Response('<html>502 Bad Gateway</html>', { status: 502, headers: { 'Content-Type': 'text/html' } }),
      ),
    );
    renderApp('/?q=lucene');
    expect(await screen.findByRole('alert')).toHaveTextContent('Сервис поиска временно недоступен');
  });
});

describe('deep review fixes', () => {
  it('a BM25 deep link past the window asks for the last page, not a 400', async () => {
    serve((url) =>
      url.pathname === '/api/search'
        ? { body: { hits: hits('Bm', 10), total: 50_000, from: Number(url.searchParams.get('from')), size: 10 } }
        : happy(url),
    );
    renderApp('/?q=lucene&mode=bm25&page=2000');
    await waitFor(() => expect(window.location.search).toBe('?q=lucene&mode=bm25&page=1000'));
    const froms = calls.filter((url) => url.pathname === '/api/search').map((url) => url.searchParams.get('from'));
    expect(froms).not.toContain('19990');
    expect(froms).toContain('9990');
  });

  it('does not offer the fix of the previous text while the new answer loads', async () => {
    let release: () => void = () => {};
    serve((url) => {
      if (url.pathname !== '/api/suggest') return happy(url);
      return { body: { articles: [], did_you_mean: 'elasticsearch' } };
    });
    const user = userEvent.setup();
    renderApp();
    const box = screen.getByRole('combobox');
    await user.type(box, 'elasticsearh');
    expect(await screen.findByText('elasticsearch')).toBeInTheDocument();

    // следующий ответ зависает: старое исправление не должно оставаться в предложениях для "elasticsearh d"
    vi.stubGlobal(
      'fetch',
      vi.fn(
        (input: string) =>
          new Promise<Response>((resolve) => {
            release = () => resolve(Response.json({ articles: [], did_you_mean: null }));
            void input;
          }),
      ),
    );
    await user.type(box, ' d');
    await waitFor(() => expect(screen.queryByText('elasticsearch')).not.toBeInTheDocument(), { timeout: 2000 });
    release();
  });

  it('after a page click the focus moves to the summary of the new page', async () => {
    const user = userEvent.setup();
    renderApp('/?q=lucene&mode=bm25');
    await screen.findByText('Найдено: 23');
    await user.click(screen.getByRole('button', { name: 'Далее' }));
    await waitFor(() => expect(document.activeElement?.id).toBe('results-summary'));
  });
});

describe('final review fixes', () => {
  it('numbers the hits shown by their own page while the next BM25 page loads', async () => {
    let release: () => void = () => {};
    const user = userEvent.setup();
    renderApp('/?q=lucene&mode=bm25');
    await screen.findByText('Найдено: 23');
    const list = screen.getByRole('link', { name: 'Bm 1' }).closest('ol')!;
    expect(list).toHaveAttribute('start', '1');

    // страница 2 зависает: страница 1 остаётся на экране (keepPreviousData) и должна сохранить номера 1-10
    const fetchPage1 = globalThis.fetch;
    vi.stubGlobal(
      'fetch',
      vi.fn((input: string) =>
        input.includes('from=10')
          ? new Promise<Response>((resolve) => {
              release = () => void fetchPage1(input).then(resolve);
            })
          : fetchPage1(input),
      ),
    );
    await user.click(screen.getByRole('button', { name: 'Далее' }));
    await waitFor(() => expect(window.location.search).toBe('?q=lucene&mode=bm25&page=2'));
    expect(screen.getByRole('link', { name: 'Bm 1' }).closest('ol')).toHaveAttribute('start', '1');

    release();
    await waitFor(() =>
      expect(screen.getByRole('link', { name: 'Bm 11' }).closest('ol')).toHaveAttribute('start', '11'),
    );
  });

  it('shows no empty comparison table when every mode failed', async () => {
    serve((url) =>
      url.pathname.startsWith('/api/') && url.pathname !== '/api/suggest'
        ? { status: 503, body: { error: { code: 'index_unavailable', message: 'down' } } }
        : happy(url),
    );
    renderApp('/?q=lucene&mode=compare');
    await waitFor(() => expect(screen.getAllByRole('alert')).toHaveLength(3));
    expect(screen.queryByRole('table')).not.toBeInTheDocument();
    expect(screen.queryByText(/ничего не найдено/u)).not.toBeInTheDocument();
  });

  it('renders a hit with a non-http(s) address as text, not as a link', async () => {
    serve((url) =>
      url.pathname === '/api/hybrid'
        ? { body: { hits: [{ title: 'Evil', url: 'javascript:alert(1)', score: 1 }, ...hits('Bm', 2)] } }
        : happy(url),
    );
    renderApp('/?q=lucene');
    expect(await screen.findByRole('link', { name: 'Bm 1' })).toBeInTheDocument();
    expect(screen.getByText('Evil')).toBeInTheDocument();
    expect(screen.queryByRole('link', { name: 'Evil' })).not.toBeInTheDocument();
  });
});
