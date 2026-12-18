import { useCallback, useEffect, useState } from "react";
import { AlertTriangle, Copy, RefreshCw } from "lucide-react";
import { findPossibleDuplicates, listImportRuns, listMissingMedia, verifyMediaFiles } from "@/lib/tauri";
import { currentLocale, useI18n } from "@/i18n";
import type { DuplicateGroup, ImportRun, MissingMediaEntry } from "@/types/media";

function formatRunTime(run: ImportRun): string {
  const started = new Date(run.started_at);
  return Number.isNaN(started.getTime()) ? run.started_at : started.toLocaleString(currentLocale());
}

/**
 * Part 6: IMPORT LOG, DUPLICATE DETECTION, and the Verification Scan
 * import mode. Nothing here changes the library on its own, every
 * check is something the user explicitly asked for, and every result
 * is a suggestion to review, never an automatic merge or delete.
 */
export function LibraryHealthPanel() {
  const { t } = useI18n();
  const [runs, setRuns] = useState<ImportRun[]>([]);
  const [duplicates, setDuplicates] = useState<DuplicateGroup[] | null>(null);
  const [missing, setMissing] = useState<MissingMediaEntry[]>([]);
  const [checkingDuplicates, setCheckingDuplicates] = useState(false);
  const [verifying, setVerifying] = useState(false);
  const [verifyMessage, setVerifyMessage] = useState<string | null>(null);

  const refresh = useCallback(() => {
    listImportRuns(10).then((result) => setRuns(result ?? []));
    listMissingMedia().then((result) => setMissing(result ?? []));
  }, []);

  useEffect(() => {
    refresh();
  }, [refresh]);

  async function handleFindDuplicates() {
    setCheckingDuplicates(true);
    const result = await findPossibleDuplicates();
    setCheckingDuplicates(false);
    setDuplicates(result ?? []);
  }

  async function handleVerify() {
    setVerifying(true);
    const result = await verifyMediaFiles();
    setVerifying(false);
    if (result) {
      setVerifyMessage(
        t("Checked {checked} files. {missing} newly missing. {recovered} recovered.", {
          checked: result.checked,
          missing: result.newly_missing_media_ids.length,
          recovered: result.recovered_media_ids.length,
        }),
      );
    }
    refresh();
  }

  return (
    <div className="card" style={{ maxWidth: 640, marginTop: "var(--space-6)", padding: "var(--space-5)" }}>
      <h2 className="view-subheading" style={{ marginBottom: "var(--space-4)" }}>
        {t("Library health")}
      </h2>

      <div className="health-section">
        <div className="health-section-header">
          <span className="view-subheading">{t("Missing files")}</span>
          <button className="btn btn-secondary" onClick={handleVerify} disabled={verifying}>
            <RefreshCw size={13} /> {verifying ? t("Checking...") : t("Verify now")}
          </button>
        </div>
        {verifyMessage && (
          <p className="muted" style={{ marginBottom: "var(--space-2)" }}>
            {verifyMessage}
          </p>
        )}
        {missing.length === 0 ? (
          <p className="muted">{t("Nothing is missing, as of the last check.")}</p>
        ) : (
          <div className="health-missing-list">
            {missing.map((entry) => (
              <div className="health-missing-row" key={entry.id}>
                <div>
                  <div className="health-missing-title">{entry.title}</div>
                  <div className="muted">{entry.absolute_path}</div>
                </div>
                <AlertTriangle size={15} color="var(--color-warning)" />
              </div>
            ))}
          </div>
        )}
      </div>

      <div className="health-section">
        <div className="health-section-header">
          <span className="view-subheading">{t("Possible duplicates")}</span>
          <button className="btn btn-secondary" onClick={handleFindDuplicates} disabled={checkingDuplicates}>
            <Copy size={13} /> {checkingDuplicates ? t("Scanning...") : t("Scan for duplicates")}
          </button>
        </div>
        {duplicates === null ? (
          <p className="muted">{t("Not checked yet this session.")}</p>
        ) : duplicates.length === 0 ? (
          <p className="muted">{t("No likely duplicates found.")}</p>
        ) : (
          duplicates.map((group) => (
            <div className="duplicate-group" key={`${group.sort_title}-${group.media_type}`}>
              <div className="duplicate-group-title">
                {group.items.length === 1
                  ? t("{title} (1 copy)", { title: group.items[0]?.title ?? "" })
                  : t("{title} ({count} copies)", { title: group.items[0]?.title ?? "", count: group.items.length })}
              </div>
              <div className="duplicate-group-items">
                {group.items.map((item) => (
                  <span key={item.id}>
                    {item.title}, {item.release_date ?? t("no date")}
                  </span>
                ))}
              </div>
            </div>
          ))
        )}
      </div>

      <div className="health-section" style={{ marginBottom: 0 }}>
        <span className="view-subheading">{t("Recent imports")}</span>
        {runs.length === 0 ? (
          <p className="muted" style={{ marginTop: "var(--space-2)" }}>
            {t("No imports yet.")}
          </p>
        ) : (
          <div className="health-run-list" style={{ marginTop: "var(--space-2)" }}>
            {runs.map((run) => (
              <div className="health-run-row" key={run.id}>
                <div>
                  <div className="health-run-path">{run.source_path}</div>
                  <div className="muted">{formatRunTime(run)}</div>
                </div>
                <div className="health-run-stats">
                  <span>{t("{count} added", { count: run.added_count })}</span>
                  <span>{t("{count} already known", { count: run.skipped_existing_count })}</span>
                  {run.unknown_count > 0 && (
                    <span>{t("{count} unclassified", { count: run.unknown_count })}</span>
                  )}
                </div>
              </div>
            ))}
          </div>
        )}
      </div>
    </div>
  );
}
