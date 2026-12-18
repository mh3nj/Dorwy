/**
 * Lightweight client-side read cache, in-flight request deduplicator, and
 * write-invalidation engine for Dorwy's JSON-RPC boundary.
 *
 * Pure and DOM-free so UI navigation switches are sub-millisecond while
 * guaranteeing zero stale reads after any mutating command runs.
 */

const READ_ONLY_PREFIXES = ["list_", "get_", "count_", "all_", "find_", "validate_", "preview_"];
const CACHE_EXEMPT_READS = new Set(["list_jobs", "get_job", "list_logs", "list_job_logs"]);
const PASSIVE_COMMANDS = new Set(["open_file_in_default_app", "search", "semantic_search", "init_library"]);

const DEFAULT_TTL_MS = 12_000;

interface CacheEntry {
  value: unknown;
  expiresAt: number;
}

const snapshotCache = new Map<string, CacheEntry>();
const inFlightRequests = new Map<string, Promise<unknown>>();

export function makeCacheKey(command: string, args?: Record<string, unknown>): string {
  if (!args || Object.keys(args).length === 0) return command;
  const sortedKeys = Object.keys(args)
    .filter((key) => args[key] !== undefined)
    .sort();
  if (sortedKeys.length === 0) return command;
  const normalized: Record<string, unknown> = {};
  for (const key of sortedKeys) normalized[key] = args[key];
  return `${command}:${JSON.stringify(normalized)}`;
}

export function isCacheableReadCommand(command: string): boolean {
  if (CACHE_EXEMPT_READS.has(command)) return false;
  return READ_ONLY_PREFIXES.some((prefix) => command.startsWith(prefix));
}

export function isMutatingCommand(command: string): boolean {
  if (PASSIVE_COMMANDS.has(command)) return false;
  return !isCacheableReadCommand(command);
}

export function peekReadCache<T>(command: string, args?: Record<string, unknown>, now = Date.now()): T | undefined {
  if (!isCacheableReadCommand(command)) return undefined;
  const key = makeCacheKey(command, args);
  const hit = snapshotCache.get(key);
  if (!hit) return undefined;
  if (now > hit.expiresAt) {
    snapshotCache.delete(key);
    return undefined;
  }
  return hit.value as T;
}

export function writeReadCache(
  command: string,
  args: Record<string, unknown> | undefined,
  value: unknown,
  ttlMs = DEFAULT_TTL_MS,
  now = Date.now(),
): void {
  if (!isCacheableReadCommand(command)) return;
  const key = makeCacheKey(command, args);
  snapshotCache.set(key, { value, expiresAt: now + ttlMs });
}

export function invalidateReadCache(): void {
  snapshotCache.clear();
}

export function getInFlightRequest<T>(key: string): Promise<T> | undefined {
  return inFlightRequests.get(key) as Promise<T> | undefined;
}

export function setInFlightRequest<T>(key: string, promise: Promise<T>): void {
  inFlightRequests.set(key, promise);
}

export function clearInFlightRequest(key: string): void {
  inFlightRequests.delete(key);
}
