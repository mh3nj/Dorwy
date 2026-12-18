import { useCallback, useEffect, useState, type FormEvent } from "react";
import {
  Activity,
  AlertTriangle,
  CheckCircle2,
  Download,
  Gauge,
  LifeBuoy,
  ScrollText,
  ShieldAlert,
  Wrench,
  XCircle,
} from "lucide-react";
import { EmptyState } from "@/components/EmptyState";
import { useI18n } from "@/i18n";
import { formatDateTime } from "@/lib/format";
import {
  benchmarkDatabase,
  benchmarkMetadata,
  benchmarkSearch,
  benchmarkThumbnail,
  clearLogs,
  disableSafeMode,
  enableSafeMode,
  explainRollback,
  exportDiagnosticSnapshot,
  exportLogs,
  generateDiagnosticSnapshot,
  getSafeModeStatus,
  getVersionInfo,
  listLogComponents,
  listLogs,
  listMigrationHistory,
  listMigrationReports,
  listRecoveryHistory,
  previewMigration,
  previewRepairBrokenReferences,
  runDiagnostics,
  runMigrationWithBackup,
  runRepair,
} from "@/lib/tauri";
import type {
  BenchmarkResult,
  DiagnosticCheckName,
  DiagnosticsReport,
  DiagnosticSnapshot,
  LogEntry,
  LogLevel,
  MigrationHistoryEntry,
  MigrationPreview,
  MigrationReport,
  MigrationReportEntry,
  RecoveryHistoryEntry,
  RecoveryRepairName,
  ReferenceValidationReport,
  RollbackExplanation,
  VersionInfo,
} from "@/types/media";
import { DIAGNOSTIC_CHECK_NAMES, RECOVERY_REPAIRS } from "@/types/media";

const CHECK_LABELS: Record<DiagnosticCheckName, string> = {
  database: "Database",
  search: "Search index",
  plugins: "Plugins",
  themes: "Themes",
  workspaces: "Workspaces",
  automation: "Automation",
  health: "Health",
};

const REPAIR_LABELS: Record<RecoveryRepairName, string> = {
  repair_broken_references: "Repair broken references",
  rebuild_search_index: "Rebuild search index",
  optimize_database: "Optimize database",
  vacuum_database: "Vacuum database",
  clear_cache: "Clear cache",
  reset_configuration: "Reset configuration",
  reset_theme: "Reset theme",
  disable_all_plugins: "Disable all plugins",
};

const REPAIR_DESCRIPTIONS: Record<RecoveryRepairName, string> = {
  repair_broken_references: "Removes any custom relationship or backlink pointing at something deleted.",
  rebuild_search_index: "Regenerates the search index from scratch.",
  optimize_database: "Runs SQLite's own query planner optimization. Safe and fast, with no structural change.",
  vacuum_database: "Reclaims disk space left behind by deleted rows.",
  clear_cache: "Empties the thumbnail cache. It rebuilds itself as needed.",
  reset_configuration: "Reverts every setting to its default. Your library and everything in it is untouched.",
  reset_theme: "Reverts just the theme to the default, other settings stay put.",
  disable_all_plugins: "Turns off every plugin that is currently enabled.",
};

const SCORE_LABELS: Record<string, string> = {
  excellent: "Excellent",
  good: "Good",
  needs_attention: "Needs attention",
  warning: "Warning",
  critical: "Critical",
};

const LOG_LEVEL_LABELS: Record<LogLevel, string> = {
  debug: "Debug",
  info: "Info",
  warning: "Warning",
  error: "Error",
};

function StatusIcon({ status }: { status: string }) {
  if (status === "pass") return <CheckCircle2 size={14} style={{ color: "var(--color-success, var(--color-accent))" }} />;
  if (status === "warning") return <AlertTriangle size={14} style={{ color: "var(--color-warning, orange)" }} />;
  if (status === "fail") return <XCircle size={14} style={{ color: "var(--color-danger, red)" }} />;
  return <span className="muted">-</span>;
}

// ---------------------------------------------------------------------
// Overview tab: Safe Mode + Diagnostic Snapshot
// ---------------------------------------------------------------------

function SafeModeCard() {
  const { t } = useI18n();
  const [active, setActive] = useState<boolean | null>(null);
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    getSafeModeStatus().then((result) => setActive(result ?? false));
  }, []);

  async function toggle() {
    if (active === null || busy) return;
    const next = !active;
    // Flip the switch right away so the card never feels stuck while
    // the backend spins up. Revert only when the call actually fails.
    setActive(next);
    setBusy(true);
    try {
      const result = next ? await enableSafeMode() : await disableSafeMode();
      if (result) setActive(result.safe_mode_enabled);
      else setActive(!next);
    } finally {
      setBusy(false);
    }
  }

  const label = active === null ? "checking" : busy ? "working" : active ? "on" : "off";

  return (
    <div className="card insights-section">
      <div className="automation-rule-header">
        <label className="notification-settings-toggle">
          <input type="checkbox" checked={active === true} disabled={active === null || busy} onChange={toggle} />
          <strong>
            <ShieldAlert size={14} style={{ verticalAlign: -2, marginRight: 4 }} /> {t("Safe Mode")}
          </strong>
        </label>
        <span className="chip">{t(label)}</span>
      </div>
      <p className="muted">
        {t(
          "Pauses plugins, automation rules, and new background jobs so a misbehaving one can't make things worse while you fix it. Recovery keeps working the whole time, which is the point.",
        )}
      </p>
    </div>
  );
}

function SnapshotCard() {
  const { t } = useI18n();
  const [snapshot, setSnapshot] = useState<DiagnosticSnapshot | null>(null);
  const [busy, setBusy] = useState(false);

  async function handleGenerate() {
    setBusy(true);
    const result = await generateDiagnosticSnapshot();
    setBusy(false);
    setSnapshot(result);
  }

  async function handleExport(format: "json" | "markdown") {
    if (!snapshot) return;
    const text = await exportDiagnosticSnapshot(snapshot, format);
    if (!text) return;
    const blob = new Blob([text], { type: format === "json" ? "application/json" : "text/markdown" });
    const url = URL.createObjectURL(blob);
    const link = document.createElement("a");
    link.href = url;
    link.download = `dorwy-diagnostic-snapshot.${format === "json" ? "json" : "md"}`;
    link.click();
    URL.revokeObjectURL(url);
  }

  return (
    <div className="card insights-section">
      <div className="health-section-header">
        <p className="collection-card-name">
          <Activity size={14} style={{ verticalAlign: -2, marginRight: 4 }} /> {t("Diagnostic snapshot")}
        </p>
        <button className="btn btn-secondary" disabled={busy} onClick={handleGenerate}>
          {busy ? t("Generating...") : t("Generate")}
        </button>
      </div>
      <p className="muted">
        {t(
          "A shareable summary for troubleshooting: versions, plugin, job, and health counts, plus recent errors. It never includes your notes, titles, or anything else you wrote.",
        )}
      </p>
      {snapshot && (
        <>
          <ul className="health-run-list">
            <li className="health-run-row">
              <span className="health-run-path">{t("Application / database version")}</span>
              <span className="muted">
                {t("v{app} / schema {schema}", {
                  app: snapshot.application_version,
                  schema: snapshot.database_version,
                })}
              </span>
            </li>
            <li className="health-run-row">
              <span className="health-run-path">{t("Plugins")}</span>
              <span className="muted">
                {t("{enabled} enabled of {installed} installed", {
                  enabled: snapshot.enabled_plugins,
                  installed: snapshot.installed_plugins,
                })}
              </span>
            </li>
            <li className="health-run-row">
              <span className="health-run-path">{t("Health")}</span>
              <span className="muted">
                {t("{label} ({value}/100)", {
                  label: t(SCORE_LABELS[snapshot.health_summary.score_label] ?? snapshot.health_summary.score_label),
                  value: snapshot.health_summary.score_value,
                })}
              </span>
            </li>
            <li className="health-run-row">
              <span className="health-run-path">{t("Recent errors")}</span>
              <span className="muted">{snapshot.recent_error_count}</span>
            </li>
          </ul>
          <div className="stacked-form-inline">
            <button className="btn-text" onClick={() => handleExport("markdown")}>
              <Download size={12} /> {t("Export Markdown")}
            </button>
            <button className="btn-text" onClick={() => handleExport("json")}>
              <Download size={12} /> {t("Export JSON")}
            </button>
          </div>
        </>
      )}
    </div>
  );
}

// ---------------------------------------------------------------------
// Diagnostics tab
// ---------------------------------------------------------------------

function DiagnosticsTab() {
  const { t } = useI18n();
  const [selected, setSelected] = useState<DiagnosticCheckName[]>([...DIAGNOSTIC_CHECK_NAMES]);
  const [report, setReport] = useState<DiagnosticsReport | null>(null);
  const [busy, setBusy] = useState(false);

  function toggle(name: DiagnosticCheckName) {
    setSelected((current) => (current.includes(name) ? current.filter((c) => c !== name) : [...current, name]));
  }

  async function handleRun() {
    setBusy(true);
    const result = await runDiagnostics(selected);
    setBusy(false);
    setReport(result);
  }

  return (
    <div className="automation-view">
      <p className="view-subheading">
        {t(
          "Every check reads the real database, plugins, and theme files, nothing simulated. Nothing here writes to your library.",
        )}
      </p>
      <div className="notification-settings-grid">
        {DIAGNOSTIC_CHECK_NAMES.map((name) => (
          <label key={name} className="notification-settings-toggle">
            <input type="checkbox" checked={selected.includes(name)} onChange={() => toggle(name)} />
            {t(CHECK_LABELS[name])}
          </label>
        ))}
      </div>
      <button className="btn btn-primary" disabled={busy || selected.length === 0} onClick={handleRun}>
        {busy ? t("Running...") : t("Run diagnostics")}
      </button>

      {report && (
        <div>
          {(Object.keys(report.results) as DiagnosticCheckName[]).map((name) => {
            const section = report.results[name];
            if (!section) return null;
            return (
              <div key={name} className="card insights-section">
                <p className="collection-card-name">{t(CHECK_LABELS[name])}</p>
                <ul className="health-run-list">
                  {section.checks.map((check, index) => (
                    <li key={index} className="health-run-row">
                      <StatusIcon status={check.status} />
                      <span className="health-run-path" style={{ flex: 1 }}>
                        {check.name}
                      </span>
                      <span className="muted">{check.message}</span>
                    </li>
                  ))}
                </ul>
              </div>
            );
          })}
        </div>
      )}
    </div>
  );
}

// ---------------------------------------------------------------------
// Recovery tab
// ---------------------------------------------------------------------

function RecoveryTab() {
  const { t } = useI18n();
  const [busyRepair, setBusyRepair] = useState<RecoveryRepairName | null>(null);
  const [lastResult, setLastResult] = useState<string | null>(null);
  const [history, setHistory] = useState<RecoveryHistoryEntry[]>([]);
  const [referencePreview, setReferencePreview] = useState<ReferenceValidationReport | null>(null);

  const refreshHistory = useCallback(() => {
    listRecoveryHistory().then((result) => setHistory(result ?? []));
  }, []);

  useEffect(() => {
    refreshHistory();
  }, [refreshHistory]);

  async function handlePreviewReferences() {
    const result = await previewRepairBrokenReferences();
    setReferencePreview(result);
  }

  async function handleRepair(name: RecoveryRepairName) {
    setBusyRepair(name);
    const result = await runRepair(name);
    setBusyRepair(null);
    const repairName = t(REPAIR_LABELS[name]);
    setLastResult(result ? t("{repair}: done.", { repair: repairName }) : t("{repair} failed.", { repair: repairName }));
    if (name === "repair_broken_references") setReferencePreview(null);
    refreshHistory();
  }

  return (
    <div className="automation-view">
      <p className="view-subheading">
        {t(
          "Every repair here calls the real function directly, not through the background job queue, so these keep working even while Safe Mode is active.",
        )}
      </p>
      <ul className="automation-rule-list">
        {RECOVERY_REPAIRS.map((name) => (
          <li key={name} className="automation-rule-card card">
            <div className="automation-rule-header">
              <strong>{t(REPAIR_LABELS[name])}</strong>
              <div className="stacked-form-inline">
                {name === "repair_broken_references" && (
                  <button className="btn-text" type="button" onClick={handlePreviewReferences}>
                    {t("Preview")}
                  </button>
                )}
                <button
                  className="btn btn-secondary"
                  disabled={busyRepair !== null}
                  onClick={() => handleRepair(name)}
                >
                  <Wrench size={12} /> {busyRepair === name ? t("Running...") : t("Run")}
                </button>
              </div>
            </div>
            <p className="muted">{t(REPAIR_DESCRIPTIONS[name])}</p>
            {name === "repair_broken_references" && referencePreview && (
              <p className="import-form-summary">
                {t("Checked {checked} references, {broken} broken.", {
                  checked: referencePreview.checked,
                  broken: referencePreview.broken.length,
                })}
                {referencePreview.broken.length === 0 && <span> {t("Nothing to repair.")}</span>}
              </p>
            )}
          </li>
        ))}
      </ul>
      {lastResult && <p className="import-form-summary">{lastResult}</p>}

      {history.length > 0 && (
        <div className="automation-history">
          <h2 className="view-subheading">{t("Recovery history")}</h2>
          <ul className="note-list">
            {history.map((entry) => (
              <li key={entry.id} className="automation-run-row">
                <span>
                  <strong>{entry.action_name}</strong>{" "}
                  <span className="muted">
                    · {entry.action_type} · {entry.outcome} · {formatDateTime(entry.created_at)}
                  </span>
                </span>
              </li>
            ))}
          </ul>
        </div>
      )}
    </div>
  );
}

// ---------------------------------------------------------------------
// Benchmarks tab
// ---------------------------------------------------------------------

function BenchmarkRow({ label, result }: { label: string; result: BenchmarkResult | null }) {
  const { t } = useI18n();
  if (!result) return null;
  if (result.skipped) {
    return (
      <li className="health-run-row">
        <span className="health-run-path">{t(label)}</span>
        <span className="muted">{t("skipped, {reason}", { reason: result.reason ?? "" })}</span>
      </li>
    );
  }
  return (
    <li className="health-run-row">
      <span className="health-run-path">{t(label)}</span>
      <span className="muted">
        {t("avg {avg}ms · min {min}ms · max {max}ms ({iterations}x)", {
          avg: result.avg_ms,
          min: result.min_ms,
          max: result.max_ms,
          iterations: result.iterations,
        })}
      </span>
    </li>
  );
}

function BenchmarksTab() {
  const { t } = useI18n();
  const [busy, setBusy] = useState(false);
  const [results, setResults] = useState<{
    search: BenchmarkResult | null;
    database: BenchmarkResult | null;
    thumbnail: BenchmarkResult | null;
    metadata: BenchmarkResult | null;
  }>({ search: null, database: null, thumbnail: null, metadata: null });

  async function handleRun() {
    setBusy(true);
    const [search, database, thumbnail, metadata] = await Promise.all([
      benchmarkSearch(),
      benchmarkDatabase(),
      benchmarkThumbnail(),
      benchmarkMetadata(),
    ]);
    setBusy(false);
    setResults({ search, database, thumbnail, metadata });
  }

  return (
    <div className="automation-view">
      <p className="view-subheading">
        {t(
          "Timed against synthetic data and real read-only queries, never your actual media files, and never anything that modifies your library.",
        )}
      </p>
      <button className="btn btn-primary" disabled={busy} onClick={handleRun}>
        <Gauge size={14} /> {busy ? t("Running...") : t("Run benchmarks")}
      </button>
      {(results.search || results.database || results.thumbnail || results.metadata) && (
        <ul className="health-run-list">
          <BenchmarkRow label="Search" result={results.search} />
          <BenchmarkRow label="Database read" result={results.database} />
          <BenchmarkRow label="Thumbnail generation" result={results.thumbnail} />
          <BenchmarkRow label="Metadata parsing" result={results.metadata} />
        </ul>
      )}
    </div>
  );
}

// ---------------------------------------------------------------------
// Logs tab
// ---------------------------------------------------------------------

function LogRow({ entry }: { entry: LogEntry }) {
  const { t } = useI18n();
  return (
    <li className="health-run-row">
      <span className="chip">{t(LOG_LEVEL_LABELS[entry.level] ?? entry.level)}</span>
      <span className="health-run-path" style={{ flex: 1 }}>
        {entry.component}
      </span>
      <span className="muted">{entry.message}</span>
      <span className="muted">{formatDateTime(entry.created_at)}</span>
    </li>
  );
}

const ALL_LOG_LEVELS: LogLevel[] = ["debug", "info", "warning", "error"];

function LogsTab() {
  const { t } = useI18n();
  const [entries, setEntries] = useState<LogEntry[]>([]);
  const [components, setComponents] = useState<string[]>([]);
  const [levels, setLevels] = useState<LogLevel[]>([]);
  const [component, setComponent] = useState("");
  const [search, setSearch] = useState("");

  const refresh = useCallback(() => {
    listLogs({ level: levels.length > 0 ? levels : undefined, component: component || undefined, search: search || undefined }).then(
      (result) => setEntries(result ?? []),
    );
  }, [levels, component, search]);

  useEffect(() => {
    refresh();
    listLogComponents().then((result) => setComponents(result ?? []));
  }, [refresh]);

  function toggleLevel(level: LogLevel) {
    setLevels((current) => (current.includes(level) ? current.filter((l) => l !== level) : [...current, level]));
  }

  function handleFilterSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    refresh();
  }

  async function handleExport(format: "markdown" | "json" | "csv") {
    const text = await exportLogs(format, levels.length > 0 ? levels : undefined);
    if (!text) return;
    const blob = new Blob([text], { type: "text/plain" });
    const url = URL.createObjectURL(blob);
    const link = document.createElement("a");
    link.href = url;
    link.download = `dorwy-logs.${format === "markdown" ? "md" : format}`;
    link.click();
    URL.revokeObjectURL(url);
  }

  async function handleClear() {
    await clearLogs();
    refresh();
  }

  return (
    <div className="automation-view">
      <form className="import-form-row" onSubmit={handleFilterSubmit}>
        <div className="notification-settings-grid">
          {ALL_LOG_LEVELS.map((lvl) => (
            <label key={lvl} className="notification-settings-toggle">
              <input type="checkbox" checked={levels.includes(lvl)} onChange={() => toggleLevel(lvl)} />
              {t(LOG_LEVEL_LABELS[lvl])}
            </label>
          ))}
        </div>
        <select className="input import-form-select" value={component} onChange={(e) => setComponent(e.target.value)}>
          <option value="">{t("All components")}</option>
          {components.map((c) => (
            <option key={c} value={c}>
              {c}
            </option>
          ))}
        </select>
        <input
          className="input"
          type="text"
          placeholder={t("Search message text...")}
          value={search}
          onChange={(e) => setSearch(e.target.value)}
        />
        <button className="btn btn-secondary" type="submit">
          {t("Filter")}
        </button>
      </form>

      <div className="stacked-form-inline">
        <button className="btn-text" onClick={() => handleExport("markdown")}>
          <Download size={12} /> Markdown
        </button>
        <button className="btn-text" onClick={() => handleExport("json")}>
          <Download size={12} /> JSON
        </button>
        <button className="btn-text" onClick={() => handleExport("csv")}>
          <Download size={12} /> CSV
        </button>
        <button className="btn-text" onClick={handleClear}>
          {t("Clear all logs")}
        </button>
      </div>

      {entries.length === 0 ? (
        <EmptyState
          icon={ScrollText}
          title={t("No log entries")}
          description={t("Nothing has been logged yet, or your filters don't match anything.")}
        />
      ) : (
        <ul className="health-run-list">
          {entries.map((entry) => (
            <LogRow key={entry.id} entry={entry} />
          ))}
        </ul>
      )}
    </div>
  );
}

// ---------------------------------------------------------------------
// Version tab
// ---------------------------------------------------------------------

function VersionInfoCard({ info }: { info: VersionInfo }) {
  const { t } = useI18n();
  return (
    <div className="card insights-section">
      <p className="collection-card-name">{t("Version information")}</p>
      <ul className="health-run-list">
        <li className="health-run-row">
          <span className="health-run-path">{t("Application version")}</span>
          <span className="muted">{info.application_version}</span>
        </li>
        <li className="health-run-row">
          <span className="health-run-path">{t("Database schema version")}</span>
          <span className="muted">
            {t("v{version} ({count} migrations applied)", {
              version: info.database_version,
              count: info.migration_count,
            })}
          </span>
        </li>
        <li className="health-run-row">
          <span className="health-run-path">{t("Export format version")}</span>
          <span className="muted">{info.export_format_version}</span>
        </li>
        <li className="health-run-row">
          <span className="health-run-path">{t("Configuration version")}</span>
          <span className="muted">{info.configuration_version}</span>
        </li>
        <li className="health-run-row">
          <span className="health-run-path">{t("Plugin SDK versions supported")}</span>
          <span className="muted">{info.plugin_sdk_versions_supported.join(", ")}</span>
        </li>
      </ul>
    </div>
  );
}

function MigrationCard({
  preview,
  onMigrated,
}: {
  preview: MigrationPreview | null;
  onMigrated: () => void;
}) {
  const { t } = useI18n();
  const [createBackupFirst, setCreateBackupFirst] = useState(true);
  const [busy, setBusy] = useState(false);
  const [report, setReport] = useState<MigrationReport | null>(null);

  async function handleRun() {
    setBusy(true);
    const result = await runMigrationWithBackup(createBackupFirst);
    setBusy(false);
    setReport(result);
    onMigrated();
  }

  if (!preview) return null;

  return (
    <div className="card insights-section">
      <p className="collection-card-name">{t("Migration")}</p>
      {preview.up_to_date ? (
        <p className="muted">{t("The database schema is current. Nothing is pending.")}</p>
      ) : (
        <>
          <p className="muted">
            {t("{count} migrations pending, from v{from} to v{to}.", {
              count: preview.pending_migrations.length,
              from: preview.current_version,
              to: preview.latest_available_version,
            })}{" "}
            {preview.estimated_duration}
          </p>
          <ul className="health-run-list">
            {preview.pending_migrations.map((m) => (
              <li key={m.version} className="health-run-row">
                <span className="health-run-path">v{m.version}</span>
                <span className="muted">{m.description}</span>
              </li>
            ))}
          </ul>
          <label className="notification-settings-toggle">
            <input type="checkbox" checked={createBackupFirst} onChange={(e) => setCreateBackupFirst(e.target.checked)} />
            {t("Create a safety backup first (recommended)")}
          </label>
          <button className="btn btn-primary" disabled={busy} onClick={handleRun}>
            {busy ? t("Migrating...") : t("Run migration")}
          </button>
        </>
      )}
      {report && (
        <p className="import-form-summary">
          {t("Migrated v{from} → v{to}. {count} steps applied in {duration}ms.", {
            from: report.version_from,
            to: report.version_to,
            count: report.actions_performed.length,
            duration: report.duration_ms,
          })}
          {report.backup_path && <span> {t("Backup: {path}.", { path: report.backup_path })}</span>}
          {report.errors.length > 0 && (
            <span> {t("Errors: {errors}", { errors: report.errors.join("; ") })}</span>
          )}
        </p>
      )}
    </div>
  );
}

function RollbackCard({ explanation }: { explanation: RollbackExplanation | null }) {
  const { t } = useI18n();
  if (!explanation) return null;
  return (
    <div className="card insights-section">
      <p className="collection-card-name">{t("Rollback")}</p>
      <p className="muted">{explanation.reason}</p>
    </div>
  );
}

function MigrationHistoryList({ history }: { history: MigrationHistoryEntry[] }) {
  const { t } = useI18n();
  if (history.length === 0) return null;
  return (
    <div className="automation-history">
      <h2 className="view-subheading">{t("Migration history")}</h2>
      <ul className="note-list">
        {history.map((entry) => (
          <li key={entry.version} className="automation-run-row">
            <span>
              <strong>v{entry.version}</strong> <span className="muted">- {entry.description}</span>
            </span>
            <span className="muted">{formatDateTime(entry.applied_at)}</span>
          </li>
        ))}
      </ul>
    </div>
  );
}

function MigrationReportsList({ reports }: { reports: MigrationReportEntry[] }) {
  const { t } = useI18n();
  if (reports.length === 0) return null;
  return (
    <div className="automation-history">
      <h2 className="view-subheading">{t("Migration reports")}</h2>
      <ul className="note-list">
        {reports.map((entry) => (
          <li key={entry.id} className="automation-run-row">
            <span>
              <strong>
                v{entry.result.version_from} → v{entry.result.version_to}
              </strong>{" "}
              <span className="muted">
                · {entry.outcome} · {formatDateTime(entry.created_at)}
              </span>
            </span>
          </li>
        ))}
      </ul>
    </div>
  );
}

function VersionTab() {
  const [info, setInfo] = useState<VersionInfo | null>(null);
  const [preview, setPreview] = useState<MigrationPreview | null>(null);
  const [rollback, setRollback] = useState<RollbackExplanation | null>(null);
  const [history, setHistory] = useState<MigrationHistoryEntry[]>([]);
  const [reports, setReports] = useState<MigrationReportEntry[]>([]);

  const refresh = useCallback(() => {
    getVersionInfo().then((result) => setInfo(result));
    previewMigration().then((result) => setPreview(result));
    listMigrationHistory().then((result) => setHistory(result ?? []));
    listMigrationReports().then((result) => setReports(result ?? []));
  }, []);

  useEffect(() => {
    refresh();
    explainRollback().then((result) => setRollback(result));
  }, [refresh]);

  return (
    <div className="automation-view">
      {info && <VersionInfoCard info={info} />}
      <MigrationCard preview={preview} onMigrated={refresh} />
      <RollbackCard explanation={rollback} />
      <MigrationHistoryList history={history} />
      <MigrationReportsList reports={reports} />
    </div>
  );
}

// ---------------------------------------------------------------------

const TABS = ["overview", "diagnostics", "recovery", "benchmarks", "logs", "version"] as const;
type Tab = (typeof TABS)[number];

const TAB_LABELS: Record<Tab, string> = {
  overview: "Overview",
  diagnostics: "Diagnostics",
  recovery: "Recovery",
  benchmarks: "Benchmarks",
  logs: "Logs",
  version: "Version",
};

/**
 * Safe Mode, diagnostics, benchmarks, snapshots, recovery tools, the log
 * viewer, and version history with migration preview and rollback, all
 * in one place, since they all answer some version of the same question:
 * is something wrong, and can I understand or fix it myself.
 */
export function DiagnosticsView() {
  const { t } = useI18n();
  const [tab, setTab] = useState<Tab>("overview");

  return (
    <div>
      <div className="view-header">
        <div>
          <h1 className="view-heading">{t("Diagnostics")}</h1>
          <p className="view-subheading">
            <LifeBuoy size={13} style={{ verticalAlign: -2, marginRight: 4 }} />
            {t("Testing, diagnostics, and recovery, for when something needs a closer look.")}
          </p>
        </div>
      </div>
      <div className="media-detail-tabs" role="tablist">
        {TABS.map((tabKey) => (
          <button
            key={tabKey}
            role="tab"
            className="media-detail-tab"
            data-active={tab === tabKey}
            onClick={() => setTab(tabKey)}
          >
            {t(TAB_LABELS[tabKey])}
          </button>
        ))}
      </div>
      <div className="media-detail-tab-content">
        {tab === "overview" && (
          <div className="automation-view">
            <SafeModeCard />
            <SnapshotCard />
          </div>
        )}
        {tab === "diagnostics" && <DiagnosticsTab />}
        {tab === "recovery" && <RecoveryTab />}
        {tab === "benchmarks" && <BenchmarksTab />}
        {tab === "logs" && <LogsTab />}
        {tab === "version" && <VersionTab />}
      </div>
    </div>
  );
}
