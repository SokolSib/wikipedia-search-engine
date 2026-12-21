// Результаты одного режима поиска: строка сводки (количество, время по замеру браузера), список и пагинатор.
import { useEffect } from 'react';
import type { SearchMode } from '../domain/modes';
import { offsetOf } from '../domain/paging';
import { rankMap } from '../domain/ranks';
import { config } from '../config';
import { errorText } from '../hooks/errorMessage';
import { useSearchPage, useTopLists } from '../hooks/useSearch';
import { strings } from '../strings';
import styles from './Results.module.css';
import { Notice } from './Notice';
import { Pager } from './Pager';
import { ResultList } from './ResultList';

interface Props {
  mode: SearchMode;
  q: string;
  page: number;
  onPage: (page: number) => void;
  /** URL просит страницу за последней (старая ссылка): перейти на последнюю страницу без записи в истории. */
  onPageOutOfRange: (page: number) => void;
}

const SOURCE_MODES = ['bm25', 'semantic'] as const;

export function ModeResults({ mode, q, page, onPage, onPageOutOfRange }: Props) {
  const result = useSearchPage(mode, q, page);
  const lastPage = result.data && !result.isStale && result.data.total > 0 ? result.data.pages : undefined;
  useEffect(() => {
    if (lastPage !== undefined && page > lastPage) onPageOutOfRange(lastPage);
  }, [lastPage, page, onPageOutOfRange]);
  const sources = useTopLists(q, SOURCE_MODES, mode === 'hybrid');
  const [bm25, semantic] = sources.map(({ result: source }) => source.data);
  const sourceRanks =
    mode === 'hybrid' && bm25 && semantic ? { bm25: rankMap(bm25.hits), semantic: rankMap(semantic.hits) } : undefined;

  if (result.error) {
    return (
      <Notice tone="error" onRetry={result.retry}>
        {strings.errors[errorText(result.error)]}
      </Notice>
    );
  }
  if (!result.data) {
    return <p className={styles.summary}>{strings.results.loading}</p>;
  }
  const { data } = result;
  if (data.total === 0) {
    return (
      <Notice tone="info">
        <p>{strings.results.nothing(q)}</p>
        <p>{strings.results.nothingHint}</p>
      </Notice>
    );
  }
  return (
    <section aria-label={strings.modes[mode]}>
      <p id="results-summary" className={styles.summary} tabIndex={-1} aria-live="polite">
        <span>{mode === 'bm25' ? strings.results.found(data.total) : strings.results.top(data.total)}</span>
        <span aria-hidden="true">·</span>
        <span>{strings.results.ms(data.ms)}</span>
        <span className={styles.hint}>{strings.modeHints[mode]}</span>
      </p>
      <ResultList
        mode={mode}
        hits={data.hits}
        start={offsetOf(data.page, config.search.page_size) + 1} // страница показанных хитов, а не той, что загружается
        sources={sourceRanks}
        stale={result.isStale}
      />
      <Pager page={page} pages={data.pages} onPage={onPage} />
    </section>
  );
}
