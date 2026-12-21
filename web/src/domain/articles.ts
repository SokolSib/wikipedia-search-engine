// Article helpers: the Wikipedia title of a page URL (for thumbnails) and the letter of its placeholder tile.
export function wikiTitleOf(url: string): string | null {
  const match = /\/wiki\/([^?#]+)/u.exec(url);
  if (!match?.[1]) return null;
  try {
    return decodeURIComponent(match[1]).replace(/_/gu, ' ');
  } catch {
    return null;
  }
}

export function initialOf(title: string): string {
  const letter = [...title.trim()].find((char) => /\p{L}|\p{N}/u.test(char));
  return (letter ?? '?').toUpperCase();
}

/** en.wikipedia.org › wiki › Apache_Lucene — the address as a breadcrumb, like search engines show it. */
export function displayUrl(url: string): string {
  try {
    const parsed = new URL(url);
    return [parsed.host, ...parsed.pathname.split('/').filter(Boolean).map(decodeURIComponent)].join(' › ');
  } catch {
    return url;
  }
}
