// The user's path through the UI (go 6 AC-1…AC-6) in Chromium, search-api replaced by page.route.
import { expect, test, type Page } from '@playwright/test';

const hits = (prefix: string, count: number) =>
  Array.from({ length: count }, (_, i) => ({
    title: `${prefix} ${i + 1}`,
    url: `https://en.wikipedia.org/wiki/${prefix}_${i + 1}`,
    score: Number((1 - i / 100).toFixed(3)),
  }));

async function fakeApi(page: Page, options: { semanticDown?: boolean } = {}) {
  await page.route('https://en.wikipedia.org/w/api.php**', (route) =>
    route.fulfill({ json: { query: { pages: [] } } }),
  );
  await page.route('**/api/**', (route) => {
    const url = new URL(route.request().url());
    const q = url.searchParams.get('q') ?? '';
    switch (url.pathname) {
      case '/api/ready':
        return route.fulfill({
          status: options.semanticDown ? 503 : 200,
          json: {
            status: options.semanticDown ? 'not_ready' : 'ready',
            checks: { elasticsearch: 'ok', index: 'ok', embedding: options.semanticDown ? 'not ready: down' : 'ok' },
          },
        });
      case '/api/search': {
        const from = Number(url.searchParams.get('from'));
        const size = Number(url.searchParams.get('size'));
        return route.fulfill({ json: { hits: hits('Keyword', 25).slice(from, from + size), total: 25, from, size } });
      }
      case '/api/semantic':
        return options.semanticDown
          ? route.fulfill({ status: 503, json: { error: { code: 'embedding_unavailable', message: 'down' } } })
          : route.fulfill({ json: { hits: hits('Keyword', 25).reverse() } });
      case '/api/hybrid':
        return route.fulfill({ json: { hits: hits('Keyword', 25) } });
      case '/api/suggest':
        return route.fulfill({
          json: q.startsWith('elasticsearh')
            ? { articles: [], did_you_mean: 'elasticsearch' }
            : {
                articles: [{ title: 'Apache Lucene', url: 'https://en.wikipedia.org/wiki/Apache_Lucene' }],
                did_you_mean: null,
              },
        });
      default:
        return route.fulfill({ status: 404, json: { error: { code: 'not_found', message: 'x' } } });
    }
  });
}

test('search, switch modes, page and come back with Back', async ({ page }) => {
  await fakeApi(page);
  await page.goto('/');
  await expect(page.getByText('сервис доступен')).toBeVisible();

  await page.getByRole('combobox', { name: 'Запрос' }).fill('search engines');
  await page.getByRole('button', { name: 'Найти' }).click();
  await expect(page.getByText('Топ-25 ближайших')).toBeVisible();
  await expect(page.getByRole('link', { name: 'Keyword 1', exact: true })).toBeVisible();

  await page.getByRole('button', { name: /Ключевые слова/ }).click();
  await expect(page.getByText('Найдено: 25')).toBeVisible();
  await page.getByRole('button', { name: 'Страница 3' }).click();
  await expect(page.getByRole('link', { name: 'Keyword 21' })).toBeVisible();
  await expect(page).toHaveURL(/\?q=search\+engines&mode=bm25&page=3$/);

  await page.goBack();
  await expect(page).toHaveURL(/mode=bm25$/);
  await expect(page.getByRole('link', { name: 'Keyword 1', exact: true })).toBeVisible();
});

test('compare the three modes', async ({ page }) => {
  await fakeApi(page);
  await page.goto('/?q=lucene&mode=compare');
  const row = page.getByRole('row', { name: /Keyword 25/ });
  await expect(row.getByRole('cell')).toHaveText(['25', '1', '25']);
});

test('suggestions: keyboard picks a mode, the spelling fix is offered', async ({ page }) => {
  await fakeApi(page);
  await page.goto('/');
  const box = page.getByRole('combobox', { name: 'Запрос' });

  await box.pressSequentially('apache l');
  await expect(page.getByRole('option', { name: 'Apache Lucene' })).toBeVisible();
  await box.press('ArrowDown');
  await box.press('ArrowDown');
  await box.press('Enter');
  await expect(page).toHaveURL(/\?q=apache\+l&mode=bm25$/);

  await box.fill('');
  await box.pressSequentially('elasticsearh');
  await page.getByRole('option', { name: 'elasticsearch' }).click();
  await expect(page).toHaveURL(/\?q=elasticsearch&mode=bm25$/); // the fix keeps the chosen mode
  await expect(box).toHaveValue('elasticsearch');
});

test('semantic search down: a clear message, keyword search still works', async ({ page }) => {
  await fakeApi(page, { semanticDown: true });
  await page.goto('/?q=lucene&mode=semantic');
  await expect(page.getByText('поиск по смыслу недоступен — работает поиск по словам')).toBeVisible();
  await expect(page.getByRole('alert')).toContainText('Поиск по смыслу сейчас недоступен');

  await page.getByRole('button', { name: /Ключевые слова/ }).click();
  await expect(page.getByText('Найдено: 25')).toBeVisible();
});

test('the dark theme survives a reload', async ({ page }) => {
  await fakeApi(page);
  await page.goto('/');
  await page.getByRole('button', { name: 'Тёмная' }).click();
  // The bundle is blocked: only the inline script of index.html can set the theme before the first paint.
  await page.route('**/assets/*.js', (route) => route.abort());
  await page.reload();
  await expect(page.locator('html')).toHaveAttribute('data-theme', 'dark');
  await page.unroute('**/assets/*.js');
  await page.reload();
  await expect(page.getByRole('button', { name: 'Тёмная' })).toHaveAttribute('aria-pressed', 'true');
});
