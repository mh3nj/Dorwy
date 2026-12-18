import { FolderOpen, RefreshCw, Settings as SettingsIcon, Trash2, X } from "lucide-react";
import { useCallback, useEffect, useState } from "react";
import { BackupsPanel } from "@/components/BackupsPanel";
import { LibraryHealthPanel } from "@/components/LibraryHealthPanel";
import { NotificationSettingsPanel } from "@/components/NotificationSettingsPanel";
import { RemindersPanel } from "@/components/RemindersPanel";
import { ShortcutsPanel } from "@/components/ShortcutsPanel";
import { WorkspacesPanel } from "@/components/WorkspacesPanel";
import {
  getWatchConfig,
  listImportedRoots,
  previewRemoveImportedRoot,
  removeImportedRoot,
  setWatchConfig,
  setWindowSetting,
  syncWatchedFolders,
  type ImportedRoot,
  type ImportedRootPreview,
  type WatchConfig,
  type WatchSyncReport,
} from "@/lib/tauri";
import { useTheme } from "@/state/ThemeContext";
import { useI18n, LANGUAGE_LABELS, type Language } from "@/i18n";
import { allSettings, setSetting } from "@/lib/tauri";

const THUMBNAIL_SIZES = ["small", "medium", "large"];
const THUMBNAIL_LABELS: Record<string, string> = {
  small: "Small",
  medium: "Medium",
  large: "Large",
};
const SORT_OPTIONS: [string, string][] = [
  ["sort_title", "Title"],
  ["release_date", "Release date"],
  ["current_rating", "Rating"],
  ["imported_at", "Date added"],
];

type SettingsTab = "general" | "library" | "backups" | "notifications";

const TABS: { key: SettingsTab; label: string }[] = [
  { key: "general", label: "General" },
  { key: "library", label: "Library & folders" },
  { key: "backups", label: "Backups" },
  { key: "notifications", label: "Notifications & reminders" },
];

function formatPath(root: string): string {
  // Long Windows paths blow out the row, show the last two segments
  // with the full path as tooltip text.
  const parts = root.split(/[\\/]/).filter(Boolean);
  return parts.slice(-2).join(" › ") || root;
}

function ImportedFoldersPanel() {
  const { t } = useI18n();
  const [roots, setRoots] = useState<ImportedRoot[] | null>(null);
  const [preview, setPreview] = useState<ImportedRootPreview | null>(null);
  const [confirmingRoot, setConfirmingRoot] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState<string | null>(null);
  const [watchConfig, setWatchConfigState] = useState<WatchConfig | null>(null);
  const [syncingFolders, setSyncingFolders] = useState(false);
  const [syncReport, setSyncReport] = useState<WatchSyncReport | null>(null);

  const load = useCallback(() => {
    listImportedRoots().then((result) => setRoots(result ?? []));
    getWatchConfig().then((cfg) => {
      if (cfg) setWatchConfigState(cfg);
    });
  }, []);

  useEffect(() => {
    load();
  }, [load]);

  async function toggleWatchEnabled(enabled: boolean) {
    const interval = watchConfig?.interval_minutes ?? 15;
    const updated = await setWatchConfig(enabled, interval);
    if (updated) setWatchConfigState(updated);
  }

  async function handleSyncFoldersNow() {
    setSyncingFolders(true);
    try {
      const report = await syncWatchedFolders();
      if (report) {
        setSyncReport(report);
        load();
      }
    } finally {
      setSyncingFolders(false);
    }
  }

  async function openPreview(root: string) {
    setBusy(true);
    const result = await previewRemoveImportedRoot(root);
    setBusy(false);
    setPreview(result);
  }

  async function confirmRemove(root: string) {
    setBusy(true);
    const result = await removeImportedRoot(root);
    setBusy(false);
    setConfirmingRoot(null);
    setPreview(null);
    const path = formatPath(root);
    if (!result) setMessage(t("Removal failed"));
    else if (result.skipped_shared_count > 0)
      setMessage(
        t(
          'Removed "{path}" and moved {count} items to Trash. {kept} were kept because they also live in another folder. Files on disk were not touched, and you can restore anything from the Trash view.',
          { path, count: result.trashed_count, kept: result.skipped_shared_count },
        ),
      );
    else
      setMessage(
        t(
          'Removed "{path}" and moved {count} items to Trash. Files on disk were not touched, and you can restore anything from the Trash view.',
          { path, count: result.trashed_count },
        ),
      );
    load();
  }

  return (
    <div className="settings-section">
      <div className="settings-section-header">
        <div>
          <h2 className="view-subheading">
            <FolderOpen size={15} style={{ verticalAlign: "-2px", marginRight: 6 }} />
            {t("Imported folders")}
          </h2>
          <p className="muted">
            {t(
              "Every folder Dorwy has imported. Remove a path that is wrong and its items go to Trash. The files on disk are never touched, and you can restore anything from the Trash view.",
            )}
          </p>
        </div>
      </div>

      {watchConfig && (
        <div className="watcher-sync-bar">
          <label className="watcher-sync-toggle">
            <input
              type="checkbox"
              checked={watchConfig.enabled}
              onChange={(e) => toggleWatchEnabled(e.target.checked)}
            />
            <span>{t("Watched folder auto-sync (every {minutes}m)", { minutes: watchConfig.interval_minutes })}</span>
          </label>
          <div className="watcher-sync-controls">
            {watchConfig.last_sync_at && (
              <span className="muted" style={{ fontSize: "var(--text-xs)" }}>
                {t("Last synced: {time}", { time: watchConfig.last_sync_at })}
              </span>
            )}
            <button
              type="button"
              className="btn btn-secondary"
              disabled={syncingFolders}
              onClick={handleSyncFoldersNow}
            >
              <RefreshCw size={13} />
              {syncingFolders ? t("Syncing…") : t("Sync folders now")}
            </button>
          </div>
        </div>
      )}

      {syncReport && (
        <p className="settings-flash">
          {t("Scanned {roots} folders: {added} added, {restored} restored, {missing} missing.", {
            roots: syncReport.synced_roots,
            added: syncReport.total_added,
            restored: syncReport.total_restored,
            missing: syncReport.missing_detected,
          })}
        </p>
      )}

      {message && <p className="settings-flash">{message}</p>}

      {roots === null ? (
        <p className="muted">{t("Loading…")}</p>
      ) : roots.length === 0 ? (
        <p className="muted">{t('Nothing imported yet. Use "Import more" on the Home page.')}</p>
      ) : (
        <ul className="imported-roots-list">
          {roots.map((root) => (
            <li key={root.root_path} className="imported-root-row">
              <div className="imported-root-info">
                <span className="imported-root-path" title={root.root_path}>
                  {formatPath(root.root_path)}
                </span>
                <span className="muted">
                  {root.media_count === 1 ? t("1 item") : t("{count} items", { count: root.media_count })}
                  {root.total_media_count > root.media_count && (
                    <span> ({t("{count} already in Trash", { count: root.total_media_count - root.media_count })})</span>
                  )}
                  {!root.exists_on_disk && <span> · {t("folder no longer on disk")}</span>}
                </span>
              </div>
              <div className="imported-root-actions">
                <button
                  className="btn btn-secondary"
                  disabled={busy}
                  onClick={() => openPreview(root.root_path)}
                  title={t("See exactly what a removal would move to Trash")}
                >
                  {t("Preview")}
                </button>
                {confirmingRoot === root.root_path ? (
                  <>
                    <button className="btn btn-danger" disabled={busy} onClick={() => confirmRemove(root.root_path)}>
                      <Trash2 size={13} /> {t("Confirm remove")}
                    </button>
                    <button className="btn btn-secondary" onClick={() => setConfirmingRoot(null)}>
                      <X size={13} /> {t("Cancel")}
                    </button>
                  </>
                ) : (
                  <button
                    className="btn btn-secondary"
                    disabled={busy}
                    onClick={() => {
                      setConfirmingRoot(root.root_path);
                      openPreview(root.root_path);
                    }}
                  >
                    <Trash2 size={13} /> {t("Remove")}
                  </button>
                )}
              </div>
            </li>
          ))}
        </ul>
      )}

      {preview && preview.items.length > 0 && (
        <div className="imported-root-preview">
          <p className="view-subheading" style={{ marginBottom: 8 }}>
            {t('"{path}": {count} items would move to Trash.', {
              path: formatPath(preview.root_path),
              count: preview.media_count,
            })}
            {preview.shared_count > 0 && (
              <span>
                {" "}
                {t("{count} items would be kept because they are registered in another folder.", {
                  count: preview.shared_count,
                })}
              </span>
            )}
          </p>
          <ul className="imported-root-preview-list">
            {preview.items.map((item) => (
              <li key={item.id} className={item.already_trashed ? "is-trashed" : undefined}>
                {item.title}
                {item.already_trashed && <span> {t("(already in Trash)")}</span>}
              </li>
            ))}
          </ul>
          <button className="btn btn-secondary" onClick={() => setPreview(null)}>
            {t("Close preview")}
          </button>
        </div>
      )}
    </div>
  );
}

/**
 * Settings → General: Startup & tray. The two autostart options are a
 * radio-style pair (only one active at a time, enabling one clears the
 * other), and close-to-tray is independent. Every change is applied
 * immediately: autostart writes the HKCU Run key (carrying a
 * --dorwy-tray argument for the tray variant), close-to-tray updates
 * the live state the window-close handler reads, no restart needed.
 */
function StartupTrayPanel() {
  const { t } = useI18n();
  const [runAtStart, setRunAtStart] = useState(false);
  const [runAtStartInTray, setRunAtStartInTray] = useState(false);
  const [closeToTray, setCloseToTray] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [loaded, setLoaded] = useState(false);

  useEffect(() => {
    allSettings().then((result) => {
      if (result) {
        setRunAtStart(result.run_at_start === "true");
        setRunAtStartInTray(result.run_at_start_in_tray === "true");
        setCloseToTray(result.close_to_tray === "true");
      }
      setLoaded(true);
    });
  }, []);

  async function apply(key: "run_at_start" | "run_at_start_in_tray" | "close_to_tray", value: boolean) {
    setError(null);
    try {
      await setWindowSetting(key, value);
    } catch (err) {
      setError(String(err));
    }
  }

  if (!loaded) return null;

  return (
    <div className="settings-section">
      <div className="settings-section-header">
        <div>
          <h2 className="view-subheading">{t("Startup & tray")}</h2>
          <p className="muted">
            {t(
              "Changes apply right away, no restart needed. Autostart is registered for the current Windows user, so no admin rights are required.",
            )}
          </p>
        </div>
      </div>

      {error && <p className="settings-flash">{error}</p>}

      <div className="settings-grid">
        <label className="settings-field" style={{ flexDirection: "row", alignItems: "center", gap: 10 }}>
          <input
            type="checkbox"
            checked={runAtStart}
            onChange={(event) => {
              const on = event.target.checked;
              setRunAtStart(on);
              // Mutually exclusive: only one of the two can be active.
              if (on && runAtStartInTray) {
                setRunAtStartInTray(false);
                void apply("run_at_start_in_tray", false);
              }
              void apply("run_at_start", on);
            }}
          />
          <span>
            {t("Run at startup")}
            <span className="muted" style={{ display: "block", fontSize: "var(--text-xs)" }}>
              {t("Start Dorwy when Windows starts")}
            </span>
          </span>
        </label>

        <label className="settings-field" style={{ flexDirection: "row", alignItems: "center", gap: 10 }}>
          <input
            type="checkbox"
            checked={runAtStartInTray}
            onChange={(event) => {
              const on = event.target.checked;
              setRunAtStartInTray(on);
              if (on && runAtStart) {
                setRunAtStart(false);
                void apply("run_at_start", false);
              }
              void apply("run_at_start_in_tray", on);
            }}
          />
          <span>
            {t("Run at startup in tray")}
            <span className="muted" style={{ display: "block", fontSize: "var(--text-xs)" }}>
              {t("Start hidden in the system tray. Dorwy stays quiet until you click its tray icon.")}
            </span>
          </span>
        </label>

        <label className="settings-field" style={{ flexDirection: "row", alignItems: "center", gap: 10 }}>
          <input
            type="checkbox"
            checked={closeToTray}
            onChange={(event) => {
              setCloseToTray(event.target.checked);
              void apply("close_to_tray", event.target.checked);
            }}
          />
          <span>
            {t("Close to tray")}
            <span className="muted" style={{ display: "block", fontSize: "var(--text-xs)" }}>
              {t(
                "Closing the window hides Dorwy to the tray instead of quitting. Use Quit on the tray icon to exit for real.",
              )}
            </span>
          </span>
        </label>
      </div>
    </div>
  );
}

/**
 * Application-level preferences, not media data. Tabbed so each concern
 * gets its own room instead of one endless scroll, including the two
 * things that used to be buried: which folders were imported (and how
 * to undo a wrong one), and where backups live.
 */
export function SettingsView() {
  const { theme, toggleTheme } = useTheme();
  const { language, setLanguage, t } = useI18n();
  const [tab, setTab] = useState<SettingsTab>("general");
  const [preferredPlayer, setPreferredPlayer] = useState("");
  const [thumbnailSize, setThumbnailSize] = useState("medium");
  const [defaultSorting, setDefaultSorting] = useState("sort_title");
  const [saved, setSaved] = useState<string | null>(null);

  useEffect(() => {
    allSettings().then((result) => {
      if (!result) return;
      setPreferredPlayer(result.preferred_external_player ?? "");
      setThumbnailSize(result.thumbnail_size ?? "medium");
      setDefaultSorting(result.default_sorting ?? "sort_title");
    });
  }, []);

  function flashSaved(key: string) {
    setSaved(key);
    window.setTimeout(() => setSaved((current) => (current === key ? null : current)), 1500);
  }

  return (
    <div>
      <div className="view-header">
        <div>
          <h1 className="view-heading">
            <SettingsIcon size={20} style={{ verticalAlign: "-3px", marginRight: 8 }} />
            {t("Settings")}
          </h1>
          <p className="view-subheading">
            {t("Stored locally next to your library. Nothing here leaves your machine.")}
          </p>
        </div>
      </div>

      <div className="media-detail-tabs" role="tablist" style={{ marginBottom: "var(--space-6)" }}>
        {TABS.map((entry) => (
          <button
            key={entry.key}
            role="tab"
            className="media-detail-tab"
            data-active={tab === entry.key}
            onClick={() => setTab(entry.key)}
          >
            {t(entry.label)}
          </button>
        ))}
      </div>

      {tab === "general" && (
        <>
          <StartupTrayPanel />
          <div className="settings-section">
            <div className="settings-section-header">
              <div>
                <h2 className="view-subheading">{t("Appearance & behavior")}</h2>
                <p className="muted">{t("The full theme editor with custom palettes lives under Themes in the sidebar.")}</p>
              </div>
            </div>

            <div className="settings-grid">
              <div className="settings-field">
                <label className="settings-field-label" htmlFor="setting-language">
                  {t("Language")}
                </label>
                <select
                  id="setting-language"
                  className="input"
                  value={language}
                  onChange={(event) => setLanguage(event.target.value as Language)}
                >
                  {(Object.keys(LANGUAGE_LABELS) as Language[]).map((code) => (
                    <option key={code} value={code}>
                      {LANGUAGE_LABELS[code]}
                    </option>
                  ))}
                </select>
              </div>

              <div className="settings-field">
                <label className="settings-field-label" htmlFor="setting-theme">
                  {t("Theme")}
                </label>
                <button className="btn btn-secondary" id="setting-theme" onClick={toggleTheme}>
                  {theme.mode === "dark" ? t("Dark, click to switch") : t("Light, click to switch")}
                </button>
              </div>

              <div className="settings-field">
                <label className="settings-field-label" htmlFor="setting-player">
                  {t("Preferred external player")}
                </label>
                <input
                  id="setting-player"
                  className="input"
                  placeholder={t("e.g. mpv, vlc, MusicBee")}
                  value={preferredPlayer}
                  onChange={(event) => setPreferredPlayer(event.target.value)}
                  onBlur={() => {
                    setSetting("preferred_external_player", preferredPlayer);
                    flashSaved("player");
                  }}
                />
                {saved === "player" && <p className="settings-flash-inline">{t("Saved")}</p>}
              </div>

              <div className="settings-field">
                <label className="settings-field-label" htmlFor="setting-thumbnail-size">
                  {t("Thumbnail size")}
                </label>
                <select
                  id="setting-thumbnail-size"
                  className="input"
                  value={thumbnailSize}
                  onChange={(event) => {
                    setThumbnailSize(event.target.value);
                    setSetting("thumbnail_size", event.target.value);
                    flashSaved("thumbnail");
                  }}
                >
                  {THUMBNAIL_SIZES.map((size) => (
                    <option key={size} value={size}>
                      {t(THUMBNAIL_LABELS[size])}
                    </option>
                  ))}
                </select>
                {saved === "thumbnail" && <p className="settings-flash-inline">{t("Saved")}</p>}
              </div>

              <div className="settings-field">
                <label className="settings-field-label" htmlFor="setting-default-sort">
                  {t("Default sorting")}
                </label>
                <select
                  id="setting-default-sort"
                  className="input"
                  value={defaultSorting}
                  onChange={(event) => {
                    setDefaultSorting(event.target.value);
                    setSetting("default_sorting", event.target.value);
                    flashSaved("sort");
                  }}
                >
                  {SORT_OPTIONS.map(([value, label]) => (
                    <option key={value} value={value}>
                      {t(label)}
                    </option>
                  ))}
                </select>
                {saved === "sort" && <p className="settings-flash-inline">{t("Saved")}</p>}
              </div>
            </div>
          </div>

          <ShortcutsPanel />
          <WorkspacesPanel />
        </>
      )}

      {tab === "library" && (
        <>
          <ImportedFoldersPanel />
          <LibraryHealthPanel />
        </>
      )}

      {tab === "backups" && <BackupsPanel />}

      {tab === "notifications" && (
        <>
          <NotificationSettingsPanel />
          <RemindersPanel />
        </>
      )}
    </div>
  );
}
