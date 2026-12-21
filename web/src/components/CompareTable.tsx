// Три режима рядом (раскладка B владельца): каждая статья любой первой страницы с её местом в каждом списке.
import { config } from '../config';
import { safeArticleUrl } from '../domain/articles';
import { SEARCH_MODES } from '../domain/modes';
import { compareRows, type Hit } from '../domain/ranks';
import { errorText } from '../hooks/errorMessage';
import { useTopLists } from '../hooks/useSearch';
import { useThumbnails } from '../hooks/useThumbnails';
import { strings } from '../strings';
import styles from './CompareTable.module.css';
import { MODE_ICONS } from './modeIcons';
import { Notice } from './Notice';
import resultStyles from './Results.module.css';
import { Thumbnail } from './Thumbnail';

function ArticleLink({ url, title }: { url: string; title: string }) {
  const href = safeArticleUrl(url);
  if (!href) return <span className={styles.link}>{title}</span>;
  return (
    <a className={styles.link} href={href} target="_blank" rel="noreferrer">
      {title}
    </a>
  );
}

export function CompareTable({ q }: { q: string }) {
  const lists = useTopLists(q, SEARCH_MODES);
  const loaded = Object.fromEntries(
    lists.flatMap(({ mode, result }) => (result.data ? [[mode, result.data.hits] as const] : [])),
  ) as Partial<Record<(typeof SEARCH_MODES)[number], Hit[]>>;
  const rows = compareRows(loaded, config.search.page_size);
  const thumbnails = useThumbnails(rows.map((row) => row.url));
  const failed = lists.filter(({ result }) => result.error);
  const pending = lists.some(({ result }) => result.isPending);

  return (
    <section aria-label={strings.modes.compare}>
      <p className={resultStyles.summary}>
        <span className={resultStyles.hint}>{strings.compare.hint}</span>
      </p>
      {failed.map(({ mode, result }) => (
        <Notice key={mode} tone="error" onRetry={() => void result.refetch()}>
          {strings.modes[mode]}: {strings.errors[errorText(result.error)]}
        </Notice>
      ))}
      {pending && rows.length === 0 ? (
        <p className={resultStyles.summary}>{strings.results.loading}</p>
      ) : rows.length === 0 ? (
        // У каждого упавшего режима уже есть своё уведомление; «ничего не найдено» — только если ни один режим не упал.
        failed.length === 0 && <Notice tone="info">{strings.results.nothing(q)}</Notice>
      ) : (
        <div className={styles.scroll}>
          <table className={styles.table}>
            <thead>
              <tr>
                <th scope="col">{strings.compare.article}</th>
                {lists.map(({ mode, result }) => {
                  const Icon = MODE_ICONS[mode];
                  return (
                    <th key={mode} scope="col" className={styles.rank}>
                      <span className={styles.head}>
                        <Icon size={16} aria-hidden="true" />
                        {strings.modes[mode]}
                      </span>
                      <span className={styles.ms}>{result.data ? strings.results.ms(result.data.ms) : '…'}</span>
                    </th>
                  );
                })}
              </tr>
            </thead>
            <tbody>
              {rows.map((row) => (
                <tr key={row.url}>
                  <th scope="row">
                    <span className={styles.article}>
                      <Thumbnail title={row.title} src={thumbnails.get(row.url)} />
                      <ArticleLink url={row.url} title={row.title} />
                    </span>
                  </th>
                  {SEARCH_MODES.map((mode) => {
                    const place = row.ranks[mode];
                    return (
                      <td key={mode} className={styles.rank} data-top={place !== undefined && place <= 3}>
                        {place ?? '—'}
                      </td>
                    );
                  })}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </section>
  );
}
