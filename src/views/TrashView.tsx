import { FolderOpen, HardDrive, RotateCcw, Trash2 } from "lucide-react";
import { useCallback, useEffect, useState } from "react";
import { EmptyState } from "@/components/EmptyState";
import { mediaTypeLabel } from "@/lib/format";
import { listTrash, purgeAllTrashedMedia, purgeTrashedMedia, restoreMedia } from "@/lib/tauri";
import type { MediaItem } from "@/types/media";
import { useI18n } from "@/i18n";

/**
 * Soft delete: trashed items sit here until you restore them or delete
 * them permanently. Nothing is automatic. Every purge is an explicit
 * button with a confirmation, and nothing ever purges on its own.
 *
 * Permanent deletion comes in two scopes, spelled out on the buttons:
 *
 * - Dorwy only: rows and Dorwy-owned artwork go away, while the media
 *   files stay on disk and can be imported again later.
 * - Files too: also sends every tracked file to the OS Recycle Bin,
 *   where you can still recover it, one last safety net.
 */
export function TrashView() {
  const { t } = useI18n();
  const [items, setItems] = useState<MediaItem[] | null>(null);
  const [confirmingId, setConfirmingId] = useState<number | null>(null);
  const [confirmingAll, setConfirmingAll] = useState(false);
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState<string | null>(null);

  const load = useCallback(async () => {
    const result = await listTrash();
    setItems(result ?? []);
  }, []);

  useEffect(() => {
    load();
  }, [load]);

  async function handleRestore(mediaId: number) {
    await restoreMedia(mediaId);
    load();
  }

  async function handlePurgeAll(deleteFiles: boolean) {
    setBusy(true);
    try {
      const result = await purgeAllTrashedMedia(deleteFiles);
      if (result) {
        const failed =
          result.file_errors.length > 0
            ? " " + t("{count} files couldn't be deleted.", { count: result.file_errors.length })
            : "";
        setMessage(
          deleteFiles
            ? t("Emptied the trash. {removed} items removed and {files} files sent to the Recycle Bin.", {
                removed: result.purged_count,
                files: result.files_deleted,
              }) + failed
            : t(
                "Emptied the trash. {count} items removed from Dorwy. Files on disk were not touched and can be imported again anytime.",
                { count: result.purged_count },
              ),
        );
        window.setTimeout(() => setMessage(null), 6000);
      }
    } finally {
      setBusy(false);
      setConfirmingAll(false);
      load();
    }
  }

  async function handlePurge(mediaId: number, deleteFiles: boolean) {
    setBusy(true);
    try {
      const result = await purgeTrashedMedia(mediaId, deleteFiles);
      if (result) {
        const failed =
          result.file_errors.length > 0
            ? " " + t("{count} files couldn't be deleted.", { count: result.file_errors.length })
            : "";
        setMessage(
          deleteFiles
            ? t("Deleted from Dorwy and sent {count} files to the Recycle Bin.", {
                count: result.files_deleted,
              }) + failed
            : t(
                "Removed from Dorwy. The files on disk were not touched and can be imported again anytime.",
              ),
        );
        window.setTimeout(() => setMessage(null), 5000);
      }
    } finally {
      setBusy(false);
      setConfirmingId(null);
      load();
    }
  }

  return (
    <div>
      <div className="view-header">
        <div>
          <h1 className="view-heading">{t("Trash")}</h1>
          <p className="view-subheading">
            {items === null
              ? t("Loading...")
              : items.length === 1
                ? t("1 item")
                : t("{count} items", { count: items.length })}
          </p>
        </div>
        {items !== null && items.length > 0 && (
          <div>
            {confirmingAll ? (
              <div style={{ display: "flex", gap: 8, alignItems: "center" }}>
                <span className="view-subheading">{t("Empty the trash, how much?")}</span>
                <button
                  className="btn btn-secondary"
                  disabled={busy}
                  onClick={() => handlePurgeAll(false)}
                  title={t("Removes every trashed item from Dorwy. Files on disk stay where they are.")}
                >
                  <FolderOpen size={13} /> {t("Dorwy only")}
                </button>
                <button
                  className="btn btn-danger"
                  disabled={busy}
                  onClick={() => handlePurgeAll(true)}
                  title={t("Also sends every tracked file to the Recycle Bin.")}
                >
                  <HardDrive size={13} /> {t("Files too")}
                </button>
                <button className="btn btn-secondary" onClick={() => setConfirmingAll(false)}>
                  {t("Cancel")}
                </button>
              </div>
            ) : (
              <button className="btn btn-danger" onClick={() => setConfirmingAll(true)}>
                <Trash2 size={13} /> {t("Empty trash")}
              </button>
            )}
          </div>
        )}
      </div>

      {confirmingAll && (
        <p className="muted" style={{ fontSize: "var(--text-xs)", marginBottom: "var(--space-3)" }}>
          <b>{t("Dorwy only")}</b>{" "}
          {t(
            "erases all {count} trashed items from Dorwy but keeps every media file on disk. Import their folders again later if you change your mind.",
            { count: items?.length ?? 0 },
          )}{" "}
          <b>{t("Files too")}</b>{" "}
          {t("also moves their files to the Windows Recycle Bin, where you can still recover them.")}
        </p>
      )}

      {message && <p className="settings-flash">{message}</p>}

      {items !== null && items.length === 0 && (
        <EmptyState
          icon={Trash2}
          title={t("Trash is empty")}
          description={t(
            "Media you trash from its detail page shows up here until you restore it or delete it for good.",
          )}
        />
      )}

      {items !== null && items.length > 0 && (
        <ul className="rating-history">
          {items.map((item) => (
            <li key={item.id} className="card">
              <div className="rating-history-row">
                <span className="chip">{mediaTypeLabel(item.media_type)}</span>
                <span style={{ fontWeight: "var(--weight-medium)", flex: 1 }}>{item.title}</span>

                {confirmingId === item.id ? (
                  <>
                    <span className="view-subheading">{t("Delete forever, how much?")}</span>
                    <button
                      className="btn btn-secondary"
                      disabled={busy}
                      onClick={() => handlePurge(item.id, false)}
                      title={t("Removes the item from Dorwy. Files on disk stay where they are.")}
                    >
                      <FolderOpen size={13} /> {t("Dorwy only")}
                    </button>
                    <button
                      className="btn btn-danger"
                      disabled={busy}
                      onClick={() => handlePurge(item.id, true)}
                      title={t("Also sends the tracked media files to the Recycle Bin.")}
                    >
                      <HardDrive size={13} /> {t("Files too")}
                    </button>
                    <button className="btn btn-secondary" onClick={() => setConfirmingId(null)}>
                      {t("Cancel")}
                    </button>
                  </>
                ) : (
                  <>
                    <button className="btn btn-secondary" onClick={() => handleRestore(item.id)}>
                      <RotateCcw size={13} /> {t("Restore")}
                    </button>
                    <button className="btn btn-danger" onClick={() => setConfirmingId(item.id)}>
                      <Trash2 size={13} /> {t("Delete forever")}
                    </button>
                  </>
                )}
              </div>
              {confirmingId === item.id && (
                <p className="muted" style={{ fontSize: "var(--text-xs)", marginTop: "var(--space-2)" }}>
                  <b>{t("Dorwy only")}</b>{" "}
                  {t(
                    "erases the item from Dorwy but the media file stays on disk. Import it again later if you change your mind.",
                  )}{" "}
                  <b>{t("Files too")}</b>{" "}
                  {t("also moves the files to the Windows Recycle Bin, where you can still recover them.")}
                </p>
              )}
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}
