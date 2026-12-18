import { DatabaseBackup, Lock, RotateCcw, ShieldCheck } from "lucide-react";
import { useCallback, useEffect, useState, type FormEvent } from "react";
import {
  createBackup,
  exportEncryptedSnapshot,
  listBackups,
  listEncryptedSnapshots,
  restoreBackup,
  restoreEncryptedSnapshot,
  validateBackup,
} from "@/lib/tauri";
import { tr, useI18n } from "@/i18n";
import type { BackupEntry, BackupValidationResult } from "@/types/media";

function formatBytes(bytes: number): string {
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
}

function formatRelativeTime(iso: string): string {
  const then = new Date(iso);
  if (Number.isNaN(then.getTime())) return iso;
  const diffMs = Date.now() - then.getTime();
  const minutes = Math.floor(diffMs / 60_000);
  if (minutes < 1) return tr("just now");
  if (minutes < 60) return tr("{minutes} min ago", { minutes });
  const hours = Math.floor(minutes / 60);
  if (hours < 24) return tr("{hours}h ago", { hours });
  const days = Math.floor(hours / 24);
  return tr("{days}d ago", { days });
}

/**
 * Backup & restore (Part 13), surfaced directly in Settings, including both
 * regular SQLite snapshots and passphrase-encrypted `DORWY_ENC_V1` archives.
 */
export function BackupsPanel() {
  const { t } = useI18n();
  const [backups, setBackups] = useState<BackupEntry[] | null>(null);
  const [encryptedSnapshots, setEncryptedSnapshots] = useState<BackupEntry[] | null>(null);
  const [busy, setBusy] = useState<string | null>(null);
  const [confirmingRestore, setConfirmingRestore] = useState<string | null>(null);
  const [validationResults, setValidationResults] = useState<Record<string, BackupValidationResult>>({});
  const [restoredAt, setRestoredAt] = useState<string | null>(null);
  const [message, setMessage] = useState<string | null>(null);

  const [exportPassphrase, setExportPassphrase] = useState("");
  const [restoreTargetPath, setRestoreTargetPath] = useState<string | null>(null);
  const [restorePassphrase, setRestorePassphrase] = useState("");
  const [encMessage, setEncMessage] = useState<string | null>(null);
  const [encError, setEncError] = useState<string | null>(null);

  const load = useCallback(() => {
    listBackups().then((result) => setBackups(result ?? []));
    listEncryptedSnapshots().then((result) => setEncryptedSnapshots(result ?? []));
  }, []);

  useEffect(() => {
    load();
  }, [load]);

  async function withBusy(key: string, action: () => Promise<void>) {
    setBusy(key);
    try {
      await action();
    } finally {
      setBusy(null);
    }
  }

  async function handleExportEncrypted(event: FormEvent) {
    event.preventDefault();
    const pass = exportPassphrase.trim();
    if (pass.length < 4) {
      setEncError(t("Passphrase must be at least 4 characters."));
      return;
    }
    setEncError(null);
    setEncMessage(null);
    await withBusy("enc-export", async () => {
      const res = await exportEncryptedSnapshot(pass);
      if (res) {
        setExportPassphrase("");
        setEncMessage(
          t("Encrypted snapshot saved ({size})", { size: formatBytes(res.encrypted_size_bytes) }),
        );
        load();
      } else {
        setEncError(t("Could not create encrypted snapshot."));
      }
    });
  }

  async function handleRestoreEncrypted(event: FormEvent, path: string, name: string) {
    event.preventDefault();
    if (!restorePassphrase) {
      setEncError(t("Enter the snapshot passphrase to decrypt and restore."));
      return;
    }
    setEncError(null);
    setEncMessage(null);
    await withBusy("enc-restore", async () => {
      const res = await restoreEncryptedSnapshot(path, restorePassphrase);
      if (!res) {
        setEncError(t("Decryption failed. Check your passphrase and try again."));
        return;
      }
      setRestoreTargetPath(null);
      setRestorePassphrase("");
      setRestoredAt(name);
      window.setTimeout(() => window.location.reload(), 1500);
    });
  }

  return (
    <>
      <div className="settings-section">
        <div className="settings-section-header">
          <div>
            <h2 className="view-subheading">
              <DatabaseBackup size={15} style={{ verticalAlign: "-2px", marginInlineEnd: 6 }} />
              {t("Backups")}
            </h2>
            <p className="muted">
              {t("Full copies of your library database. Restoring replaces everything with the backup's contents.")}
            </p>
          </div>
          <button
            className="btn btn-primary"
            disabled={busy === "backup"}
            onClick={() =>
              withBusy("backup", async () => {
                const result = await createBackup();
                setMessage(
                  result
                    ? t("Backup created ({size})", { size: formatBytes(result.size_bytes) })
                    : t("Backup failed"),
                );
                load();
              })
            }
          >
            {busy === "backup" ? t("Backing up…") : t("Back up now")}
          </button>
        </div>

        {message && <p className="settings-flash">{message}</p>}

        {restoredAt && (
          <p className="settings-flash settings-flash-warning">
            {t("Restored from {name}. Reloading the app so everything reflects the restored data…", {
              name: restoredAt,
            })}
          </p>
        )}

        {backups === null ? (
          <p className="muted">{t("Loading…")}</p>
        ) : backups.length === 0 ? (
          <p className="muted">{t("No backups yet, make your first one now.")}</p>
        ) : (
          <ul className="backup-list">
            {backups.map((backup) => {
              const validation = validationResults[backup.path];
              return (
                <li key={backup.path} className="backup-row">
                  <div className="backup-row-info">
                    <span className="backup-row-name">{backup.name}</span>
                    <span className="muted">
                      {formatBytes(backup.size_bytes)} · {formatRelativeTime(backup.created_at)}
                    </span>
                  </div>
                  <div className="backup-row-actions">
                    {validation && (
                      <span className={`chip ${validation.ok ? "" : "chip-danger"}`}>
                        {validation.ok
                          ? validation.media_count != null
                            ? t("Valid · {count} items", { count: validation.media_count })
                            : t("Valid")
                          : t("Issues found")}
                      </span>
                    )}
                    <button
                      className="btn btn-secondary"
                      disabled={busy === `validate-${backup.path}`}
                      onClick={() =>
                        withBusy(`validate-${backup.path}`, async () => {
                          const result = await validateBackup(backup.path);
                          if (result) setValidationResults((current) => ({ ...current, [backup.path]: result }));
                        })
                      }
                      title={t("Open the backup file and check that it is intact")}
                    >
                      <ShieldCheck size={13} /> {t("Validate")}
                    </button>
                    {confirmingRestore === backup.path ? (
                      <>
                        <button
                          className="btn btn-danger"
                          onClick={() =>
                            withBusy("restore", async () => {
                              await restoreBackup(backup.path);
                              setConfirmingRestore(null);
                              setRestoredAt(backup.name);
                              window.setTimeout(() => window.location.reload(), 1500);
                            })
                          }
                        >
                          {t("Confirm restore")}
                        </button>
                        <button className="btn btn-secondary" onClick={() => setConfirmingRestore(null)}>
                          {t("Cancel")}
                        </button>
                      </>
                    ) : (
                      <button className="btn btn-secondary" onClick={() => setConfirmingRestore(backup.path)}>
                        <RotateCcw size={13} /> {t("Restore")}
                      </button>
                    )}
                  </div>
                </li>
              );
            })}
          </ul>
        )}
      </div>

      <div className="settings-section">
        <div className="settings-section-header">
          <div>
            <h2 className="view-subheading">
              <Lock size={15} style={{ verticalAlign: "-2px", marginInlineEnd: 6 }} />
              {t("Encrypted snapshots")}
            </h2>
            <p className="muted">
              {t("Authenticated passphrase-encrypted archives for portable cold storage (DORWY_ENC_V1).")}
            </p>
          </div>
          <form className="encrypted-snapshot-form" onSubmit={handleExportEncrypted}>
            <input
              type="password"
              className="input"
              placeholder={t("Passphrase (min 4 chars)…")}
              value={exportPassphrase}
              onChange={(e) => setExportPassphrase(e.target.value)}
            />
            <button type="submit" className="btn btn-primary" disabled={busy === "enc-export" || !exportPassphrase.trim()}>
              {busy === "enc-export" ? t("Encrypting…") : t("Export encrypted snapshot")}
            </button>
          </form>
        </div>

        {encMessage && <p className="settings-flash">{encMessage}</p>}
        {encError && <p className="settings-flash settings-flash-warning">{encError}</p>}

        {encryptedSnapshots === null ? (
          <p className="muted">{t("Loading…")}</p>
        ) : encryptedSnapshots.length === 0 ? (
          <p className="muted">{t("No encrypted snapshots yet.")}</p>
        ) : (
          <ul className="backup-list">
            {encryptedSnapshots.map((snap) => (
              <li key={snap.path} className="backup-row">
                <div className="backup-row-info">
                  <span className="backup-row-name">{snap.name}</span>
                  <span className="muted">
                    {formatBytes(snap.size_bytes)} · {formatRelativeTime(snap.created_at)}
                  </span>
                </div>
                <div className="backup-row-actions">
                  {restoreTargetPath === snap.path ? (
                    <form
                      className="encrypted-snapshot-form"
                      onSubmit={(e) => handleRestoreEncrypted(e, snap.path, snap.name)}
                    >
                      <input
                        type="password"
                        className="input"
                        placeholder={t("Enter passphrase…")}
                        value={restorePassphrase}
                        onChange={(e) => setRestorePassphrase(e.target.value)}
                        autoFocus
                      />
                      <button type="submit" className="btn btn-danger" disabled={busy === "enc-restore"}>
                        {busy === "enc-restore" ? t("Decrypting…") : t("Decrypt & restore")}
                      </button>
                      <button
                        type="button"
                        className="btn btn-secondary"
                        onClick={() => {
                          setRestoreTargetPath(null);
                          setRestorePassphrase("");
                        }}
                      >
                        {t("Cancel")}
                      </button>
                    </form>
                  ) : (
                    <button
                      type="button"
                      className="btn btn-secondary"
                      onClick={() => {
                        setRestoreTargetPath(snap.path);
                        setRestorePassphrase("");
                        setEncError(null);
                      }}
                    >
                      <RotateCcw size={13} /> {t("Restore encrypted")}
                    </button>
                  )}
                </div>
              </li>
            ))}
          </ul>
        )}
      </div>
    </>
  );
}

