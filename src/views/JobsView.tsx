import { useCallback, useEffect, useState } from "react";
import { Copy, Download, Pause, Play, RotateCcw, Trash2, X, Zap } from "lucide-react";
import { EmptyState } from "@/components/EmptyState";
import { ResourceManagerPanel } from "@/components/ResourceManagerPanel";
import { formatRelativeTime } from "@/lib/format";
import {
  cancelJob,
  clearFinishedJobs,
  createJob,
  deleteJob,
  duplicateJob,
  exportJobLog,
  listJobLogs,
  listJobs,
  pauseJob,
  resumeJob,
  retryJob,
  runJob,
  setJobPriority,
} from "@/lib/tauri";
import type { Job, JobLogEntry, JobPriority, JobStatus } from "@/types/media";
import { useI18n } from "@/i18n";

const STATUS_LABEL: Record<JobStatus, string> = {
  pending: "Pending",
  running: "Running",
  paused: "Paused",
  completed: "Completed",
  cancelled: "Cancelled",
  failed: "Failed",
  waiting: "Waiting",
  retrying: "Retrying",
};

const QUICK_JOBS: { job_type: string; category: string; label: string }[] = [
  { job_type: "verify_media_files", category: "maintenance", label: "Verify files" },
  { job_type: "rebuild_search_index", category: "maintenance", label: "Rebuild search index" },
  { job_type: "integrity_check", category: "maintenance", label: "Check integrity" },
  { job_type: "optimize_database", category: "maintenance", label: "Optimize database" },
  { job_type: "database_backup", category: "maintenance", label: "Back up database" },
];

function JobLogView({ jobId, onClose }: { jobId: number; onClose: () => void }) {
  const { t } = useI18n();
  const [logs, setLogs] = useState<JobLogEntry[] | null>(null);

  useEffect(() => {
    listJobLogs(jobId).then((result) => setLogs(result ?? []));
  }, [jobId]);

  return (
    <div className="card" style={{ marginTop: "var(--space-2)" }}>
      <div className="rating-history-row">
        <span style={{ flex: 1, fontWeight: "var(--weight-medium)" }}>
          {t("Job #{id} log", { id: jobId })}
        </span>
        <button className="btn btn-secondary" onClick={() => exportJobLog(jobId)}>
          <Download size={12} /> {t("Export")}
        </button>
        <button className="icon-btn" aria-label={t("Close log")} onClick={onClose}>
          <X size={14} />
        </button>
      </div>
      <ul className="insights-breakdown-list">
        {(logs ?? []).map((entry) => (
          <li key={entry.id} className="insights-breakdown-row" style={{ listStyle: "none" }}>
            <span className="muted">{formatRelativeTime(entry.created_at)}</span>
            <span style={{ flex: 1, textTransform: "none" }}>{entry.message}</span>
            <span className="chip">{entry.level}</span>
          </li>
        ))}
        {logs !== null && logs.length === 0 && <p className="muted">{t("No log entries yet.")}</p>}
      </ul>
    </div>
  );
}

function JobRow({ job, onChanged }: { job: Job; onChanged: () => void }) {
  const { t } = useI18n();
  const [expandedLog, setExpandedLog] = useState(false);
  const progressPct =
    job.progress_total && job.progress_total > 0
      ? Math.min(100, Math.round((job.progress_current / job.progress_total) * 100))
      : null;

  async function act(fn: () => Promise<unknown>) {
    await fn();
    onChanged();
  }

  return (
    <li className="card" style={{ marginBottom: "var(--space-2)" }}>
      <div className="rating-history-row">
        <span className="chip">{t(STATUS_LABEL[job.status])}</span>
        <span style={{ flex: 1, fontWeight: "var(--weight-medium)" }}>
          {job.job_type.replace(/_/g, " ")}
          {job.current_step && <span className="muted">, {job.current_step}</span>}
        </span>
        <select
          className="input"
          style={{ width: 100 }}
          value={job.priority}
          onChange={(event) => act(() => setJobPriority(job.id, event.target.value as JobPriority))}
        >
          <option value="low">{t("Low")}</option>
          <option value="normal">{t("Normal")}</option>
          <option value="high">{t("High")}</option>
          <option value="critical">{t("Critical")}</option>
        </select>
        <span className="muted">{formatRelativeTime(job.created_at)}</span>
      </div>

      {progressPct !== null && (
        <div className="insights-bar-row" style={{ marginTop: "var(--space-2)" }}>
          <span className="insights-bar-label">{progressPct}%</span>
          <div className="insights-bar-track">
            <div className="insights-bar-fill" style={{ width: `${progressPct}%` }} />
          </div>
          <span className="insights-bar-value">
            {job.progress_current}/{job.progress_total}
          </span>
        </div>
      )}

      {job.error_message && <p className="muted" style={{ marginTop: "var(--space-1)" }}>{job.error_message}</p>}

      <div className="rating-history-row" style={{ marginTop: "var(--space-2)" }}>
        {(job.status === "pending" || job.status === "retrying") && (
          <button className="btn btn-secondary" onClick={() => act(() => runJob(job.id))}>
            <Play size={12} /> {t("Run")}
          </button>
        )}
        {job.status === "running" && (
          <button className="btn btn-secondary" onClick={() => act(() => pauseJob(job.id))}>
            <Pause size={12} /> {t("Pause")}
          </button>
        )}
        {job.status === "paused" && (
          <>
            <button className="btn btn-secondary" onClick={() => act(() => resumeJob(job.id).then(() => runJob(job.id)))}>
              <Play size={12} /> {t("Resume")}
            </button>
          </>
        )}
        {["pending", "running", "paused", "waiting"].includes(job.status) && (
          <button className="btn btn-danger" onClick={() => act(() => cancelJob(job.id))}>
            <X size={12} /> {t("Cancel")}
          </button>
        )}
        {job.status === "failed" && (
          <button className="btn btn-secondary" onClick={() => act(() => retryJob(job.id).then(() => runJob(job.id)))}>
            <RotateCcw size={12} /> {t("Retry")}
          </button>
        )}
        <button className="btn btn-secondary" onClick={() => act(() => duplicateJob(job.id))}>
          <Copy size={12} /> {t("Duplicate")}
        </button>
        <button className="btn btn-secondary" onClick={() => setExpandedLog((current) => !current)}>
          {expandedLog ? t("Hide log") : t("View log")}
        </button>
        {["completed", "cancelled", "failed"].includes(job.status) && (
          <button className="icon-btn" aria-label={t("Delete job")} onClick={() => act(() => deleteJob(job.id))}>
            <Trash2 size={13} />
          </button>
        )}
      </div>

      {expandedLog && <JobLogView jobId={job.id} onClose={() => setExpandedLog(false)} />}
    </li>
  );
}

/**
 * The job queue, its controls, priorities, and logs, plus the Resource
 * Manager (usage, limits, cache, database maintenance).
 */
export function JobsView() {
  const { t } = useI18n();
  const [jobs, setJobs] = useState<Job[] | null>(null);
  const [tab, setTab] = useState<"jobs" | "resources">("jobs");

  const load = useCallback(async () => {
    const result = await listJobs({ limit: 100 });
    setJobs(result ?? []);
  }, []);

  useEffect(() => {
    load();
  }, [load]);

  async function handleQuickStart(jobType: string, category: string) {
    const job = await createJob(jobType, category);
    if (job) {
      await runJob(job.id);
      load();
    }
  }

  return (
    <div>
      <div className="view-header">
        <div>
          <h1 className="view-heading">{t("Jobs")}</h1>
          <p className="view-subheading">{t("Background work, visible and under your control")}</p>
        </div>
        <button className="btn btn-secondary" onClick={() => clearFinishedJobs().then(load)}>
          {t("Clear finished")}
        </button>
      </div>

      <div className="media-detail-tabs" role="tablist" style={{ marginBottom: "var(--space-3)" }}>
        <button role="tab" className="media-detail-tab" data-active={tab === "jobs"} onClick={() => setTab("jobs")}>
          {t("Job Queue")}
        </button>
        <button
          role="tab"
          className="media-detail-tab"
          data-active={tab === "resources"}
          onClick={() => setTab("resources")}
        >
          {t("Resources")}
        </button>
      </div>

      {tab === "jobs" && (
        <>
          <div className="card insights-section" style={{ marginBottom: "var(--space-3)" }}>
            <p className="collection-card-name">
              <Zap size={14} style={{ verticalAlign: "-2px", marginRight: 4 }} />
              {t("Quick start")}
            </p>
            <div className="artwork-add-form">
              {QUICK_JOBS.map((quick) => (
                <button
                  key={quick.job_type}
                  className="btn btn-secondary"
                  onClick={() => handleQuickStart(quick.job_type, quick.category)}
                >
                  {t(quick.label)}
                </button>
              ))}
            </div>
          </div>

          {jobs !== null && jobs.length === 0 && (
            <EmptyState
              icon={Zap}
              title={t("No jobs yet")}
              description={t("Start one above, or import a folder from Settings.")}
            />
          )}

          {jobs !== null && jobs.length > 0 && (
            <ul style={{ listStyle: "none", padding: 0 }}>
              {jobs.map((job) => (
                <JobRow key={job.id} job={job} onChanged={load} />
              ))}
            </ul>
          )}
        </>
      )}

      {tab === "resources" && <ResourceManagerPanel />}
    </div>
  );
}
