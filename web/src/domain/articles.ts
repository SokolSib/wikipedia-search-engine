// Хелперы статей: заголовок Википедии по URL страницы (для миниатюр), буква плитки-заглушки и сама ссылка —
// только если она http(s).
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

/** en.wikipedia.org › wiki › Apache_Lucene — адрес в виде хлебных крошек, как его показывают поисковики. */
export function displayUrl(url: string): string {
  try {
    const parsed = new URL(url);
    return [parsed.host, ...parsed.pathname.split('/').filter(Boolean).map(decodeURIComponent)].join(' › ');
  } catch {
    return url;
  }
}

/** URL как цель ссылки, только если он http(s): URL `javascript:` или `data:` из API никогда не открывается. */
export function safeArticleUrl(url: string): string | undefined {
  return /^https?:\/\//iu.test(url) ? url : undefined;
}
