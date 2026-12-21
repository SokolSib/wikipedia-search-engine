// Query defaults of the whole UI: repeat a GET only when the failure is temporary (D-go6-10: http.retry).
import { QueryClient } from '@tanstack/react-query';
import { ApiError } from '../api/errors';
import { config } from '../config';

export function shouldRetry(failureCount: number, error: unknown, retries = config.http.retry): boolean {
  return error instanceof ApiError && error.retryable && failureCount < retries;
}

export function createQueryClient(): QueryClient {
  return new QueryClient({
    defaultOptions: {
      queries: {
        retry: (count, error) => shouldRetry(count, error),
        staleTime: 60_000, // the index changes only when the indexer runs
        refetchOnWindowFocus: false,
      },
    },
  });
}
