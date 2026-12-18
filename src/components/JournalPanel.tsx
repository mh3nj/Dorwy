import { useCallback, useEffect, useState, type FormEvent } from "react";
import { Check, Clock, Pencil, Plus, X } from "lucide-react";
import {
  addJournalEntry,
  editJournalEntry,
  getJournalEntryRevisions,
  listJournalEntries,
  listTagsForJournalEntry,
  tagJournalEntry,
} from "@/lib/tauri";
import { useI18n } from "@/i18n";
import { formatDateTime } from "@/lib/format";
import type { JournalEntry, JournalEntryRevision, JournalEntryType, Tag } from "@/types/media";

interface JournalPanelProps {
  mediaId: number;
}

const TYPE_LABEL: Record<JournalEntryType, string> = {
  journal: "Journal",
  memory: "Memory",
};

/**
 * Part 7: JOURNAL MODE ("one of Dorwy's signature features... entries
 * are NOT tied to timestamps") and MEMORIES. The two share this one
 * panel, same backend table, same shape, only the label differs, * with a type toggle on the composer instead of two separate forms.
 */
export function JournalPanel({ mediaId }: JournalPanelProps) {
  const { t } = useI18n();
  const [entries, setEntries] = useState<JournalEntry[]>([]);
  const [entryType, setEntryType] = useState<JournalEntryType>("journal");
  const [content, setContent] = useState("");
  const [title, setTitle] = useState("");
  const [mood, setMood] = useState("");
  const [busy, setBusy] = useState(false);

  const refresh = useCallback(() => {
    listJournalEntries(mediaId).then((result) => setEntries(result ?? []));
  }, [mediaId]);

  useEffect(() => {
    refresh();
  }, [refresh]);

  async function handleAdd(event: FormEvent) {
    event.preventDefault();
    const trimmed = content.trim();
    if (!trimmed) return;

    setBusy(true);
    await addJournalEntry(mediaId, trimmed, {
      entryType,
      title: title.trim() || undefined,
      mood: mood.trim() || undefined,
    });
    setBusy(false);
    setContent("");
    setTitle("");
    setMood("");
    refresh();
  }

  return (
    <div className="journal-panel">
      <form className="stacked-form" onSubmit={handleAdd}>
        <div className="journal-type-toggle" role="group" aria-label={t("Entry type")}>
          {(Object.keys(TYPE_LABEL) as JournalEntryType[]).map((type) => (
            <button
              key={type}
              type="button"
              className="chip"
              aria-pressed={entryType === type}
              data-active={entryType === type}
              onClick={() => setEntryType(type)}
            >
              {t(TYPE_LABEL[type])}
            </button>
          ))}
        </div>
        <input
          className="input"
          placeholder={t("Title (optional)")}
          value={title}
          onChange={(event) => setTitle(event.target.value)}
        />
        <textarea
          className="input"
          rows={4}
          placeholder={
            entryType === "journal"
              ? t("What's on your mind about this?")
              : t("What life moment does this connect to?")
          }
          value={content}
          onChange={(event) => setContent(event.target.value)}
        />
        <input
          className="input"
          placeholder={t("Mood (optional)")}
          value={mood}
          onChange={(event) => setMood(event.target.value)}
        />
        <button className="btn btn-primary" type="submit" disabled={busy || !content.trim()}>
          <Plus size={13} /> {entryType === "journal" ? t("Add journal entry") : t("Add memory")}
        </button>
      </form>

      {entries.length === 0 ? (
        <p className="view-subheading">{t("No journal entries or memories yet.")}</p>
      ) : (
        <ul className="note-list">
          {entries.map((entry) => (
            <JournalEntryCard key={entry.id} entry={entry} onChanged={refresh} />
          ))}
        </ul>
      )}
    </div>
  );
}

function JournalEntryCard({ entry, onChanged }: { entry: JournalEntry; onChanged: () => void }) {
  const { t } = useI18n();
  const [editing, setEditing] = useState(false);
  const [draft, setDraft] = useState(entry.content);
  const [showHistory, setShowHistory] = useState(false);
  const [revisions, setRevisions] = useState<JournalEntryRevision[] | null>(null);
  const [tags, setTags] = useState<Tag[] | null>(null);
  const [tagDraft, setTagDraft] = useState("");

  useEffect(() => {
    listTagsForJournalEntry(entry.id).then((result) => setTags(result ?? []));
  }, [entry.id]);

  async function handleSave(event: FormEvent) {
    event.preventDefault();
    const trimmed = draft.trim();
    if (!trimmed) return;
    await editJournalEntry(entry.id, trimmed);
    setEditing(false);
    onChanged();
  }

  async function handleToggleHistory() {
    if (!showHistory) {
      const result = await getJournalEntryRevisions(entry.id);
      setRevisions(result ?? []);
    }
    setShowHistory((prev) => !prev);
  }

  async function handleAddTag(event: FormEvent) {
    event.preventDefault();
    const trimmed = tagDraft.trim();
    if (!trimmed) return;
    await tagJournalEntry(entry.id, trimmed);
    setTagDraft("");
    listTagsForJournalEntry(entry.id).then((result) => setTags(result ?? []));
  }

  return (
    <li className="note-item card">
      <div className="note-item-footer">
        <span className="chip" data-active>
          {t(TYPE_LABEL[entry.entry_type])}
        </span>
        {entry.mood && <span className="chip">{entry.mood}</span>}
      </div>
      {entry.title && <p style={{ fontWeight: "var(--weight-medium)" }}>{entry.title}</p>}

      {editing ? (
        <form onSubmit={handleSave}>
          <textarea className="input" rows={4} value={draft} onChange={(event) => setDraft(event.target.value)} autoFocus />
          <div className="note-item-actions">
            <button className="icon-btn" type="submit" aria-label={t("Save")}>
              <Check size={13} />
            </button>
            <button
              className="icon-btn"
              type="button"
              onClick={() => {
                setEditing(false);
                setDraft(entry.content);
              }}
              aria-label={t("Cancel")}
            >
              <X size={13} />
            </button>
          </div>
        </form>
      ) : (
        <p>{entry.content}</p>
      )}

      <div className="note-item-footer">
        <span className="note-item-meta">{formatDateTime(entry.created_at)}</span>
        {!editing && (
          <div className="note-item-actions">
            <button className="icon-btn" onClick={() => setEditing(true)} aria-label={t("Edit")}>
              <Pencil size={13} />
            </button>
            <button className="icon-btn" onClick={handleToggleHistory} aria-label={t("Edit history")}>
              <Clock size={13} />
            </button>
          </div>
        )}
      </div>

      {showHistory && revisions && (
        <div className="note-history">
          {revisions.length === 0 ? (
            <p className="muted">{t("No earlier versions.")}</p>
          ) : (
            revisions.map((revision) => (
              <div className="note-history-row" key={revision.id}>
                <span className="muted">{formatDateTime(revision.edited_at)}</span>
                <p>{revision.content}</p>
              </div>
            ))
          )}
        </div>
      )}

      {tags && tags.length > 0 && (
        <div className="journal-tags">
          {tags.map((tag) => (
            <span className="chip" key={tag.id}>
              {tag.name}
            </span>
          ))}
        </div>
      )}
      <form className="journal-tag-form" onSubmit={handleAddTag}>
        <input
          className="input"
          placeholder={t("Add a tag")}
          value={tagDraft}
          onChange={(event) => setTagDraft(event.target.value)}
        />
      </form>
    </li>
  );
}
