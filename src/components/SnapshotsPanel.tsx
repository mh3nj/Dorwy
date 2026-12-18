import { useCallback, useEffect, useState, type FormEvent } from "react";
import { Camera, GitCompare } from "lucide-react";
import { compareSnapshots, createSnapshot, listSnapshots } from "@/lib/tauri";
import { useI18n } from "@/i18n";
import { formatDate, formatDateTime } from "@/lib/format";
import type { SnapshotDiff, SnapshotSummary } from "@/types/media";

interface SnapshotsPanelProps {
  mediaId: number;
}

const TYPE_LABEL: Record<string, string> = { manual: "Manual", automatic: "Automatic" };

const TRIGGER_LABEL: Record<string, string> = {
  completed: "Completed",
  major_rating_change: "Major rating change",
  finished_series: "Finished series",
  finished_course: "Finished course",
  library_migration: "Library migration",
};

function diffRow(label: string, value: { before: unknown; after: unknown } | null) {
  if (!value) return null;
  return (
    <div className="snapshot-diff-row" key={label}>
      <span className="muted">{label}</span>
      <span>
        {String(value.before ?? "-")} <span className="muted">→</span> {String(value.after ?? "-")}
      </span>
    </div>
  );
}

function diffSetRow(label: string, value: { added: string[]; removed: string[] } | undefined) {
  if (!value || (value.added.length === 0 && value.removed.length === 0)) return null;
  return (
    <div className="snapshot-diff-row" key={label}>
      <span className="muted">{label}</span>
      <span>
        {value.added.map((name) => (
          <span key={`added-${name}`} className="chip snapshot-diff-added">
            +{name}
          </span>
        ))}
        {value.removed.map((name) => (
          <span key={`removed-${name}`} className="chip snapshot-diff-removed">
            −{name}
          </span>
        ))}
      </span>
    </div>
  );
}

/** Part 8: SNAPSHOTS, "Snapshots preserve the complete state of a media
 * page... Snapshots never replace history. Snapshots simply preserve
 * milestones." Automatic snapshots (completing an item, a big rating
 * swing) show up in this same list without any extra action. */
export function SnapshotsPanel({ mediaId }: SnapshotsPanelProps) {
  const { t } = useI18n();
  const [snapshots, setSnapshots] = useState<SnapshotSummary[]>([]);
  const [label, setLabel] = useState("");
  const [busy, setBusy] = useState(false);
  const [selected, setSelected] = useState<number[]>([]);
  const [diff, setDiff] = useState<SnapshotDiff | null>(null);
  const [comparing, setComparing] = useState(false);

  const refresh = useCallback(() => {
    listSnapshots(mediaId).then((result) => setSnapshots(result ?? []));
  }, [mediaId]);

  useEffect(() => {
    refresh();
  }, [refresh]);

  async function handleCreate(event: FormEvent) {
    event.preventDefault();
    setBusy(true);
    await createSnapshot(mediaId, { label: label.trim() || undefined });
    setBusy(false);
    setLabel("");
    refresh();
  }

  function toggleSelected(id: number) {
    setDiff(null);
    setSelected((current) => {
      if (current.includes(id)) return current.filter((existing) => existing !== id);
      if (current.length >= 2) return [current[1], id];
      return [...current, id];
    });
  }

  async function handleCompare() {
    if (selected.length !== 2) return;
    setComparing(true);
    const [a, b] = [...selected].sort((x, y) => x - y);
    const result = await compareSnapshots(a, b);
    setDiff(result ?? null);
    setComparing(false);
  }

  return (
    <div className="snapshots-panel">
      <form className="stacked-form stacked-form-inline" onSubmit={handleCreate}>
        <input
          className="input"
          placeholder={t("Label this snapshot (optional)")}
          value={label}
          onChange={(event) => setLabel(event.target.value)}
        />
        <button className="btn btn-primary" type="submit" disabled={busy}>
          <Camera size={13} /> {t("Save snapshot")}
        </button>
      </form>

      {snapshots.length === 0 ? (
        <p className="view-subheading">
          {t(
            "No snapshots yet. Save one any time. Completing this item or making a big rating change also captures one automatically.",
          )}
        </p>
      ) : (
        <>
          <p className="view-subheading">
            {selected.length === 2
              ? t("Two selected, compare them below.")
              : t("Pick two snapshots to compare what changed between them.")}
          </p>
          <ul className="note-list">
            {snapshots.map((snapshot) => (
              <li key={snapshot.id}>
                <button
                  className="snapshot-row card"
                  data-selected={selected.includes(snapshot.id)}
                  onClick={() => toggleSelected(snapshot.id)}
                >
                  <span className="snapshot-row-main">
                    <span className="chip">
                      {t(TYPE_LABEL[snapshot.snapshot_type] ?? snapshot.snapshot_type)}
                    </span>
                    <span>
                      {snapshot.label ||
                        (snapshot.trigger && TRIGGER_LABEL[snapshot.trigger]
                          ? t(TRIGGER_LABEL[snapshot.trigger])
                          : t("Snapshot"))}
                    </span>
                  </span>
                  <span className="muted">{formatDateTime(snapshot.created_at)}</span>
                </button>
              </li>
            ))}
          </ul>

          {selected.length === 2 && (
            <button className="btn btn-secondary" onClick={handleCompare} disabled={comparing}>
              <GitCompare size={13} /> {t("Compare selected")}
            </button>
          )}

          {diff && (
            <div className="snapshot-diff card">
              <h3 className="view-subheading">
                {formatDate(diff.from.created_at)} → {formatDate(diff.to.created_at)}
              </h3>
              {diffRow(t("Rating"), diff.rating_overall)}
              {diffSetRow(t("Tags"), diff.tags)}
              {diffSetRow(t("Collections"), diff.collections)}
              {diffSetRow(t("Genres"), diff.genres)}
              {diffSetRow(t("People"), diff.people)}
              {diffRow(t("Notes"), diff.note_count)}
              {diffRow(t("Journal entries"), diff.journal_entry_count)}
              {diffRow(t("Bookmarks"), diff.bookmark_count)}
              {diffRow(t("Timeline events"), diff.timeline_event_count)}
              {!diff.rating_overall &&
                !diff.tags.added.length &&
                !diff.tags.removed.length &&
                !diff.note_count &&
                !diff.journal_entry_count &&
                !diff.bookmark_count && <p className="muted">{t("Nothing changed between these two.")}</p>}
            </div>
          )}
        </>
      )}
    </div>
  );
}
