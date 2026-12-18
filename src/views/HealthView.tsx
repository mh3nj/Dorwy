import { useCallback, useEffect, useState } from "react";
import { AlertTriangle, CheckCircle2, Download, HeartPulse, RefreshCw, Wrench } from "lucide-react";
import { EmptyState } from "@/components/EmptyState";
import { useI18n } from "@/i18n";
import { formatRelativeTime } from "@/lib/format";
import {
  clearCache,
  createBackup,
  createJob,
  exportHealthReport,
  getMaintenanceProfile,
  listHealthHistory,
  logHealthRepair,
  repairBrokenReferences,
  runHealthCheck,
  runIntegrityCheck,
  runJob,
  setMaintenanceProfile,
  verifyMediaFiles,
} from "@/lib/tauri";
import type {
  HealthHistoryEntry,
  HealthIssue,
  HealthReport,
  HealthScoreLabel,
  HealthSeverity,
  MaintenanceProfile,
  MaintenanceProfileName,
} from "@/types/media";

const SCORE_LABEL_TEXT: Record<HealthScoreLabel, string> = {
  excellent: "Excellent",
  good: "Good",
  needs_attention: "Needs attention",
  warning: "Warning",
  critical: "Critical",
};

const SEVERITY_LABELS: Record<HealthSeverity, string> = {
  ok: "OK",
  info: "Info",
  warning: "Warning",
  critical: "Critical",
};

const PROFILE_LABELS: Record<MaintenanceProfileName, string> = {
  minimal: "Minimal",
  balanced: "Balanced",
  power_user: "Power user",
  custom: "Custom",
};

// Only repairs that are safe to run with no further input get a
// one-click button, and the click itself is the approval. Repairs that
// need specific target ids (the `merge_*` ones) or a source-path list
// (`generate_thumbnails_batch`) point you at the right view instead of
// guessing at arguments.
const ONE_CLICK_REPAIRS: Record<string, () => Promise<unknown>> = {
  verify_media_files: () => verifyMediaFiles(),
  repair_broken_references: () => repairBrokenReferences(),
  clear_cache: () => clearCache(),
  create_backup: () => createBackup(),
  run_integrity_check: () => runIntegrityCheck(),
  rebuild_search_index: async () => {
    const job = await createJob("rebuild_search_index", "maintenance");
    if (job) await runJob(job.id);
  },
};

const PROFILE_DESCRIPTIONS: Record<MaintenanceProfileName, string> = {
  minimal: "Check only when you ask, no reminders.",
  balanced: "Weekly checks with reminders and suggestions.",
  power_user: "Daily checks, reminders, and suggestions.",
  custom: "A mix of settings that doesn't match a preset.",
};

function IssueRow({ issue, onRepaired }: { issue: HealthIssue; onRepaired: () => void }) {
  const { t } = useI18n();
  const [busy, setBusy] = useState(false);
  const repair = issue.repair_action ? ONE_CLICK_REPAIRS[issue.repair_action] : undefined;

  async function handleRepair() {
    if (!repair || !issue.repair_action) return;
    setBusy(true);
    await repair();
    await logHealthRepair(issue.check, issue.repair_action);
    setBusy(false);
    onRepaired();
  }

  return (
    <li className="rating-history-row">
      <span className="chip">{t(SEVERITY_LABELS[issue.severity] ?? issue.severity)}</span>
      <span style={{ flex: 1 }}>{issue.summary}</span>
      {repair && (
        <button className="btn btn-secondary" disabled={busy} onClick={handleRepair}>
          <Wrench size={12} /> {busy ? t("Fixing...") : t("Fix this")}
        </button>
      )}
      {issue.repair_action && !repair && (
        <span className="muted">{t("See the relevant view to resolve")}</span>
      )}
    </li>
  );
}

/**
 * The health score, the checks behind it, one-click-safe repairs,
 * history, and maintenance profiles. Every check calls a real, tested
 * backend function, and nothing repairs itself without a click.
 */
export function HealthView() {
  const { t } = useI18n();
  const [report, setReport] = useState<HealthReport | null>(null);
  const [history, setHistory] = useState<HealthHistoryEntry[] | null>(null);
  const [profile, setProfile] = useState<MaintenanceProfile | null>(null);
  const [checking, setChecking] = useState(false);

  const check = useCallback(async () => {
    setChecking(true);
    const result = await runHealthCheck();
    setReport(result);
    setChecking(false);
    listHealthHistory(10).then((result) => setHistory(result ?? []));
  }, []);

  useEffect(() => {
    check();
    getMaintenanceProfile().then((result) => setProfile(result));
  }, [check]);

  async function handleProfileChange(name: MaintenanceProfileName) {
    if (name === "custom") return;
    const updated = await setMaintenanceProfile(name);
    if (updated) setProfile(updated);
  }

  const issues = report?.checks.filter((issue) => issue.severity !== "ok") ?? [];
  const clean = report?.checks.filter((issue) => issue.severity === "ok") ?? [];

  return (
    <div>
      <div className="view-header">
        <div>
          <h1 className="view-heading">{t("Health")}</h1>
          <p className="view-subheading">{t("How your library is doing, and what Dorwy can fix on its own")}</p>
        </div>
        <button className="btn btn-secondary" disabled={checking} onClick={check}>
          <RefreshCw size={13} /> {checking ? t("Checking...") : t("Run check")}
        </button>
      </div>

      {report && (
        <div className="insights-panel">
          <div className="card insights-summary-card" style={{ textAlign: "center", padding: "var(--space-4)" }}>
            <HeartPulse size={28} style={{ color: "var(--color-accent)" }} />
            <p className="collection-card-name" style={{ fontSize: "var(--text-xl)", marginTop: "var(--space-2)" }}>
              {t(SCORE_LABEL_TEXT[report.score_label])}
            </p>
            <p className="collection-card-meta">
              {report.issue_count === 0
                ? t("No issues found")
                : t("{count} issues, {critical} critical, {warnings} warnings", {
                    count: report.issue_count,
                    critical: report.critical_count,
                    warnings: report.warning_count,
                  })}
            </p>
            <button
              className="btn btn-secondary"
              style={{ marginTop: "var(--space-2)" }}
              onClick={() => exportHealthReport("markdown")}
            >
              <Download size={12} /> {t("Export report")}
            </button>
          </div>

          {issues.length > 0 ? (
            <div className="card insights-section">
              <p className="collection-card-name">
                <AlertTriangle size={14} style={{ verticalAlign: "-2px", marginRight: 4 }} />
                {t("Needs attention ({count})", { count: issues.length })}
              </p>
              <ul className="rating-history">
                {issues.map((issue) => (
                  <IssueRow key={issue.check} issue={issue} onRepaired={check} />
                ))}
              </ul>
            </div>
          ) : (
            <EmptyState
              icon={CheckCircle2}
              title={t("Everything checks out")}
              description={t("No issues found across any health check.")}
            />
          )}

          {clean.length > 0 && (
            <details className="card insights-section">
              <summary className="collection-card-name" style={{ cursor: "pointer" }}>
                {t("Passing checks ({count})", { count: clean.length })}
              </summary>
              <ul className="insights-breakdown-list">
                {clean.map((issue) => (
                  <li key={issue.check} className="insights-breakdown-row" style={{ listStyle: "none" }}>
                    <CheckCircle2 size={12} style={{ color: "var(--color-success, var(--color-accent))" }} />
                    <span style={{ flex: 1, textTransform: "none" }}>{issue.summary}</span>
                  </li>
                ))}
              </ul>
            </details>
          )}

          {profile && (
            <div className="card insights-section">
              <p className="collection-card-name">{t("Maintenance profile")}</p>
              <div className="artwork-add-form">
                {(["minimal", "balanced", "power_user"] as const).map((name) => (
                  <button
                    key={name}
                    className={profile.profile === name ? "btn btn-primary" : "btn btn-secondary"}
                    onClick={() => handleProfileChange(name)}
                  >
                    {t(PROFILE_LABELS[name])}
                  </button>
                ))}
              </div>
              <p className="muted" style={{ marginTop: "var(--space-2)" }}>
                {t(PROFILE_DESCRIPTIONS[profile.profile])}{" "}
                {t(
                  "Only the on-startup and on-demand schedules run on their own in this build. The others are saved preferences, and nothing enforces them yet.",
                )}
              </p>
            </div>
          )}

          {history && history.length > 1 && (
            <div className="card insights-section">
              <p className="collection-card-name">{t("History")}</p>
              <ul className="rating-history">
                {history.map((entry) => (
                  <li key={entry.id} className="rating-history-row">
                    <span className="chip">{t(SCORE_LABEL_TEXT[entry.score_label])}</span>
                    <span style={{ flex: 1 }}>
                      {entry.issue_count === 1
                        ? t("1 issue")
                        : t("{count} issues", { count: entry.issue_count })}
                    </span>
                    <span className="muted">{formatRelativeTime(entry.created_at)}</span>
                  </li>
                ))}
              </ul>
            </div>
          )}
        </div>
      )}
    </div>
  );
}
