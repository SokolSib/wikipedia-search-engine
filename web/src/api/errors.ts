// Один тип ошибки для любого неудачного запроса: UI выбирает текст по `kind` и `code`, сырые сообщения не показывает.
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

  /** Стоит повторить GET: соединение не удалось, сервис временно недоступен или прокси не нашёл за собой
   *  сервиса (502 от nginx приходит без JSON-тела, поэтому его code остаётся 'http'). */
  get retryable(): boolean {
    return this.kind === 'network' || this.status === 503 || (this.status === 502 && this.code === 'http');
  }
}
