import { useCallback, useEffect, useState, type FormEvent } from "react";
import { Check, FileSearch, Globe, Lock, Pencil, Unlock, X } from "lucide-react";
import { enrichMediaMetadata, getFieldStates, lockField, setFieldFromUser, unlockField } from "@/lib/tauri";
import { useI18n } from "@/i18n";
import type { EditableField, FieldStates, MediaItem } from "@/types/media";

interface MetadataPanelProps {
  media: MediaItem;
  /** Called after any field is edited, so the parent can re-fetch `media`
   * (title/description/etc. shown elsewhere on the page may have changed). */
  onFieldUpdated: () => void;
}

const FIELD_LABELS: Record<EditableField, string> = {
  title: "Title",
  original_title: "Original Title",
  sort_title: "Sort Title",
  description: "Description",
  release_date: "Release Date",
  runtime_seconds: "Runtime (seconds)",
  language: "Language",
  country: "Country",
  poster_path: "Poster Path",
  backdrop_path: "Backdrop Path",
};

// Poster/backdrop paths are managed through ArtworkPanel (pick a file,
// don't hand-type a path), so they're left out of this plain field list.
const VISIBLE_FIELDS: EditableField[] = [
  "title",
  "original_title",
  "description",
  "release_date",
  "runtime_seconds",
  "language",
  "country",
];

const CONFIDENCE_LABEL: Record<string, string> = {
  verified: "Verified",
  imported: "Imported",
  guessed: "Guessed",
  missing: "Missing",
};

/**
 * Part 6: METADATA CONFIDENCE SYSTEM, FIELD OWNERSHIP, LOCKED FIELDS.
 * Every field the importer can guess at is shown here with how sure
 * Dorwy actually is about it, and a lock so a rescan can never
 * quietly change something once you've confirmed or corrected it.
 */
export function MetadataPanel({ media, onFieldUpdated }: MetadataPanelProps) {
  const { t } = useI18n();
  const [states, setStates] = useState<FieldStates | null>(null);
  const [editingField, setEditingField] = useState<EditableField | null>(null);
  const [draft, setDraft] = useState("");
  const [busy, setBusy] = useState(false);
  const [enriching, setEnriching] = useState<"local" | "public_archive" | null>(null);
  const [enrichFeedback, setEnrichFeedback] = useState<string | null>(null);

  const refresh = useCallback(() => {
    getFieldStates(media.id).then((result) => setStates(result));
  }, [media.id]);

  useEffect(() => {
    refresh();
  }, [refresh]);

  function startEdit(field: EditableField) {
    const current = (media as unknown as Record<string, unknown>)[field];
    setEditingField(field);
    setDraft(current == null ? "" : String(current));
  }

  async function saveEdit(event: FormEvent, field: EditableField) {
    event.preventDefault();
    const trimmed = draft.trim();

    let value: string | number | null = trimmed === "" ? null : trimmed;
    if (field === "runtime_seconds" && trimmed !== "") {
      const parsed = Number(trimmed);
      if (Number.isNaN(parsed)) return; // leave the field alone rather than saving garbage
      value = parsed;
    }

    setBusy(true);
    await setFieldFromUser(media.id, field, value);
    setBusy(false);
    setEditingField(null);
    refresh();
    onFieldUpdated();
  }

  async function toggleLock(field: EditableField, locked: boolean) {
    if (locked) await unlockField(media.id, field);
    else await lockField(media.id, field);
    refresh();
  }

  async function runEnrichment(source: "local" | "public_archive") {
    setEnriching(source);
    setEnrichFeedback(null);
    try {
      const report = await enrichMediaMetadata(media.id, source);
      if (!report) {
        setEnrichFeedback(t("Enrichment could not run for this item."));
      } else {
        const addedTotal =
          report.updated_fields.length +
          report.added_genres.length +
          report.added_tags.length +
          report.added_people.length;
        if (addedTotal === 0 && report.skipped_locked_fields.length > 0) {
          setEnrichFeedback(
            t("All matching fields are locked ({count} skipped).", { count: report.skipped_locked_fields.length }),
          );
        } else if (addedTotal === 0) {
          setEnrichFeedback(
            source === "public_archive"
              ? t("No new public archive details matched offline/local state.")
              : t("No sidecar .nfo or audio tag updates found."),
          );
        } else {
          setEnrichFeedback(
            t("Updated {fields} fields and {extras} tags/credits.", {
              fields: report.updated_fields.length,
              extras: report.added_genres.length + report.added_tags.length + report.added_people.length,
            }),
          );
        }
        refresh();
        onFieldUpdated();
      }
    } finally {
      setEnriching(null);
    }
  }

  if (!states) return <p className="muted">{t("Loading metadata...")}</p>;

  return (
    <div className="metadata-panel">
      <p className="metadata-panel-intro">
        {t(
          "Everything here is a guess until you confirm it. Once you lock a field, a rescan will not change it again. Editing always works, locked or not.",
        )}
      </p>

      <div className="metadata-enrichment-bar">
        <div className="metadata-enrichment-actions">
          <button
            type="button"
            className="btn btn-secondary"
            disabled={enriching !== null}
            onClick={() => runEnrichment("local")}
          >
            <FileSearch size={14} />
            {enriching === "local" ? t("Scanning sidecars…") : t("Enrich from .nfo / tags")}
          </button>
          <button
            type="button"
            className="btn btn-secondary"
            disabled={enriching !== null}
            onClick={() => runEnrichment("public_archive")}
          >
            <Globe size={14} />
            {enriching === "public_archive" ? t("Looking up archive…") : t("Lookup public archive")}
          </button>
        </div>
        {enrichFeedback && <span className="settings-flash-inline">{enrichFeedback}</span>}
      </div>

      <div className="metadata-field-list">
        {VISIBLE_FIELDS.map((field) => {
          const state = states[field];
          const value = (media as unknown as Record<string, unknown>)[field];
          const isEditing = editingField === field;
          const fieldLabel = t(FIELD_LABELS[field]);

          return (
            <div className="metadata-field-row" key={field}>
              <div className="metadata-field-label">
                <span>{fieldLabel}</span>
                <span className={`confidence-badge confidence-${state.confidence}`}>
                  {t(CONFIDENCE_LABEL[state.confidence])}
                </span>
              </div>

              {isEditing ? (
                <form className="metadata-field-edit" onSubmit={(event) => saveEdit(event, field)}>
                  <input
                    className="input"
                    value={draft}
                    onChange={(event) => setDraft(event.target.value)}
                    autoFocus
                  />
                  <button className="icon-btn" type="submit" disabled={busy} aria-label={t("Save")}>
                    <Check size={14} />
                  </button>
                  <button
                    className="icon-btn"
                    type="button"
                    onClick={() => setEditingField(null)}
                    aria-label={t("Cancel")}
                  >
                    <X size={14} />
                  </button>
                </form>
              ) : (
                <div className="metadata-field-value">
                  <span>
                    {value == null || value === "" ? (
                      <em className="muted">{t("Not set")}</em>
                    ) : (
                      String(value)
                    )}
                  </span>
                  <button
                    className="icon-btn"
                    onClick={() => startEdit(field)}
                    aria-label={t("Edit {field}", { field: fieldLabel })}
                  >
                    <Pencil size={13} />
                  </button>
                  <button
                    className="icon-btn"
                    aria-pressed={state.locked}
                    onClick={() => toggleLock(field, state.locked)}
                    aria-label={
                      state.locked
                        ? t("Unlock {field}", { field: fieldLabel })
                        : t("Lock {field}", { field: fieldLabel })
                    }
                  >
                    {state.locked ? <Lock size={13} /> : <Unlock size={13} />}
                  </button>
                </div>
              )}
            </div>
          );
        })}
      </div>
    </div>
  );
}
