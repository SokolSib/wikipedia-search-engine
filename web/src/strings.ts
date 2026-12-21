// Every visible text of the UI in one place (D-go6-13 A: Russian interface).
import type { ViewMode } from './domain/modes';

export const strings = {
  appName: 'WikiSearch',
  tagline: 'Поиск по статьям английской Википедии: по словам, по смыслу и вместе',
  nav: { about: 'Как это работает', api: 'API', github: 'GitHub' },
  theme: { label: 'Тема', light: 'Светлая', dark: 'Тёмная', system: 'Как в системе' },
  status: {
    checking: 'проверяем сервис…',
    ready: 'сервис доступен',
    'bm25-only': 'поиск по смыслу недоступен — работает поиск по словам',
    down: 'сервис поиска недоступен',
  },
  search: {
    label: 'Запрос',
    placeholder: 'how search engines work',
    submit: 'Найти',
    clear: 'Очистить',
  },
  suggest: {
    didYouMean: 'Возможно, вы имели в виду',
    articles: 'Статьи',
    searchIn: 'Искать запрос',
  },
  modes: {
    bm25: 'Ключевые слова',
    semantic: 'По смыслу',
    hybrid: 'Гибрид',
    compare: 'Сравнить',
  } satisfies Record<ViewMode, string>,
  modeHints: {
    bm25: 'BM25: совпадение слов, заголовок весит втрое больше текста',
    semantic: 'kNN: близость смысла запроса и статьи (all-MiniLM-L6-v2)',
    hybrid: 'RRF: слияние списков BM25 и kNN по местам',
    compare: 'Место каждой статьи в трёх режимах',
  } satisfies Record<ViewMode, string>,
  tech: { bm25: 'BM25', semantic: 'kNN', hybrid: 'RRF' },
  results: {
    found: (total: number) => `Найдено: ${total}`,
    top: (count: number) => `Топ-${count} ближайших`,
    ms: (ms: number) => `${ms} мс`,
    score: 'score',
    scoreHint: {
      bm25: 'BM25 не нормирован: сравним только внутри одной выдачи',
      semantic: 'cosine, (1 + cos) / 2 — от 0 до 1',
      hybrid: 'RRF — сумма 1 / (60 + место) по двум спискам',
    },
    placeIn: (tech: string, place: number | undefined) => `${tech} ${place ? `№${place}` : '—'}`,
    nothing: (q: string) => `По запросу «${q}» ничего не найдено`,
    nothingHint: 'Попробуйте другие слова или режим «По смыслу» — он находит статьи и без совпадения слов.',
    loading: 'Ищем…',
  },
  compare: {
    article: 'Статья',
    hint: 'Место статьи в каждом режиме; первые три — жирным. Наведите на строку, чтобы выделить её.',
  },
  pager: { label: 'Страницы', previous: 'Назад', next: 'Далее', page: (n: number) => `Страница ${n}` },
  start: {
    title: 'Что ищем?',
    text: 'Сто статей Википедии вокруг Elasticsearch: поисковые системы, базы данных, история программирования. Попробуйте:',
    examples: [
      'how search engines work',
      'inverted index',
      'elasticsearh',
      'fork of elasticsearch',
      'first programmer',
    ],
  },
  about: {
    title: 'Три способа искать',
    items: [
      [
        'Ключевые слова (BM25)',
        'Находит статьи, где есть слова запроса; совпадение в заголовке весит втрое больше. Хорош для точных терминов и имён.',
      ],
      [
        'По смыслу (kNN)',
        'Запрос и статьи превращаются в векторы модели all-MiniLM-L6-v2; ближайшие по смыслу — выше. Находит и без общих слов, прощает опечатки.',
      ],
      [
        'Гибрид (RRF)',
        'Объединяет оба списка по местам: статья, высоко стоящая в обоих, поднимается. Лучшее качество на нашем наборе запросов.',
      ],
    ] as const,
    note: 'Качество (nDCG@10, 25 размеченных запросов): BM25 0.829 · по смыслу 0.867 · гибрид 0.882.',
  },
  errors: {
    network: 'Нет связи с сервисом поиска. Проверьте, что он запущен, и повторите.',
    timeout: 'Сервис поиска не ответил вовремя. Повторите запрос.',
    validation: 'Запрос не подходит: он слишком длинный или в нём слишком много слов.',
    embedding: 'Поиск по смыслу сейчас недоступен. Поиск по словам работает.',
    index: 'Индекс ещё не построен: запустите indexer.',
    unavailable: 'Сервис поиска временно недоступен. Повторите чуть позже.',
    generic: 'Не удалось выполнить поиск. Повторите запрос.',
    retry: 'Повторить',
  },
  footer: (version: string) => `wikipedia-search-engine · web ${version}`,
};
