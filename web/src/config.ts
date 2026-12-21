// Values of config/web.yaml, checked by tooling/webConfig.ts and inlined by Vite at build time (define).
import type { SearchMode } from './domain/modes';

export interface WebConfig {
  search: {
    default_mode: SearchMode;
    page_size: number;
    vector_top_k: number;
    max_query_len: number;
    max_window: number;
  };
  suggest: { enabled: boolean; min_chars: number; debounce_ms: number; size: number };
  thumbnails: { enabled: boolean; size_px: number; api_url: string };
  http: { timeout_ms: number; retry: number };
}

declare const __WEB_CONFIG__: WebConfig;
declare const __APP_VERSION__: string;

export const config: WebConfig = __WEB_CONFIG__;
export const appVersion: string = __APP_VERSION__;
export const REPOSITORY_URL = 'https://github.com/SokolSib/wikipedia-search-engine';
