export function collectItems<T>(payload: Record<string, unknown>, key: string): T[] {
  const items = payload[key];
  if (!Array.isArray(items)) throw new TypeError(`Expected list at ${key}`);
  return items as T[];
}

export async function pageByLimit<T>(
  fetchPage: (limit: number) => Promise<T[]>,
  pageSize = 100,
  maxLimit = 1000,
): Promise<T[]> {
  if (pageSize < 1) throw new Error("pageSize must be >= 1");
  let limit = Math.min(pageSize, maxLimit);
  let last: T[] = [];
  while (true) {
    last = await fetchPage(limit);
    if (last.length < limit || limit >= maxLimit) return last;
    limit = Math.min(maxLimit, limit * 2);
  }
}
