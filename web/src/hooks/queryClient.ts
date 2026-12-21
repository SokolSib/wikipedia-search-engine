// Умолчания запросов всего UI: повторять GET только при временном сбое (D-go6-10: http.retry).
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
        staleTime: 60_000, // индекс меняется только при запуске индексатора
        refetchOnWindowFocus: false,
      },
    },
  });
}
