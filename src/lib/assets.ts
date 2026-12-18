/**
 * Converts a local filesystem path (as stored in `media.poster_path`,
 * `media_artwork.path`, `gallery_images.path`, `collections.cover_path`,
 * etc.) into a URL the webview can actually load as an <img src>.
 *
 * Tauri's webview can't load raw filesystem paths directly, they have
 * to go through the asset protocol, which `convertFileSrc()` builds the
 * URL for. This only resolves for paths inside the scope configured in
 * tauri.conf.json's `app.security.assetProtocol.scope` (each library's
 * own `assets/` and `cache/` folders).
 *
 * In a plain browser tab (`npm run dev` served by server.ts) the asset
 * protocol does not exist, so fall back to the dev server's /api/asset
 * endpoint there.
 */

import { convertFileSrc } from "@tauri-apps/api/core";

function isTauriRuntime(): boolean {
  return typeof window !== "undefined" && "__TAURI_INTERNALS__" in window;
}

export function localImageSrc(path: string | null | undefined): string | undefined {
  if (!path) return undefined;
  if (
    path.startsWith("http://") ||
    path.startsWith("https://") ||
    path.startsWith("data:") ||
    path.startsWith("blob:") ||
    path.startsWith("/api/")
  ) {
    return path;
  }
  if (isTauriRuntime()) {
    return convertFileSrc(path);
  }
  return `/api/asset?path=${encodeURIComponent(path)}`;
}
