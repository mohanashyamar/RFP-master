import { describe, expect, it, vi } from "vitest";
import { NexusClient } from "../src/client.js";
import { NexusAuthError, NexusNotFoundError, NexusRateLimitError } from "../src/errors.js";

function jsonResponse(status: number, body: unknown, headers: Record<string, string> = {}): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "Content-Type": "application/json", ...headers },
  });
}

function clientWith(handler: (input: RequestInfo | URL, init?: RequestInit) => Promise<Response> | Response) {
  return new NexusClient({
    baseUrl: "http://nexus.test",
    apiKey: "test-key",
    orgId: "default",
    maxRetries: 2,
    fetch: vi.fn(handler) as unknown as typeof fetch,
  });
}

describe("NexusClient", () => {
  it("sends API key and org headers", async () => {
    const fetchMock = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
      const headers = new Headers(init?.headers);
      expect(headers.get("X-API-Key")).toBe("test-key");
      expect(headers.get("X-Org-Id")).toBe("default");
      expect(String(input)).toContain("/api/health/live");
      return jsonResponse(200, { status: "ok" });
    });
    const client = new NexusClient({
      baseUrl: "http://nexus.test",
      apiKey: "test-key",
      orgId: "default",
      fetch: fetchMock as unknown as typeof fetch,
    });
    await expect(client.live()).resolves.toEqual({ status: "ok" });
  });

  it("prefers bearer tokens over API keys", async () => {
    const fetchMock = vi.fn(async (_input: RequestInfo | URL, init?: RequestInit) => {
      const headers = new Headers(init?.headers);
      expect(headers.get("Authorization")).toBe("Bearer tok");
      expect(headers.get("X-API-Key")).toBeNull();
      return jsonResponse(200, { user_id: "u1" });
    });
    const client = new NexusClient({
      baseUrl: "http://nexus.test",
      apiKey: "test-key",
      accessToken: "tok",
      fetch: fetchMock as unknown as typeof fetch,
    });
    await expect(client.me()).resolves.toMatchObject({ user_id: "u1" });
  });

  it("searches a project with filters", async () => {
    const client = clientWith(async (input, init) => {
      expect(String(input)).toContain("/api/projects/handbook/search");
      const body = JSON.parse(String(init?.body));
      expect(body.query).toBe("retention");
      expect(body.filter_source).toBe("policy.pdf");
      return jsonResponse(200, {
        query: "retention",
        status: "ok",
        total_found: 1,
        results: [{ document: "Keep 7 years", source: "policy.pdf", doc_type: "pdf", page: 1 }],
      });
    });
    const result = await client.search("handbook", "retention", { filter_source: "policy.pdf" });
    expect(result.results[0]?.source).toBe("policy.pdf");
  });

  it("maps ask citations from results", async () => {
    const client = clientWith(async () =>
      jsonResponse(200, {
        question: "q",
        answer: "Seven years.",
        sources: ["policy.pdf"],
        results: [
          {
            document: "Keep 7 years",
            source: "policy.pdf",
            doc_type: "PDF",
            page: 2,
            rerank_score: 0.8,
            chunk_id: "chunk_1",
          },
        ],
        status: "ok",
      }),
    );
    const answer = await client.ask("handbook", "q");
    expect(answer.citations[0]?.chunk_id).toBe("chunk_1");
  });

  it("maps HTTP errors", async () => {
    const missing = clientWith(async () => jsonResponse(404, { detail: "Project not found." }));
    await expect(missing.getProject("nope")).rejects.toBeInstanceOf(NexusNotFoundError);

    const unauth = new NexusClient({
      baseUrl: "http://nexus.test",
      maxRetries: 0,
      fetch: (async () => jsonResponse(401, { detail: "Invalid or expired token." })) as typeof fetch,
    });
    await expect(unauth.health()).rejects.toBeInstanceOf(NexusAuthError);

    const limited = new NexusClient({
      baseUrl: "http://nexus.test",
      maxRetries: 0,
      fetch: (async () =>
        jsonResponse(429, { detail: { code: "RATE_LIMIT_EXCEEDED", detail: "Rate limit exceeded." } })) as typeof fetch,
    });
    await expect(limited.live()).rejects.toBeInstanceOf(NexusRateLimitError);
  });
});
