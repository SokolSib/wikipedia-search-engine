// Страница: шапка, статус, поле поиска, вкладки режимов, результаты. Сам поиск живёт в URL (D-go6-8 A).
import { useState } from 'react';
import { About } from '../components/About';
import { CompareTable } from '../components/CompareTable';
import { Header } from '../components/Header';
import { ModeResults } from '../components/ModeResults';
import { ModeTabs } from '../components/ModeTabs';
import { SearchBox } from '../components/SearchBox';
import { StartScreen } from '../components/StartScreen';
import { StatusLine } from '../components/StatusLine';
import { appVersion, config } from '../config';
import { normalizeQuery } from '../domain/query';
import { useReadiness } from '../hooks/useReadiness';
import { useUrlState } from '../hooks/useUrlState';
import { strings } from '../strings';
import styles from './App.module.css';

export function App() {
  const [state, navigate] = useUrlState();
  const availability = useReadiness();
  const q = normalizeQuery(state.q, config.search.max_query_len);
  // Поле показывает q из URL при каждом его изменении (поиск, Back, присланная ссылка); ввод меняет только поле.
  const [text, setText] = useState(state.q);
  const [shownQ, setShownQ] = useState(state.q);
  if (shownQ !== state.q) {
    setShownQ(state.q);
    setText(state.q);
  }

  const search = (query: string, mode = state.mode) => navigate({ q: query, mode, page: 1 });

  return (
    <>
      <Header onHome={() => navigate({ q: '', mode: config.search.default_mode, page: 1 })} />
      <main className={styles.main}>
        <div className={styles.searchRow}>
          <SearchBox value={text} onChange={setText} onSearch={(query, mode) => search(query, mode)} />
          <StatusLine availability={availability} />
        </div>
        {q ? (
          <>
            <ModeTabs mode={state.mode} onChange={(mode) => navigate({ ...state, q, mode, page: 1 })} />
            {state.mode === 'compare' ? (
              <CompareTable q={q} />
            ) : (
              <ModeResults
                key={state.mode}
                mode={state.mode}
                q={q}
                page={state.page}
                onPage={(page) => {
                  navigate({ ...state, q, page });
                  window.scrollTo({ top: 0 });
                  // Фокус уходит с пагинатора (его «следующая» может стать disabled) на сводку новой страницы.
                  document.getElementById('results-summary')?.focus({ preventScroll: true });
                }}
                onPageOutOfRange={(page) => navigate({ ...state, q, page }, { replace: true })}
              />
            )}
          </>
        ) : (
          <StartScreen
            onExample={(example) => {
              setText(example);
              search(example);
            }}
          />
        )}
        <About />
      </main>
      <footer className={styles.footer}>{strings.footer(appVersion)}</footer>
    </>
  );
}
