import { describe, expect, it, vi } from "vitest";
import { NexusClient } from "../src/client.js";
import { NexusRateLimitError } from "../src/errors.js";

function jsonResponse(status: number, body: unknown): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "Content-Type": "application/json" },
  });
}

describe("retries", () => {
  it("retries 429 then succeeds", async () => {
    let attempts = 0;
    const client = new NexusClient({
      baseUrl: "http://nexus.test",
      maxRetries: 3,
      fetch: (async () => {
        attempts += 1;
        if (attempts < 3) return jsonResponse(429, { detail: "Rate limit exceeded." });
        return jsonResponse(200, { status: "ok" });
      }) as typeof fetch,
    });
    await expect(client.live()).resolves.toEqual({ status: "ok" });
    expect(attempts).toBe(3);
  });

  it("does not retry HTTP 500 on POST", async () => {
    let attempts = 0;
    const client = new NexusClient({
      baseUrl: "http://nexus.test",
      orgId: "default",
      maxRetries: 3,
      fetch: (async () => {
        attempts += 1;
        return jsonResponse(500, { detail: "boom" });
      }) as typeof fetch,
    });
    await expect(client.search("handbook", "q")).rejects.toThrow();
    expect(attempts).toBe(1);
  });

  it("raises after the retry budget", async () => {
    const client = new NexusClient({
      baseUrl: "http://nexus.test",
      maxRetries: 1,
      fetch: (async () => jsonResponse(429, { detail: "Rate limit exceeded." })) as typeof fetch,
    });
    await expect(client.live()).rejects.toBeInstanceOf(NexusRateLimitError);
  });
});
