export class NexusError extends Error {
  constructor(message: string) {
    super(message);
    this.name = "NexusError";
  }
}

export class NexusAPIError extends NexusError {
  readonly statusCode: number;
  readonly code: string | undefined;
  readonly detail: unknown;
  readonly correlationId: string | undefined;
  readonly body: unknown;

  constructor(
    message: string,
    init: {
      statusCode: number;
      code?: string;
      detail?: unknown;
      correlationId?: string;
      body?: unknown;
    },
  ) {
    super(message);
    this.name = "NexusAPIError";
    this.statusCode = init.statusCode;
    this.code = init.code;
    this.detail = init.detail;
    this.correlationId = init.correlationId;
    this.body = init.body;
  }
}

export class NexusAuthError extends NexusAPIError {
  constructor(message: string, init: ConstructorParameters<typeof NexusAPIError>[1]) {
    super(message, init);
    this.name = "NexusAuthError";
  }
}

export class NexusNotFoundError extends NexusAPIError {
  constructor(message: string, init: ConstructorParameters<typeof NexusAPIError>[1]) {
    super(message, init);
    this.name = "NexusNotFoundError";
  }
}

export class NexusConflictError extends NexusAPIError {
  constructor(message: string, init: ConstructorParameters<typeof NexusAPIError>[1]) {
    super(message, init);
    this.name = "NexusConflictError";
  }
}

export class NexusRateLimitError extends NexusAPIError {
  readonly retryAfter: number | undefined;

  constructor(
    message: string,
    init: ConstructorParameters<typeof NexusAPIError>[1] & { retryAfter?: number },
  ) {
    super(message, init);
    this.name = "NexusRateLimitError";
    this.retryAfter = init.retryAfter;
  }
}

export class NexusTimeoutError extends NexusError {
  constructor(message: string) {
    super(message);
    this.name = "NexusTimeoutError";
  }
}

export class NexusStreamError extends NexusError {
  constructor(message: string) {
    super(message);
    this.name = "NexusStreamError";
  }
}

export function errorFromResponse(
  statusCode: number,
  body: unknown,
  correlationId?: string,
  retryAfter?: number,
): NexusAPIError {
  const parsed = parseErrorBody(body);
  const cid = correlationId ?? parsed.correlationId;
  const message = messageFor(statusCode, parsed.detail);
  const init = {
    statusCode,
    code: parsed.code,
    detail: parsed.detail,
    correlationId: cid,
    body,
  };
  if (statusCode === 401 || statusCode === 403) return new NexusAuthError(message, init);
  if (statusCode === 404) return new NexusNotFoundError(message, init);
  if (statusCode === 409) return new NexusConflictError(message, init);
  if (statusCode === 429) return new NexusRateLimitError(message, { ...init, retryAfter });
  return new NexusAPIError(message, init);
}

function parseErrorBody(body: unknown): { detail: unknown; code?: string; correlationId?: string } {
  if (!body || typeof body !== "object") return { detail: body };
  const record = body as Record<string, unknown>;
  let detail: unknown = "detail" in record ? record.detail : body;
  let code = typeof record.code === "string" ? record.code : undefined;
  let correlationId = typeof record.correlation_id === "string" ? record.correlation_id : undefined;
  if (detail && typeof detail === "object") {
    const nested = detail as Record<string, unknown>;
    if (!code && typeof nested.code === "string") code = nested.code;
    if (!correlationId && typeof nested.correlation_id === "string") correlationId = nested.correlation_id;
    if (nested.detail !== undefined) detail = nested.detail;
  }
  return { detail, code, correlationId };
}

function messageFor(statusCode: number, detail: unknown): string {
  if (typeof detail === "string" && detail.trim()) return detail;
  if (Array.isArray(detail)) {
    const parts = detail.map((item) =>
      item && typeof item === "object" && "msg" in item ? String((item as { msg: unknown }).msg) : String(item),
    );
    if (parts.length) return parts.join("; ");
  }
  return `Nexus RAG API request failed with HTTP ${statusCode}`;
}
