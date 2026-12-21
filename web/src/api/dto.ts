// Контракты search-api в том виде, в каком их читает UI (services/search_api/README.md).
export interface HitDto {
  title: string;
  url: string;
  score: number;
}

export interface SearchResponseDto {
  hits: HitDto[];
  total: number;
  from: number;
  size: number;
}

export interface RankedResponseDto {
  hits: HitDto[];
}

export interface SuggestResponseDto {
  articles: { title: string; url: string }[];
  did_you_mean: string | null;
}

export interface ReadyResponseDto {
  status: 'ready' | 'not_ready';
  checks: Record<string, string>;
}

export interface ErrorResponseDto {
  error: { code: string; message: string; details?: { loc: string; msg: string }[] };
}
