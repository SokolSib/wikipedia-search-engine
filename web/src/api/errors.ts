// One error type for every failed request: the UI chooses its text by `kind` and `code`, never shows raw messages.
export type ApiErrorKind = 'network' | 'timeout' | 'http';

export class ApiError extends Error {
  readonly kind: ApiErrorKind;
  readonly status: number;
  readonly code: string;

  constructor(kind: ApiErrorKind, message: string, status = 0, code: string = kind) {
    super(message);
    this.name = 'ApiError';
    this.kind = kind;
    this.status = status;
    this.code = code;
  }

  /** Worth repeating a GET: the connection failed, the service is temporarily unavailable, or the proxy found no
   *  service behind it (502 from nginx carries no JSON body, so its code stays 'http'). */
  get retryable(): boolean {
    return this.kind === 'network' || this.status === 503 || (this.status === 502 && this.code === 'http');
  }
}
