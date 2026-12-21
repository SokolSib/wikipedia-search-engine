import { IconFileText, IconSparkles } from '@tabler/icons-react';
import type { SearchMode } from '../domain/modes';
import { strings } from '../strings';
import { MODE_ICONS } from './modeIcons';
import styles from './Suggestions.module.css';

export type SuggestItem =
  | { kind: 'fix'; text: string }
  | { kind: 'article'; title: string; url: string }
  | { kind: 'search'; q: string; mode: SearchMode };

interface Props {
  id: string;
  items: readonly SuggestItem[];
  active: number;
  onPick: (item: SuggestItem) => void;
  onHover: (index: number) => void;
}

const GROUP: Record<SuggestItem['kind'], string> = {
  fix: strings.suggest.didYouMean,
  article: strings.suggest.articles,
  search: strings.suggest.searchIn,
};

function Content({ item }: { item: SuggestItem }) {
  if (item.kind === 'fix') {
    return (
      <>
        <IconSparkles size={16} aria-hidden="true" />
        <span className={styles.fix}>{item.text}</span>
      </>
    );
  }
  if (item.kind === 'article') {
    return (
      <>
        <IconFileText size={16} aria-hidden="true" />
        <span>{item.title}</span>
      </>
    );
  }
  const Icon = MODE_ICONS[item.mode];
  return (
    <>
      <Icon size={16} aria-hidden="true" />
      <span className={styles.query}>«{item.q}»</span>
      <span className={styles.mode}>{strings.modes[item.mode]}</span>
    </>
  );
}

/** The listbox under the search field; options are picked with the mouse here and with the keyboard in SearchBox. */
export function Suggestions({ id, items, active, onPick, onHover }: Props) {
  return (
    <ul id={id} role="listbox" aria-label={strings.search.label} className={styles.list} hidden={items.length === 0}>
      {items.map((item, index) => {
        const first = index === 0 || items[index - 1]?.kind !== item.kind;
        return (
          <li key={`${item.kind}-${index}`} role="presentation">
            {first && (
              <div className={styles.group} aria-hidden="true">
                {GROUP[item.kind]}
              </div>
            )}
            <div
              id={`${id}-${index}`}
              role="option"
              aria-selected={index === active}
              className={styles.option}
              onMouseDown={(event) => event.preventDefault()} // keep focus in the input
              onMouseEnter={() => onHover(index)}
              onClick={() => onPick(item)}
            >
              <Content item={item} />
            </div>
          </li>
        );
      })}
    </ul>
  );
}
