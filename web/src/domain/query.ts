// What the user typed -> what is sent: spaces collapsed, length capped like search-api (query.max_len).
export function normalizeQuery(text: string, maxLength: number): string {
  return text.replace(/\s+/gu, ' ').trim().slice(0, maxLength).trim();
}

export function isSearchable(text: string): boolean {
  return text.trim().length > 0;
}
