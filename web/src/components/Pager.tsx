import { IconChevronLeft, IconChevronRight } from '@tabler/icons-react';
import { pagerItems } from '../domain/paging';
import { strings } from '../strings';
import styles from './Pager.module.css';

export function Pager({ page, pages, onPage }: { page: number; pages: number; onPage: (page: number) => void }) {
  if (pages <= 1) return null;
  return (
    <nav className={styles.pager} aria-label={strings.pager.label}>
      <button type="button" disabled={page <= 1} onClick={() => onPage(page - 1)}>
        <IconChevronLeft size={16} aria-hidden="true" />
        {strings.pager.previous}
      </button>
      {pagerItems(page, pages).map((item, index) =>
        item === 'gap' ? (
          <span key={`gap-${index}`} className={styles.gap} aria-hidden="true">
            …
          </span>
        ) : (
          <button
            key={item}
            type="button"
            aria-current={item === page ? 'page' : undefined}
            aria-label={strings.pager.page(item)}
            onClick={() => onPage(item)}
          >
            {item}
          </button>
        ),
      )}
      <button type="button" disabled={page >= pages} onClick={() => onPage(page + 1)}>
        {strings.pager.next}
        <IconChevronRight size={16} aria-hidden="true" />
      </button>
    </nav>
  );
}
