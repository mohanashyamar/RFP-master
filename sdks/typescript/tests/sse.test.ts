import { describe, expect, it } from "vitest";
import { NexusClient } from "../src/client.js";
import { NexusStreamError } from "../src/errors.js";
import { iterateSse } from "../src/sse.js";

function streamFrom(text: string): ReadableStream<Uint8Array> {
  return new ReadableStream({
    start(controller) {
      controller.enqueue(new TextEncoder().encode(text));
      controller.close();
    },
  });
}

describe("SSE", () => {
  it("parses token and done events and skips keepalives", async () => {
    const events = [];
    for await (const event of iterateSse(
      streamFrom(': keepalive\n\ndata: {"type":"token","text":"Hello"}\n\ndata: {"type":"done","answer":"Hello"}\n\n'),
    )) {
      events.push(event);
    }
    expect(events.map((event) => event.type)).toEqual(["token", "done"]);
    expect(events[0]?.text).toBe("Hello");
  });

  it("throws on error events", async () => {
    const iterator = iterateSse(streamFrom('data: {"type":"error","error":"Generation failed."}\n\n'));
    await expect(iterator.next()).rejects.toBeInstanceOf(NexusStreamError);
  });

  it("does not stringify object error payloads", async () => {
    const iterator = iterateSse(streamFrom('data: {"type":"error","error":{"code":"x"}}\n\n'));
    await expect(iterator.next()).rejects.toThrow("Generation stream failed");
  });

  it("streams ask tokens from the client", async () => {
    const client = new NexusClient({
      baseUrl: "http://nexus.test",
      orgId: "default",
      fetch: (async () =>
        new Response('data: {"type":"token","text":"Hi"}\n\ndata: {"type":"done","answer":"Hi"}\n\n', {
          status: 200,
          headers: { "Content-Type": "text/event-stream" },
        })) as typeof fetch,
    });
    const types: string[] = [];
    for await (const event of client.askStream("handbook", "q")) types.push(event.type);
    expect(types).toEqual(["token", "done"]);
  });
});
