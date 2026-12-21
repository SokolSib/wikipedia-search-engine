import { describe, expect, it } from 'vitest';
import { displayUrl, initialOf, safeArticleUrl, wikiTitleOf } from './articles';
import { isViewMode, pagesOnServer } from './modes';
import { pageCount, pagerItems, slicePage } from './paging';
import { normalizeQuery } from './query';
import { compareRows, rankMap, type Hit } from './ranks';
import { parseSearchState, toSearchString } from './urlState';

const hit = (title: string): Hit => ({ title, url: `https://en.wikipedia.org/wiki/${title}`, score: 1 });

describe('query', () => {
  it('collapses spaces and caps the length like search-api', () => {
    expect(normalizeQuery('  how   search\tengines ', 256)).toBe('how search engines');
    expect(normalizeQuery('abcdef', 3)).toBe('abc');
  });
});

describe('url state', () => {
  it('reads q, mode and page with defaults for bad values', () => {
    expect(parseSearchState('?q=lucene&mode=bm25&page=3', 'hybrid')).toEqual({ q: 'lucene', mode: 'bm25', page: 3 });
    expect(parseSearchState('?q=x&mode=evil&page=-2', 'hybrid')).toEqual({ q: 'x', mode: 'hybrid', page: 1 });
    expect(parseSearchState('?page=1.5', 'hybrid').page).toBe(1);
  });

  it('writes only what differs from the defaults', () => {
    expect(toSearchString({ q: 'a b', mode: 'hybrid', page: 1 }, 'hybrid')).toBe('?q=a+b');
    expect(toSearchString({ q: 'x', mode: 'compare', page: 2 }, 'hybrid')).toBe('?q=x&mode=compare&page=2');
    expect(toSearchString({ q: '', mode: 'hybrid', page: 1 }, 'hybrid')).toBe('');
  });

  it('knows the view modes', () => {
    expect(isViewMode('compare')).toBe(true);
    expect(isViewMode('knn')).toBe(false);
    expect(pagesOnServer('bm25')).toBe(true);
    expect(pagesOnServer('semantic')).toBe(false);
  });
});

describe('paging', () => {
  it('counts and slices pages', () => {
    expect(pageCount(0, 10)).toBe(1);
    expect(pageCount(50, 10)).toBe(5);
    expect(pageCount(51, 10)).toBe(6);
    expect(slicePage([1, 2, 3, 4, 5], 2, 2)).toEqual([3, 4]);
  });

  it('shows first, last and neighbours with gaps', () => {
    expect(pagerItems(1, 3)).toEqual([1, 2, 3]);
    expect(pagerItems(6, 20)).toEqual([1, 'gap', 4, 5, 6, 7, 8, 'gap', 20]);
    expect(pagerItems(4, 7)).toEqual([1, 2, 3, 4, 5, 6, 7]); // разрыв в одну страницу показывает саму страницу
  });
});

describe('ranks', () => {
  it('maps urls to places from 1', () => {
    expect(rankMap([hit('A'), hit('B')]).get(hit('B').url)).toBe(2);
  });

  it('compares modes by the places in the full lists', () => {
    const rows = compareRows(
      { bm25: [hit('A'), hit('B'), hit('C')], semantic: [hit('C'), hit('A')], hybrid: [hit('A'), hit('C')] },
      1,
    );
    expect(rows.map((row) => row.title)).toEqual(['A', 'C']);
    expect(rows[1]?.ranks).toEqual({ bm25: 3, semantic: 1, hybrid: 2 });
  });
});

describe('articles', () => {
  it('reads the Wikipedia title from the url', () => {
    expect(wikiTitleOf('https://en.wikipedia.org/wiki/Apache_Lucene')).toBe('Apache Lucene');
    expect(wikiTitleOf('https://en.wikipedia.org/wiki/C%2B%2B')).toBe('C++');
    expect(wikiTitleOf('https://example.org/x')).toBeNull();
  });

  it('takes the first letter or digit for the tile', () => {
    expect(initialOf('"Hello" world')).toBe('H');
    expect(initialOf('élan')).toBe('É');
    expect(initialOf('...')).toBe('?');
  });

  it('shows the address as a breadcrumb', () => {
    expect(displayUrl('https://en.wikipedia.org/wiki/Ra%C3%BAl_Rojas')).toBe('en.wikipedia.org › wiki › Raúl_Rojas');
  });

  it('links only http(s) addresses', () => {
    expect(safeArticleUrl('https://en.wikipedia.org/wiki/Lucene')).toBe('https://en.wikipedia.org/wiki/Lucene');
    expect(safeArticleUrl('HTTP://example.org/x')).toBe('HTTP://example.org/x');
    expect(safeArticleUrl('javascript:alert(1)')).toBeUndefined();
    expect(safeArticleUrl(' https://example.org')).toBeUndefined();
    expect(safeArticleUrl('data:text/html,x')).toBeUndefined();
    expect(safeArticleUrl('//example.org/x')).toBeUndefined();
  });
});
