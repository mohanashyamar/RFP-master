import { errorFromResponse, NexusTimeoutError } from "./errors.js";
import {
  backoffSeconds,
  defaultRetry,
  parseRetryAfter,
  shouldRetry,
  sleep,
  type RetryConfig,
} from "./retry.js";
import { iterateSse } from "./sse.js";
import type { NexusClientOptions, StreamEvent } from "./types.js";

export class HttpTransport {
  baseUrl: string;
  apiKey: string | undefined;
  accessToken: string | undefined;
  orgId: string | undefined;
  timeoutMs: number;
  retry: RetryConfig;
  private readonly fetchImpl: typeof fetch;

  constructor(options: NexusClientOptions = {}) {
    this.baseUrl = (options.baseUrl ?? "http://localhost:8000").replace(/\/$/, "");
    this.apiKey = options.apiKey;
    this.accessToken = options.accessToken;
    this.orgId = options.orgId;
    this.timeoutMs = options.timeoutMs ?? 60_000;
    this.retry = { ...defaultRetry, maxRetries: options.maxRetries ?? defaultRetry.maxRetries };
    this.fetchImpl = options.fetch ?? fetch;
  }

  setAccessToken(token: string | undefined): void {
    this.accessToken = token;
  }

  async request<T>(
    method: string,
    path: string,
    init: {
      json?: unknown;
      params?: Record<string, string | number | boolean | undefined>;
      body?: BodyInit;
      headers?: Record<string, string>;
      timeoutMs?: number;
    } = {},
  ): Promise<T> {
    const response = await this.send(method, path, init);
    if (response.status === 204) return undefined as T;
    const contentType = response.headers.get("Content-Type") ?? "";
    if (contentType.includes("application/json")) return (await response.json()) as T;
    const text = await response.text();
    if (!text) return undefined as T;
    try {
      return JSON.parse(text) as T;
    } catch {
      return text as T;
    }
  }

  async *stream(
    method: string,
    path: string,
    json: unknown,
    timeoutMs?: number,
  ): AsyncGenerator<StreamEvent> {
    let attempt = 0;
    while (true) {
      const response = await this.raw(method, path, {
        json,
        headers: { Accept: "text/event-stream" },
        timeoutMs,
      });
      const retryAfter = parseRetryAfter(response.headers.get("Retry-After"));
      if (shouldRetry(method, response.status, attempt, this.retry.maxRetries)) {
        await sleep(backoffSeconds(attempt, this.retry, retryAfter));
        attempt += 1;
        continue;
      }
      if (!response.ok) {
        throw errorFromResponse(
          response.status,
          await readBody(response),
          response.headers.get("X-Correlation-ID") ?? undefined,
          retryAfter,
        );
      }
      yield* iterateSse(response.body);
      return;
    }
  }

  private async send(
    method: string,
    path: string,
    init: {
      json?: unknown;
      params?: Record<string, string | number | boolean | undefined>;
      body?: BodyInit;
      headers?: Record<string, string>;
      timeoutMs?: number;
    },
  ): Promise<Response> {
    let attempt = 0;
    while (true) {
      const response = await this.raw(method, path, init);
      const retryAfter = parseRetryAfter(response.headers.get("Retry-After"));
      if (shouldRetry(method, response.status, attempt, this.retry.maxRetries)) {
        await sleep(backoffSeconds(attempt, this.retry, retryAfter));
        attempt += 1;
        continue;
      }
      if (!response.ok) {
        throw errorFromResponse(
          response.status,
          await readBody(response),
          response.headers.get("X-Correlation-ID") ?? undefined,
          retryAfter,
        );
      }
      return response;
    }
  }

  private async raw(
    method: string,
    path: string,
    init: {
      json?: unknown;
      params?: Record<string, string | number | boolean | undefined>;
      body?: BodyInit;
      headers?: Record<string, string>;
      timeoutMs?: number;
    },
  ): Promise<Response> {
    const url = new URL(path.startsWith("http") ? path : `${this.baseUrl}${path}`);
    if (init.params) {
      for (const [key, value] of Object.entries(init.params)) {
        if (value !== undefined) url.searchParams.set(key, String(value));
      }
    }
    const headers = new Headers(init.headers);
    headers.set("Accept", headers.get("Accept") ?? "application/json");
    if (this.accessToken) headers.set("Authorization", `Bearer ${this.accessToken}`);
    else if (this.apiKey) headers.set("X-API-Key", this.apiKey);
    if (this.orgId) headers.set("X-Org-Id", this.orgId);
    let body = init.body;
    if (init.json !== undefined) {
      headers.set("Content-Type", "application/json");
      body = JSON.stringify(init.json);
    }
    const controller = new AbortController();
    const timer = setTimeout(() => controller.abort(), init.timeoutMs ?? this.timeoutMs);
    try {
      return await this.fetchImpl(url, { method, headers, body, signal: controller.signal });
    } catch (error) {
      if (error instanceof Error && error.name === "AbortError") {
        throw new NexusTimeoutError(`Request timed out after ${init.timeoutMs ?? this.timeoutMs}ms`);
      }
      throw error;
    } finally {
      clearTimeout(timer);
    }
  }
}

async function readBody(response: Response): Promise<unknown> {
  const text = await response.text();
  if (!text) return null;
  try {
    return JSON.parse(text);
  } catch {
    return text;
  }
}

export function encodePath(value: string): string {
  return encodeURIComponent(value);
}
