// The search field with suggestions (D-go6-15 A): "did you mean", articles by title, "search in mode" × 3.
// ARIA combobox pattern: focus stays in the input, ↑ ↓ move the active option, Enter takes it, Esc closes the list.
import { IconSearch, IconX } from '@tabler/icons-react';
import { useId, useRef, useState, type FormEvent, type KeyboardEvent } from 'react';
import { config } from '../config';
import { safeArticleUrl } from '../domain/articles';
import { SEARCH_MODES, type SearchMode } from '../domain/modes';
import { normalizeQuery } from '../domain/query';
import { useSuggest } from '../hooks/useSuggest';
import { strings } from '../strings';
import styles from './SearchBox.module.css';
import { Suggestions, type SuggestItem } from './Suggestions';

interface Props {
  value: string;
  onChange: (value: string) => void;
  /** Search `q`; `mode` set when the user picked "search in mode". */
  onSearch: (q: string, mode?: SearchMode) => void;
}

export function SearchBox({ value, onChange, onSearch }: Props) {
  const [open, setOpen] = useState(false);
  const [active, setActive] = useState(-1);
  const input = useRef<HTMLInputElement>(null);
  const listId = useId();
  const suggestion = useSuggest(value, open);
  const q = normalizeQuery(value, config.search.max_query_len);

  // A new answer reorders the list: the highlighted index would point at another option.
  const [answer, setAnswer] = useState(suggestion.data);
  if (answer !== suggestion.data) {
    setAnswer(suggestion.data);
    setActive(-1);
  }

  const items: SuggestItem[] = [];
  // The fix replaces the whole query: offer it only for exactly what is typed now, not for an older answer.
  if (suggestion.data?.did_you_mean && suggestion.fresh && suggestion.q === q) {
    items.push({ kind: 'fix', text: suggestion.data.did_you_mean });
  }
  for (const article of suggestion.data?.articles ?? []) items.push({ kind: 'article', ...article });
  if (q.length >= config.suggest.min_chars && config.suggest.enabled) {
    for (const mode of SEARCH_MODES) items.push({ kind: 'search', q, mode });
  }
  const shown = open && items.length > 0;

  const close = () => {
    setOpen(false);
    setActive(-1);
  };

  const take = (item: SuggestItem) => {
    close();
    if (item.kind === 'article') {
      const href = safeArticleUrl(item.url);
      if (href) window.open(href, '_blank', 'noopener,noreferrer');
    } else if (item.kind === 'fix') {
      onChange(item.text);
      onSearch(item.text);
    } else {
      onSearch(item.q, item.mode);
    }
  };

  const submit = (event: FormEvent) => {
    event.preventDefault();
    const picked = shown && active >= 0 ? items[active] : undefined;
    if (picked) take(picked);
    else if (q) {
      close();
      onSearch(q);
    }
  };

  const onKeyDown = (event: KeyboardEvent<HTMLInputElement>) => {
    if (event.key === 'ArrowDown' || event.key === 'ArrowUp') {
      event.preventDefault();
      if (!open) {
        setOpen(true);
        return;
      }
      if (!items.length) return;
      const step = event.key === 'ArrowDown' ? 1 : -1;
      // -1 is the input itself: ↓ from the last option and ↑ from the first come back to what was typed
      setActive((current) => {
        const next = current + step;
        if (next >= items.length) return -1;
        return next < -1 ? items.length - 1 : next;
      });
    } else if (event.key === 'Escape' && shown) {
      event.preventDefault();
      close();
    }
  };

  return (
    <form className={styles.form} role="search" onSubmit={submit}>
      <div className={styles.field}>
        <IconSearch className={styles.lens} size={18} stroke={2} aria-hidden="true" />
        <input
          ref={input}
          id="q"
          className={styles.input}
          type="search"
          name="q"
          value={value}
          maxLength={config.search.max_query_len}
          placeholder={strings.search.placeholder}
          aria-label={strings.search.label}
          role="combobox"
          aria-autocomplete="list"
          aria-expanded={shown}
          aria-controls={listId}
          aria-activedescendant={shown && active >= 0 ? `${listId}-${active}` : undefined}
          autoComplete="off"
          spellCheck={false}
          onChange={(event) => {
            onChange(event.target.value);
            setOpen(true);
            setActive(-1);
          }}
          onFocus={() => setOpen(true)}
          onBlur={close}
          onKeyDown={onKeyDown}
        />
        {value && (
          <button
            type="button"
            className={styles.clear}
            aria-label={strings.search.clear}
            title={strings.search.clear}
            onMouseDown={(event) => event.preventDefault()}
            onClick={() => {
              onChange('');
              input.current?.focus();
            }}
          >
            <IconX size={16} aria-hidden="true" />
          </button>
        )}
        <Suggestions id={listId} items={shown ? items : []} active={active} onPick={take} />
      </div>
      <button className={styles.submit} type="submit">
        {strings.search.submit}
      </button>
    </form>
  );
}
