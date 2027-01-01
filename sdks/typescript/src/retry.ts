export interface RetryConfig {
  maxRetries: number;
  backoffBase: number;
  backoffMax: number;
  jitter: number;
}

export const defaultRetry: RetryConfig = {
  maxRetries: 3,
  backoffBase: 0.5,
  backoffMax: 8,
  jitter: 0.1,
};

const RETRYABLE = new Set([429, 500, 502, 503, 504]);
const IDEMPOTENT = new Set(["GET", "HEAD", "PUT", "DELETE", "OPTIONS"]);

export function shouldRetry(method: string, status: number, attempt: number, maxRetries: number): boolean {
  if (attempt >= maxRetries || !RETRYABLE.has(status)) return false;
  if (status === 429 || status === 502 || status === 503 || status === 504) return true;
  return IDEMPOTENT.has(method.toUpperCase());
}

export function backoffSeconds(attempt: number, config: RetryConfig, retryAfter?: number): number {
  if (retryAfter !== undefined && retryAfter >= 0) return Math.min(retryAfter, config.backoffMax);
  const delay = Math.min(config.backoffMax, config.backoffBase * 2 ** attempt);
  return delay + (config.jitter ? Math.random() * config.jitter : 0);
}

export function parseRetryAfter(value: string | null): number | undefined {
  if (!value) return undefined;
  const parsed = Number(value.trim());
  return Number.isFinite(parsed) ? Math.max(0, parsed) : undefined;
}

export function sleep(seconds: number): Promise<void> {
  return new Promise((resolve) => setTimeout(resolve, seconds * 1000));
}
