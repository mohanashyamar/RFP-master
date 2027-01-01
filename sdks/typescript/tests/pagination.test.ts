import { describe, expect, it } from "vitest";
import { collectItems, pageByLimit } from "../src/pagination.js";

describe("pagination", () => {
  it("collects list fields", () => {
    expect(collectItems({ files: [{ name: "a.md" }] }, "files")).toEqual([{ name: "a.md" }]);
  });

  it("grows a limit-only window until a short page", async () => {
    const calls: number[] = [];
    const items = await pageByLimit(async (limit) => {
      calls.push(limit);
      return Array.from({ length: Math.min(limit, 150) }, (_, index) => index);
    }, 100);
    expect(items).toHaveLength(150);
    expect(calls).toEqual([100, 200]);
  });
});
