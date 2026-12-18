import { History as HistoryIcon } from "lucide-react";
import { useCallback, useEffect, useState } from "react";
import { EmptyState } from "@/components/EmptyState";
import { useI18n } from "@/i18n";
import { formatDateTime } from "@/lib/format";
import { listRecentHistory } from "@/lib/tauri";
import type { HistoryEntry } from "@/types/media";

interface HistoryViewProps {
  onSelectMedia: (mediaId: number) => void;
}

const ACTION_LABELS: Record<string, string> = {
  added: "Added",
  watched: "Watched",
  completed: "Completed",
  rated: "Rated",
  commented: "Left a note on",
  bookmarked: "Bookmarked",
  pinned: "Pinned",
  unpinned: "Unpinned",
  favorited: "Favorited",
  unfavorited: "Unfavorited",
  updated_metadata: "Updated metadata for",
  changed_collection: "Changed collections for",
  opened_in_default_app: "Opened in default app",
};

/**
 * A read-only, append-only feed of everything that has happened across
 * the library. Nothing on this page can delete an entry: the log is
 * deliberately permanent.
 */
export function HistoryView({ onSelectMedia }: HistoryViewProps) {
  const { t } = useI18n();
  const [entries, setEntries] = useState<HistoryEntry[] | null>(null);

  const load = useCallback(async () => {
    const result = await listRecentHistory();
    setEntries(result ?? []);
  }, []);

  useEffect(() => {
    load();
  }, [load]);

  return (
    <div>
      <div className="view-header">
        <div>
          <h1 className="view-heading">{t("History")}</h1>
          <p className="view-subheading">{t("Everything Dorwy has recorded, newest first.")}</p>
        </div>
      </div>

      {entries !== null && entries.length === 0 && (
        <EmptyState
          icon={HistoryIcon}
          title={t("Nothing recorded yet")}
          description={t(
            "Every favorite, rating, note, and import gets logged here automatically. Nothing to set up.",
          )}
        />
      )}

      {entries !== null && entries.length > 0 && (
        <ul className="rating-history">
          {entries.map((entry) => (
            <li key={entry.id} className="card">
              <button
                className="rating-history-row"
                onClick={() => entry.media_id && onSelectMedia(entry.media_id)}
                disabled={!entry.media_id}
              >
                <span className="chip">
                  {t(ACTION_LABELS[entry.action] ?? entry.action)}
                </span>
                {entry.title && <span style={{ fontWeight: "var(--weight-medium)" }}>{entry.title}</span>}
                <span className="note-item-meta">{formatDateTime(entry.created_at)}</span>
              </button>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}
