// Арифметика страниц, общая для серверной пагинации (BM25) и браузерной (kNN, RRF top k).
export function pageCount(total: number, pageSize: number): number {
  return Math.max(1, Math.ceil(total / pageSize));
}

export function offsetOf(page: number, pageSize: number): number {
  return (page - 1) * pageSize;
}

export function slicePage<T>(items: readonly T[], page: number, pageSize: number): T[] {
  const start = offsetOf(page, pageSize);
  return items.slice(start, start + pageSize);
}

export type PagerItem = number | 'gap';

/** 1 … 4 5 [6] 7 8 … 20: первая, последняя и по `around` страниц с каждой стороны от текущей. */
export function pagerItems(current: number, total: number, around = 2): PagerItem[] {
  const pages = new Set<number>([1, total]);
  for (let page = current - around; page <= current + around; page += 1) {
    if (page >= 1 && page <= total) pages.add(page);
  }
  const sorted = [...pages].sort((a, b) => a - b);
  const items: PagerItem[] = [];
  sorted.forEach((page, index) => {
    const previous = sorted[index - 1];
    if (previous !== undefined && page - previous > 1) items.push(page - previous === 2 ? previous + 1 : 'gap');
    items.push(page);
  });
  return items;
}
