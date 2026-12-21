// What works right now, from /ready: the status line under the header and the hint that semantic search is down.
import { useQuery } from '@tanstack/react-query';
import { ready } from '../api/searchApi';
import { config } from '../config';

export type Availability = 'checking' | 'ready' | 'bm25-only' | 'down';

export function availabilityOf(checks: Record<string, string> | undefined, failed: boolean): Availability {
  if (failed) return 'down';
  if (!checks) return 'checking';
  if (checks.elasticsearch !== 'ok' || checks.index !== 'ok') return 'down';
  return checks.embedding === 'ok' ? 'ready' : 'bm25-only';
}

export function useReadiness(): Availability {
  const query = useQuery({
    queryKey: ['ready'],
    queryFn: ({ signal }) => ready({ signal, timeoutMs: config.http.timeout_ms }),
    refetchInterval: 30_000,
    staleTime: 0,
    retry: false,
  });
  return availabilityOf(query.data?.checks, query.isError);
}
