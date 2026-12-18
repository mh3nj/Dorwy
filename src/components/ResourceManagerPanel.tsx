import { useCallback, useEffect, useState } from "react";
import { Database, HardDrive, RotateCcw, ShieldCheck, Trash2 } from "lucide-react";
import { formatBytes, formatRelativeTime } from "@/lib/format";
import {
  clearCache,
  createBackup,
  getCacheBreakdown,
  getResourceLimits,
  getResourceUsage,
  listBackups,
  optimizeDatabase,
  restoreBackup,
  runIntegrityCheck,
  setResourceLimit,
  vacuumDatabase,
  validateBackup,
} from "@/lib/tauri";
import { useI18n } from "@/i18n";
import type {
  BackupEntry,
  BackupValidationResult,
  CacheBreakdown,
  IntegrityCheckResult,
  ResourceLimits,
  ResourceUsage,
} from "@/types/media";

const LIMIT_LABELS: Record<keyof ResourceLimits, string> = {
  max_concurrent_jobs: "Max concurrent jobs",
  max_cache_size_mb: "Max cache size (MB)",
  max_thumbnail_cache_mb: "Max thumbnail cache (MB)",
  max_search_index_cache_mb: "Max search index cache (MB)",
  pause_heavy_jobs_on_battery: "Pause heavy jobs on battery",
  reduce_cpu_on_battery: "Reduce CPU usage on battery",
  delay_indexing_while_media_playing: "Delay indexing while media is playing",
};
const TOGGLE_LIMITS = new Set<keyof ResourceLimits>([
  "pause_heavy_jobs_on_battery",
  "reduce_cpu_on_battery",
  "delay_indexing_while_media_playing",
]);

/**
 * Part 13: RESOURCE MANAGER, RESOURCE LIMITS, CACHE MANAGEMENT, DATABASE
 * MAINTENANCE, POWER AWARENESS. CPU/memory usage are intentionally
 * absent, see `jobs/resources.py`'s module docstring for why a
 * per-command subprocess can't honestly report the app's live usage,
 * and docs/ARCHITECTURE.md for where that belongs instead.
 */
export function ResourceManagerPanel() {
  const { t } = useI18n();
  const [usage, setUsage] = useState<ResourceUsage | null>(null);
  const [cache, setCache] = useState<CacheBreakdown | null>(null);
  const [limits, setLimits] = useState<ResourceLimits | null>(null);
  const [backups, setBackups] = useState<BackupEntry[] | null>(null);
  const [integrityResult, setIntegrityResult] = useState<IntegrityCheckResult | null>(null);
  const [validationResults, setValidationResults] = useState<Record<string, BackupValidationResult>>({});
  const [busy, setBusy] = useState<string | null>(null);
  const [confirmingRestore, setConfirmingRestore] = useState<string | null>(null);
  const [restoredAt, setRestoredAt] = useState<string | null>(null);

  const load = useCallback(async () => {
    const [usageResult, cacheResult, limitsResult, backupsResult] = await Promise.all([
      getResourceUsage(),
      getCacheBreakdown(),
      getResourceLimits(),
      listBackups(),
    ]);
    setUsage(usageResult);
    setCache(cacheResult);
    setLimits(limitsResult);
    setBackups(backupsResult ?? []);
  }, []);

  useEffect(() => {
    load();
  }, [load]);

  async function withBusy(key: string, action: () => Promise<void>) {
    setBusy(key);
    await action();
    setBusy(null);
  }

  async function handleClearCache(subfolder?: string) {
    await withBusy(`clear-${subfolder ?? "all"}`, async () => {
      await clearCache(subfolder);
      await load();
    });
  }

  async function handleLimitChange(key: keyof ResourceLimits, value: string) {
    const updated = await setResourceLimit(key, value);
    if (updated) setLimits(updated);
  }

  return (
    <div className="insights-panel">
      {usage && (
        <div className="card insights-section">
          <p className="collection-card-name">
            <HardDrive size={14} style={{ verticalAlign: "-2px", marginRight: 4 }} />
            {t("Resource usage")}
          </p>
          <div className="insights-fact-grid">
            <div>
              <span className="muted">{t("Database size")}</span>
              <p>{formatBytes(usage.database_size_bytes)}</p>
            </div>
            <div>
              <span className="muted">{t("Cache size")}</span>
              <p>{formatBytes(usage.cache_size_bytes)}</p>
            </div>
            <div>
              <span className="muted">{t("Artwork stored")}</span>
              <p>{formatBytes(usage.artwork_size_bytes)}</p>
            </div>
            <div>
              <span className="muted">{t("Search index entries")}</span>
              <p>{usage.search_index_entries}</p>
            </div>
            <div>
              <span className="muted">{t("Active jobs")}</span>
              <p>{usage.active_jobs}</p>
            </div>
            <div>
              <span className="muted">{t("Open libraries")}</span>
              <p>{usage.open_libraries}</p>
            </div>
          </div>
          <p className="muted" style={{ marginTop: "var(--space-2)" }}>
            {t(
              "Live CPU and memory usage isn't shown here. Each command runs in a short-lived process, so there's nothing meaningful to measure by the time a number would reach this screen.",
            )}
          </p>
        </div>
      )}

      {cache && (
        <div className="card insights-section">
          <p className="collection-card-name">{t("Cache")}</p>
          <div className="insights-breakdown-list">
            {Object.entries(cache.by_subfolder).map(([name, bytes]) => (
              <li key={name} className="insights-breakdown-row" style={{ listStyle: "none" }}>
                <span>{name}</span>
                <span className="chip">{formatBytes(bytes)}</span>
                <button
                  className="btn btn-secondary"
                  disabled={busy === `clear-${name}`}
                  onClick={() => handleClearCache(name)}
                >
                  <Trash2 size={12} /> {t("Clear")}
                </button>
              </li>
            ))}
            {Object.keys(cache.by_subfolder).length === 0 && <p className="muted">{t("Cache is empty.")}</p>}
          </div>
          <button
            className="btn btn-danger"
            style={{ marginTop: "var(--space-2)" }}
            disabled={busy === "clear-all"}
            onClick={() => handleClearCache()}
          >
            <Trash2 size={13} /> {t("Clear all cache ({size})", { size: formatBytes(cache.total_bytes) })}
          </button>
          <p className="muted" style={{ marginTop: "var(--space-1)" }}>
            {t(
              "Clearing the cache never deletes artwork or media. Thumbnails just regenerate next time they're needed.",
            )}
          </p>
        </div>
      )}

      <div className="card insights-section">
        <p className="collection-card-name">
          <Database size={14} style={{ verticalAlign: "-2px", marginRight: 4 }} />
          {t("Database maintenance")}
        </p>
        <div className="artwork-add-form">
          <button
            className="btn btn-secondary"
            disabled={busy === "integrity"}
            onClick={() =>
              withBusy("integrity", async () => setIntegrityResult(await runIntegrityCheck()))
            }
          >
            {t("Check integrity")}
          </button>
          <button
            className="btn btn-secondary"
            disabled={busy === "optimize"}
            onClick={() => withBusy("optimize", async () => void (await optimizeDatabase()))}
          >
            {t("Optimize")}
          </button>
          <button
            className="btn btn-secondary"
            disabled={busy === "vacuum"}
            onClick={() => withBusy("vacuum", async () => void (await vacuumDatabase()))}
          >
            {t("Vacuum")}
          </button>
          <button
            className="btn btn-secondary"
            disabled={busy === "backup"}
            onClick={() => withBusy("backup", async () => { await createBackup(); await load(); })}
          >
            {t("Back up now")}
          </button>
        </div>
        {integrityResult && (
          <p className="muted" style={{ marginTop: "var(--space-2)" }}>
            {integrityResult.ok
              ? t("Database integrity: OK")
              : t("Issues found: {details}", { details: integrityResult.messages.join("; ") })}
          </p>
        )}
        <p className="muted" style={{ marginTop: "var(--space-1)" }}>
          {t("Dorwy always makes a backup before anything risky. See the list below.")}
        </p>
      </div>

      {backups && (
        <div className="card insights-section">
          <p className="collection-card-name">{t("Backups ({count})", { count: backups.length })}</p>
          {restoredAt && (
            <p className="muted" style={{ marginTop: "var(--space-1)" }}>
              {t("Restored. Reloading so the rest of the app reflects it...")}
            </p>
          )}
          <ul className="rating-history">
            {backups.map((backup) => (
              <li key={backup.path} className="rating-history-row">
                <span style={{ flex: 1 }}>{backup.name}</span>
                <span className="chip">{formatBytes(backup.size_bytes)}</span>
                <span className="muted">{formatRelativeTime(backup.created_at)}</span>
                {validationResults[backup.path] && (
                  <span className="chip" data-active={validationResults[backup.path].ok}>
                    {validationResults[backup.path].ok
                      ? t("Valid ({count} items)", {
                          count: validationResults[backup.path].media_count ?? 0,
                        })
                      : t("Issues found")}
                  </span>
                )}
                <button
                  className="btn-text"
                  disabled={busy === `validate-${backup.path}`}
                  onClick={() =>
                    withBusy(`validate-${backup.path}`, async () => {
                      const result = await validateBackup(backup.path);
                      if (result) setValidationResults((current) => ({ ...current, [backup.path]: result }));
                    })
                  }
                >
                  <ShieldCheck size={12} /> {t("Validate")}
                </button>
                {confirmingRestore === backup.path ? (
                  <>
                    <button
                      className="btn btn-danger"
                      onClick={() => withBusy("restore", async () => {
                        await restoreBackup(backup.path);
                        setConfirmingRestore(null);
                        setRestoredAt(backup.path);
                        // Every other view's in-memory state (media list,
                        // collections, everything already loaded) was read
                        // from the database file this just overwrote, a
                        // reload is the only way the rest of the app
                        // actually reflects the restored data instead of
                        // silently drifting from what's now on disk.
                        window.setTimeout(() => window.location.reload(), 1200);
                      })}
                    >
                      {t("Confirm restore")}
                    </button>
                    <button className="btn btn-secondary" onClick={() => setConfirmingRestore(null)}>
                      {t("Cancel")}
                    </button>
                  </>
                ) : (
                  <button className="btn btn-secondary" onClick={() => setConfirmingRestore(backup.path)}>
                    <RotateCcw size={12} /> {t("Restore")}
                  </button>
                )}
              </li>
            ))}
            {backups.length === 0 && <p className="muted">{t("No backups yet.")}</p>}
          </ul>
        </div>
      )}

      {limits && (
        <div className="card insights-section">
          <p className="collection-card-name">{t("Resource limits")}</p>
          <div className="notification-settings-grid">
            {(Object.keys(LIMIT_LABELS) as (keyof ResourceLimits)[]).map((key) => (
              <label key={key} className="notification-settings-toggle">
                <span>{t(LIMIT_LABELS[key])}</span>
                {TOGGLE_LIMITS.has(key) ? (
                  <input
                    type="checkbox"
                    checked={limits[key] === "true"}
                    onChange={(event) => handleLimitChange(key, event.target.checked ? "true" : "false")}
                  />
                ) : (
                  <input
                    className="input"
                    style={{ width: 90 }}
                    type="number"
                    value={limits[key]}
                    onChange={(event) => handleLimitChange(key, event.target.value)}
                  />
                )}
              </label>
            ))}
          </div>
          <p className="muted" style={{ marginTop: "var(--space-2)" }}>
            {t(
              "These battery and playback settings are saved, but not enforced yet. Detecting battery state or active playback needs a background process this build doesn't have.",
            )}
          </p>
        </div>
      )}
    </div>
  );
}
