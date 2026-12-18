import { Bookmark as BookmarkIcon } from "lucide-react";
import { useCallback, useEffect, useState } from "react";
import { EmptyState } from "@/components/EmptyState";
import { useI18n } from "@/i18n";
import { formatRuntime } from "@/lib/format";
import { listAllBookmarks } from "@/lib/tauri";
import type { Bookmark } from "@/types/media";

interface BookmarksViewProps {
  onSelectMedia: (mediaId: number) => void;
}

/** Every bookmark across the library, newest first. */
export function BookmarksView({ onSelectMedia }: BookmarksViewProps) {
  const { t } = useI18n();
  const [bookmarks, setBookmarks] = useState<Bookmark[] | null>(null);

  const load = useCallback(async () => {
    const result = await listAllBookmarks();
    setBookmarks(result ?? []);
  }, []);

  useEffect(() => {
    load();
  }, [load]);

  return (
    <div>
      <div className="view-header">
        <div>
          <h1 className="view-heading">{t("Bookmarks")}</h1>
          <p className="view-subheading">
            {bookmarks === null ? t("Loading...") : t("{count} bookmarks", { count: bookmarks.length })}
          </p>
        </div>
      </div>

      {bookmarks !== null && bookmarks.length === 0 && (
        <EmptyState
          icon={BookmarkIcon}
          title={t("No bookmarks yet")}
          description={t(
            "Save a moment from the Bookmarks tab on any media page and it will show up here.",
          )}
        />
      )}

      {bookmarks !== null && bookmarks.length > 0 && (
        <ul className="rating-history">
          {bookmarks.map((bookmark) => (
            <li key={bookmark.id} className="card">
              <button className="rating-history-row" onClick={() => onSelectMedia(bookmark.media_id)}>
                <span className="chip">{formatRuntime(bookmark.timestamp_seconds) || "0m"}</span>
                <span style={{ fontWeight: "var(--weight-medium)" }}>{bookmark.title}</span>
                {bookmark.is_continue_marker === 1 && <span className="chip">{t("Continue point")}</span>}
              </button>
              {bookmark.note && <p>{bookmark.note}</p>}
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}
