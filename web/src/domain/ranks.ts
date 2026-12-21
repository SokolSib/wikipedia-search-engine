// Places of an article in each mode: badges of the hybrid list and the comparison table.
import type { SearchMode } from './modes';

export interface Hit {
  title: string;
  url: string;
  score: number;
}

export type Ranks = Partial<Record<SearchMode, number>>;

/** url -> place from 1, in the order of the list. */
export function rankMap(hits: readonly Hit[]): Map<string, number> {
  return new Map(hits.map((hit, index) => [hit.url, index + 1]));
}

export interface CompareRow {
  title: string;
  url: string;
  ranks: Ranks;
}

/**
 * Rows of the comparison: every article of the first `shown` places of any mode, with its place in each full list
 * (so an article 12th by BM25 shows 12, not a dash). Ordered by its best place, then by title.
 */
export function compareRows(lists: Partial<Record<SearchMode, readonly Hit[]>>, shown: number): CompareRow[] {
  const maps = Object.fromEntries(Object.entries(lists).map(([mode, hits]) => [mode, rankMap(hits ?? [])])) as Partial<
    Record<SearchMode, Map<string, number>>
  >;
  const rows = new Map<string, CompareRow>();
  for (const hits of Object.values(lists)) {
    for (const hit of (hits ?? []).slice(0, shown)) {
      if (rows.has(hit.url)) continue;
      const ranks: Ranks = {};
      for (const [other, map] of Object.entries(maps) as [SearchMode, Map<string, number>][]) {
        const place = map.get(hit.url);
        if (place !== undefined) ranks[other] = place;
      }
      rows.set(hit.url, { title: hit.title, url: hit.url, ranks });
    }
  }
  const best = (row: CompareRow) => Math.min(...Object.values(row.ranks));
  return [...rows.values()].sort((a, b) => best(a) - best(b) || a.title.localeCompare(b.title));
}
