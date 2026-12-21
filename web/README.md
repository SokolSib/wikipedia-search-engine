# web

Веб-интерфейс поиска (go 6): поиск по словам (BM25), по смыслу (kNN), гибрид (RRF) и сравнение трёх режимов,
подсказки при наборе, миниатюры статей из Википедии, светлая и тёмная тема. React 19, TypeScript, Vite, TanStack
Query, CSS Modules.

## Запуск

```bash
npm ci
npm run dev        # http://localhost:5173, /api проксируется на search-api (dev.api_target в config/web.yaml)
```

Нужен работающий search-api (`uv run python -m wse_search_api`), для режимов «По смыслу» и «Гибрид» — ещё
embedding-service. В Docker: `docker compose up -d` из корня, UI — http://localhost:8080 (nginx, `/api` → search-api).

## Что умеет

- Поиск по Enter или кнопке «Найти»; запрос, режим и страница — в адресе (`?q=…&mode=bm25&page=2`), ссылкой можно
  поделиться, «Назад» возвращает к прошлому поиску.
- Режимы: «Ключевые слова» листаются на сервере, «По смыслу» и «Гибрид» берут top-50 одним запросом и листаются в
  браузере; у гибрида рядом с результатом — его места в BM25 и kNN. «Сравнить» — место статьи в трёх режимах.
- Подсказки (`GET /suggest`): статьи по началу заголовка, «возможно, вы имели в виду», «искать в режиме…»;
  клавиши ↑ ↓ Enter Esc.
- Строка статуса по `/ready`: сервис доступен, поиск по смыслу недоступен, сервис недоступен. Ошибки — простыми
  словами, с кнопкой «Повторить».

## Конфигурация

`config/web.yaml` — читается при сборке и проверяется `config.schema.json` (неизвестный ключ или значение вне
диапазона — сборка падает с именем ключа). Переопределение — `WEB__<SECTION>__<KEY>` при `npm run build`.
Параметры — [`docs/tuning.md`](../docs/tuning.md#web-configwebyaml--go-6).

## Слои

```
app → components → hooks → api, domain
```

`domain` — чистые функции (адрес, страницы, места в списках); `api` — `fetch` и DTO search-api и MediaWiki;
`hooks` — TanStack Query и состояние; `components` — разметка. Правило проверяет ESLint (`no-restricted-imports`).

## Проверки

```bash
npm run check      # tsc, ESLint, Prettier, Vitest (unit и страница с подменённым fetch), сборка
npm run e2e        # Playwright, Chromium против сборки; search-api подменён page.route
```

Первый запуск e2e: `npx playwright install --only-shell chromium`.
