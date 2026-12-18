import { Bell, Check } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import {
  countUnreadNotifications,
  listNotifications,
  markAllNotificationsRead,
  markNotificationRead,
} from "@/lib/tauri";
import { formatRelativeTime } from "@/lib/format";
import { useI18n } from "@/i18n";
import type { NotificationItem } from "@/types/media";

const CATEGORY_LABELS: Record<string, string> = {
  bookmarks: "Bookmark",
  pinned_notes: "Pinned note",
  comments: "Note",
  replies: "Reply",
  journal_entries: "Journal",
  favorite_scenes: "Favorite scene",
  favorite_quotes: "Favorite quote",
  history_events: "History",
  import_finished: "Import",
  metadata_review: "Metadata",
  artwork_missing: "Artwork",
  snapshot_created: "Snapshot",
};

interface NotificationCenterProps {
  onSelectMedia: (mediaId: number) => void;
}

/** The ambient notification bell (Part 8: NOTIFICATION SYSTEM).
 *
 * "Notifications should never interrupt the user... quietly appear and
 * disappear." This is deliberately a pull model, not a push one: no
 * toast pops up on its own here, the badge count updates on a slow
 * poll, and the feed only opens when the person clicks the bell. */
export function NotificationCenter({ onSelectMedia }: NotificationCenterProps) {
  const { t } = useI18n();
  const [open, setOpen] = useState(false);
  const [items, setItems] = useState<NotificationItem[]>([]);
  const [unreadCount, setUnreadCount] = useState(0);
  const containerRef = useRef<HTMLDivElement>(null);

  async function refreshCount() {
    const count = await countUnreadNotifications();
    setUnreadCount(count ?? 0);
  }

  async function refreshFeed() {
    const feed = await listNotifications({ limit: 30 });
    setItems(feed ?? []);
  }

  useEffect(() => {
    refreshCount();
    const interval = setInterval(refreshCount, 30_000);
    return () => clearInterval(interval);
  }, []);

  useEffect(() => {
    if (open) refreshFeed();
  }, [open]);

  useEffect(() => {
    function handleClickOutside(event: MouseEvent) {
      if (containerRef.current && !containerRef.current.contains(event.target as Node)) {
        setOpen(false);
      }
    }
    document.addEventListener("mousedown", handleClickOutside);
    return () => document.removeEventListener("mousedown", handleClickOutside);
  }, []);

  async function handleItemClick(item: NotificationItem) {
    if (!item.read_at) {
      await markNotificationRead(item.id);
      setItems((current) =>
        current.map((n) => (n.id === item.id ? { ...n, read_at: new Date().toISOString() } : n)),
      );
      setUnreadCount((count) => Math.max(0, count - 1));
    }
    if (item.media_id != null) {
      onSelectMedia(item.media_id);
      setOpen(false);
    }
  }

  async function handleMarkAllRead() {
    await markAllNotificationsRead();
    setItems((current) => current.map((n) => ({ ...n, read_at: n.read_at ?? new Date().toISOString() })));
    setUnreadCount(0);
  }

  return (
    <div className="notification-center" ref={containerRef}>
      <button
        className="icon-btn notification-bell"
        aria-label={
          unreadCount > 0
            ? t("{count} unread notifications", { count: unreadCount })
            : t("Notifications")
        }
        aria-pressed={open}
        onClick={() => setOpen((value) => !value)}
      >
        <Bell size={17} />
        {unreadCount > 0 && (
          <span className="notification-badge">{unreadCount > 9 ? "9+" : unreadCount}</span>
        )}
      </button>

      {open && (
        <div className="notification-panel">
          <div className="notification-panel-header">
            <span>{t("Notifications")}</span>
            <button className="btn-text" onClick={handleMarkAllRead}>
              <Check size={13} />
              {t("Mark all read")}
            </button>
          </div>

          {items.length === 0 ? (
            <p className="notification-empty muted">
              {t(
                "Nothing here yet. Bookmarks, notes, journal entries and imports will show up as they happen.",
              )}
            </p>
          ) : (
            <ul className="notification-list">
              {items.map((item) => (
                <li key={item.id}>
                  <button
                    className="notification-item"
                    data-unread={!item.read_at}
                    onClick={() => handleItemClick(item)}
                  >
                    <span className="notification-item-top">
                      <span className="chip">{t(CATEGORY_LABELS[item.category] ?? item.category)}</span>
                      <span className="muted notification-item-time">{formatRelativeTime(item.created_at)}</span>
                    </span>
                    <span className="notification-item-title">{item.title}</span>
                    {item.body && <span className="notification-item-body muted">{item.body}</span>}
                  </button>
                </li>
              ))}
            </ul>
          )}
        </div>
      )}
    </div>
  );
}
