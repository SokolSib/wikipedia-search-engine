// Article helpers: the Wikipedia title of a page URL (for thumbnails), the letter of its placeholder tile and the link
// itself only when it is http(s).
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

/** The URL as a link target only when it is http(s): a `javascript:` or `data:` URL from the API is never opened. */
export function safeArticleUrl(url: string): string | undefined {
  return /^https?:\/\//iu.test(url) ? url : undefined;
}
