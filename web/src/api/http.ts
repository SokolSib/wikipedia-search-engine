// GET JSON с таймаутом и отменой со стороны вызывающего; сбои превращаются в ApiError.
import type { ErrorResponseDto } from './dto';
import { ApiError } from './errors';

export type Params = Record<string, string | number | undefined>;

export interface GetOptions {
  signal?: AbortSignal;
  timeoutMs: number;
  /** HTTP-статусы, тело которых всё равно является ответом (напр. 503 от /ready). */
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

/** AbortSignal.any, где он есть в браузере (Chrome 116, Safari 17.4); ниже build target Vite — то же вручную. */
function eitherSignal(a: AbortSignal, b: AbortSignal): AbortSignal {
  if (typeof AbortSignal.any === 'function') return AbortSignal.any([a, b]);
  const controller = new AbortController();
  for (const signal of [a, b]) {
    if (signal.aborted) controller.abort(signal.reason);
    else signal.addEventListener('abort', () => controller.abort(signal.reason), { once: true });
  }
  return controller.signal;
}

function timeoutSignal(ms: number): AbortSignal {
  if (typeof AbortSignal.timeout === 'function') return AbortSignal.timeout(ms);
  const controller = new AbortController();
  setTimeout(() => controller.abort(new DOMException('timeout', 'TimeoutError')), ms);
  return controller.signal;
}

export async function getJson<T>(url: string, options: GetOptions): Promise<T> {
  const timeout = timeoutSignal(options.timeoutMs);
  const signal = options.signal ? eitherSignal(options.signal, timeout) : timeout;
  let response: Response;
  try {
    response = await fetch(url, { signal, headers: { Accept: 'application/json' } });
  } catch (error) {
    if (options.signal?.aborted) throw error; // отменено вызывающим (более новый запрос): не сбой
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
