import { describe, expect, it } from "vitest";
import { NexusClient } from "../src/client.js";

const baseUrl = (process.env.NEXUS_BASE_URL ?? "http://localhost:8000").replace(/\/$/, "");

async function serverUp(): Promise<boolean> {
  try {
    const response = await fetch(`${baseUrl}/api/health/live`, { signal: AbortSignal.timeout(1500) });
    return response.ok;
  } catch {
    return false;
  }
}

const live = await serverUp();

describe.skipIf(!live)("live contract", () => {
  it("probes health and OpenAPI", async () => {
    const client = new NexusClient({
      baseUrl,
      apiKey: process.env.NEXUS_API_KEY ?? process.env.SMARTD_API_KEY,
      accessToken: process.env.NEXUS_ACCESS_TOKEN,
      orgId: process.env.NEXUS_ORG_ID ?? "default",
      maxRetries: 1,
    });
    await expect(client.live()).resolves.toMatchObject({ status: "ok" });
    const specResponse = await fetch(`${baseUrl}/openapi.json`);
    if (specResponse.status === 404) return;
    const spec = (await specResponse.json()) as { paths?: Record<string, unknown> };
    expect(spec.paths?.["/api/projects/{project_id}/search"]).toBeTruthy();
    expect(spec.paths?.["/api/projects/{project_id}/generate"]).toBeTruthy();
  });
});
