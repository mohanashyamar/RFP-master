import { NexusStreamError } from "./errors.js";
import type { StreamEvent } from "./types.js";

export async function* iterateSse(stream: ReadableStream<Uint8Array> | null): AsyncGenerator<StreamEvent> {
  if (!stream) throw new NexusStreamError("Generate stream returned an empty body");
  const reader = stream.getReader();
  const decoder = new TextDecoder();
  let buffer = "";
  let dataLines: string[] = [];
  try {
    while (true) {
      const { done, value } = await reader.read();
      buffer += decoder.decode(value ?? new Uint8Array(), { stream: !done });
      const parts = buffer.split(/\r?\n/);
      buffer = parts.pop() ?? "";
      for (const line of parts) {
        const event = consumeLine(line, dataLines);
        if (event === "flush") {
          const parsed = eventFromData(dataLines);
          dataLines = [];
          if (parsed) yield parsed;
        }
      }
      if (done) break;
    }
    if (buffer) consumeLine(buffer, dataLines);
    const parsed = eventFromData(dataLines);
    if (parsed) yield parsed;
  } finally {
    reader.releaseLock();
  }
}

function consumeLine(line: string, dataLines: string[]): "flush" | "continue" {
  if (line.startsWith(":")) return "continue";
  if (line === "") return "flush";
  if (line.startsWith("data:")) dataLines.push(line.slice(5).trimStart());
  return "continue";
}

function eventFromData(dataLines: string[]): StreamEvent | undefined {
  if (!dataLines.length) return undefined;
  const text = dataLines.join("\n");
  let payload: unknown;
  try {
    payload = JSON.parse(text);
  } catch {
    throw new NexusStreamError(`Invalid SSE JSON payload: ${text.slice(0, 200)}`);
  }
  if (!payload || typeof payload !== "object") {
    throw new NexusStreamError("SSE payload must be a JSON object");
  }
  const event = payload as StreamEvent;
  if (event.type === "error") {
    throw new NexusStreamError(streamErrorMessage(event.error, event.detail));
  }
  return event;
}

function streamErrorMessage(error: unknown, detail: unknown): string {
  if (typeof error === "string" && error.trim()) return error;
  if (typeof detail === "string" && detail.trim()) return detail;
  return "Generation stream failed";
}
