import { useCallback, useState } from "react";
import { tr } from "@/i18n";
import { getMediaFiles, openFileInDefaultApp } from "@/lib/tauri";
import type { MediaFileInfo, OpenFileResult } from "@/types/media";

export type { MediaFileInfo, OpenFileResult };

export interface OpenResult {
  ok: boolean;
  message: string;
}

/**
 * Everything a card or a detail page needs to offer "play in your
 * default player": lazy file lookup, the open call itself, and a
 * human-readable result. Lives in one hook so MediaCard and
 * MediaDetailView can't drift apart.
 */
export function usePlayback() {
  const [files, setFiles] = useState<MediaFileInfo[] | null>(null);
  const [opening, setOpening] = useState(false);

  /** Forget the cached file list (call after a verification refresh etc.). */
  const clear = useCallback(() => {
    setFiles(null);
  }, []);

  /**
   * Fetches the item's files once and caches them. Returns true when
   * the item has at least one file registered, items without one
   * (file-less Letterboxd imports etc.) show no play button at all.
   */
  const ensureFiles = useCallback(
    async (mediaId: number): Promise<boolean> => {
      if (files) return files.length > 0;
      const result = await getMediaFiles(mediaId);
      setFiles(result ?? []);
      return (result?.length ?? 0) > 0;
    },
    [files],
  );

  /** Opens the given (or first) file; never throws, returns a message instead. */
  const openInDefaultApp = useCallback(
    async (mediaId: number, fileId?: number): Promise<OpenResult> => {
      setOpening(true);
      const result: OpenFileResult | null = await openFileInDefaultApp(mediaId, fileId);
      setOpening(false);
      if (!result) {
        return { ok: false, message: tr("Couldn't reach the Dorwy backend, playback was not started.") };
      }
      const name = result.opened_path.split(/[\\/]/).pop() ?? result.opened_path;
      return { ok: true, message: tr("Opening {name} in your default player…", { name }) };
    },
    [],
  );

  return { files, opening, ensureFiles, openInDefaultApp, clear };
}
