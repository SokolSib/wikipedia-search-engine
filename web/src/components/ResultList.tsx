// One mode's page of results: thumbnail, title, address, raw score; in the hybrid mode also the BM25 and kNN places.
import { displayUrl, safeArticleUrl } from '../domain/articles';
import type { SearchMode } from '../domain/modes';
import type { Hit } from '../domain/ranks';
import { useThumbnails } from '../hooks/useThumbnails';
import { strings } from '../strings';
import styles from './ResultList.module.css';
import { Thumbnail } from './Thumbnail';

interface Props {
  mode: SearchMode;
  hits: readonly Hit[];
  /** Number of the first hit (1 on the first page). */
  start: number;
  /** Hybrid only: url -> place in the BM25 and kNN lists. */
  sources?: { bm25: Map<string, number>; semantic: Map<string, number> };
  stale: boolean;
}

export function ResultList({ mode, hits, start, sources, stale }: Props) {
  const thumbnails = useThumbnails(hits.map((hit) => hit.url));
  return (
    <ol className={styles.list} start={start} aria-busy={stale} data-stale={stale}>
      {hits.map((hit) => {
        const href = safeArticleUrl(hit.url);
        return (
          <li key={hit.url} className={styles.item}>
            <Thumbnail title={hit.title} src={thumbnails.get(hit.url)} />
            <div className={styles.body}>
              {href ? (
                <a className={styles.title} href={href} target="_blank" rel="noreferrer">
                  {hit.title}
                </a>
              ) : (
                <span className={styles.title}>{hit.title}</span>
              )}
              <div className={styles.url}>{displayUrl(hit.url)}</div>
              <div className={styles.meta}>
                <span title={strings.results.scoreHint[mode]}>
                  {strings.results.score} <code>{hit.score.toFixed(mode === 'hybrid' ? 4 : 3)}</code>
                </span>
                {sources && (
                  <>
                    <span className={styles.badge}>
                      {strings.results.placeIn(strings.tech.bm25, sources.bm25.get(hit.url))}
                    </span>
                    <span className={styles.badge}>
                      {strings.results.placeIn(strings.tech.semantic, sources.semantic.get(hit.url))}
                    </span>
                  </>
                )}
              </div>
            </div>
          </li>
        );
      })}
    </ol>
  );
}
