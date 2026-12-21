// Failure -> which text the UI shows (strings.errors); raw server messages never reach the page.
import { ApiError } from '../api/errors';

export type ErrorText = 'network' | 'timeout' | 'validation' | 'embedding' | 'index' | 'unavailable' | 'generic';

export function errorText(error: unknown): ErrorText {
  if (!(error instanceof ApiError)) return 'generic';
  if (error.kind === 'network') return 'network';
  if (error.kind === 'timeout') return 'timeout';
  // No JSON error body: nginx answered for search-api (it is down or slow), not search-api itself.
  if (error.code === 'http' && (error.status === 502 || error.status === 503)) return 'unavailable';
  if (error.code === 'http' && error.status === 504) return 'timeout';
  switch (error.code) {
    case 'validation_error':
      return 'validation';
    case 'embedding_unavailable':
    case 'embedding_timeout':
    case 'embedding_error':
      return 'embedding';
    case 'index_unavailable':
      return 'index';
    case 'search_unavailable':
      return 'unavailable';
    case 'search_timeout':
      return 'timeout';
    default:
      return 'generic';
  }
}
