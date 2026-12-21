// GET of JSON with a timeout and the caller's cancellation; failures become ApiError.
import type { ErrorResponseDto } from './dto';
import { ApiError } from './errors';

export type Params = Record<string, string | number | undefined>;

export interface GetOptions {
  signal?: AbortSignal;
  timeoutMs: number;
  /** HTTP statuses whose body is still the answer (e.g. 503 of /ready). */
  acceptStatuses?: readonly number[];
}

export function withParams(url: string, params: Params): string {
  const query = new URLSearchParams();
  for (const [name, value] of Object.entries(params)) {
    if (value !== undefined) query.set(name, String(value));
  }
  const text = query.toString();
  return text ? `${url}?${text}` : url;
}

export async function getJson<T>(url: string, options: GetOptions): Promise<T> {
  const timeout = AbortSignal.timeout(options.timeoutMs);
  const signal = options.signal ? AbortSignal.any([options.signal, timeout]) : timeout;
  let response: Response;
  try {
    response = await fetch(url, { signal, headers: { Accept: 'application/json' } });
  } catch (error) {
    if (options.signal?.aborted) throw error; // cancelled by the caller (a newer query): not a failure
    if (timeout.aborted) throw new ApiError('timeout', `no answer in ${options.timeoutMs} ms`);
    throw new ApiError('network', error instanceof Error ? error.message : 'network error');
  }
  if (response.ok || options.acceptStatuses?.includes(response.status)) {
    try {
      return (await response.json()) as T;
    } catch (error) {
      if (options.signal?.aborted) throw error;
      if (timeout.aborted) throw new ApiError('timeout', `no answer in ${options.timeoutMs} ms`);
      throw new ApiError('http', 'the answer is not JSON', response.status, 'bad_response');
    }
  }
  const body = (await response.json().catch(() => null)) as ErrorResponseDto | null;
  throw new ApiError('http', body?.error?.message ?? response.statusText, response.status, body?.error?.code);
}
