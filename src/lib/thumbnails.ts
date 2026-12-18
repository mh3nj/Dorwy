import { useEffect, useState } from "react";
import { generateThumbnailsBatch } from "@/lib/tauri";

/**
 * Batched thumbnail resolution (Part 6: THUMBNAIL ENGINE).
 *
 * A library grid or a Home shelf can easily render a hundred posters
 * at once. Resolving each one with its own `invoke()` call would mean
 * a hundred `python3 -m dorwy.cli` subprocess spawns just to paint one
 * screen (see `python_bridge.rs`, every command is a fresh process).
 * Instead, a view calls `useWarmThumbnailCache` once with every poster
 * path it's about to render; each card then reads the result back with
 * `useThumbnailSrc`, which only subscribes to the shared cache and
 * triggers no requests of its own.
 *
 * Falling back to the full-size image until a thumbnail resolves (or
 * forever, if generation fails) is the caller's job, this module
 * never throws and never blocks rendering, per Part 2: "Failures
 * should never crash the application."
 */

const THUMBNAIL_MAX_SIZE = 240;

// Module-level (not React state) on purpose: the cache should survive
// navigating between views, not refetch every time a grid remounts.
const cache = new Map<string, string>();
const inFlight = new Set<string>();
const listenersByPath = new Map<string, Set<() => void>>();

function notifyPaths(paths: string[]): void {
  for (const path of paths) {
    const subs = listenersByPath.get(path);
    if (!subs) continue;
    subs.forEach((listener) => listener());
  }
}

/** Kicks off thumbnail generation for a whole batch of poster paths. Call this once per grid/shelf, not once per card. */
export function useWarmThumbnailCache(sourcePaths: (string | null | undefined)[]): void {
  const valid = sourcePaths.filter((path): path is string => Boolean(path));
  const depKey = valid.join("\u0000");

  useEffect(() => {
    const missing = valid.filter((path) => !cache.has(path) && !inFlight.has(path));
    if (missing.length === 0) return;

    missing.forEach((path) => inFlight.add(path));
    generateThumbnailsBatch(missing, THUMBNAIL_MAX_SIZE)
      .then((result) => {
        if (!result) return;
        const resolved: string[] = [];
        for (const [source, thumb] of Object.entries(result)) {
          cache.set(source, thumb);
          resolved.push(source);
        }
        if (resolved.length > 0) notifyPaths(resolved);
      })
      .finally(() => {
        missing.forEach((path) => inFlight.delete(path));
      });
  }, [depKey]);
}

/** Reads one item's cached thumbnail, re-rendering only when this specific path resolves. */
export function useThumbnailSrc(sourcePath: string | null | undefined): string | undefined {
  const [, setTick] = useState(0);

  useEffect(() => {
    if (!sourcePath || cache.has(sourcePath)) return;
    const listener = () => setTick((tick) => tick + 1);
    let subs = listenersByPath.get(sourcePath);
    if (!subs) {
      subs = new Set();
      listenersByPath.set(sourcePath, subs);
    }
    subs.add(listener);
    return () => {
      subs?.delete(listener);
      if (subs && subs.size === 0) {
        listenersByPath.delete(sourcePath);
      }
    };
  }, [sourcePath]);

  return sourcePath ? cache.get(sourcePath) : undefined;
}
