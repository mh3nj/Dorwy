import { useState, type FormEvent } from "react";
import { Check, Clock, Heart, Pencil, Pin, X } from "lucide-react";
import {
  editNote,
  getNoteRevisions,
  restoreNoteRevision,
  toggleNoteFavorite,
  toggleNotePinned,
} from "@/lib/tauri";
import { useI18n } from "@/i18n";
import { formatDateTime } from "@/lib/format";
import type { Note, NoteRevision } from "@/types/media";

interface NoteThreadProps {
  note: Note;
  allNotes: Note[];
  /** Called after any edit/pin/favorite/restore so the parent can re-fetch
   * the note list (pinning changes thread order, editing changes content). */
  onChanged: () => void;
}

/**
 * Part 7: EDIT HISTORY ("editing a note should never silently
 * overwrite") and PINNED vs. FAVORITE NOTES ("Pinned = Temporary
 * importance. Favorite = Permanent importance", two independent
 * toggles, not one "important" flag).
 */
export function NoteThread({ note, allNotes, onChanged }: NoteThreadProps) {
  const { t } = useI18n();
  const replies = allNotes.filter((candidate) => candidate.parent_note_id === note.id);
  const [editing, setEditing] = useState(false);
  const [draft, setDraft] = useState(note.markdown_content);
  const [showHistory, setShowHistory] = useState(false);
  const [revisions, setRevisions] = useState<NoteRevision[] | null>(null);

  async function handleSaveEdit(event: FormEvent) {
    event.preventDefault();
    const trimmed = draft.trim();
    if (!trimmed) return;
    await editNote(note.id, trimmed);
    setEditing(false);
    onChanged();
  }

  async function handleToggleHistory() {
    if (!showHistory) {
      const result = await getNoteRevisions(note.id);
      setRevisions(result ?? []);
    }
    setShowHistory((prev) => !prev);
  }

  async function handleRestore(revisionId: number) {
    await restoreNoteRevision(note.id, revisionId);
    setShowHistory(false);
    onChanged();
  }

  return (
    <li className="note-item card" style={{ marginLeft: note.depth * 24 }}>
      {editing ? (
        <form onSubmit={handleSaveEdit}>
          <textarea
            className="input"
            rows={3}
            value={draft}
            onChange={(event) => setDraft(event.target.value)}
            autoFocus
          />
          <div className="note-item-actions">
            <button className="icon-btn" type="submit" aria-label={t("Save edit")}>
              <Check size={13} />
            </button>
            <button
              className="icon-btn"
              type="button"
              onClick={() => {
                setEditing(false);
                setDraft(note.markdown_content);
              }}
              aria-label={t("Cancel edit")}
            >
              <X size={13} />
            </button>
          </div>
        </form>
      ) : (
        <>
          <p>{note.markdown_content}</p>
          <div className="note-item-footer">
            <span className="note-item-meta">{formatDateTime(note.created_at)}</span>
            <div className="note-item-actions">
              <button
                className="icon-btn"
                aria-pressed={note.pinned === 1}
                onClick={() => toggleNotePinned(note.id).then(onChanged)}
                aria-label={t("Pin (temporary importance)")}
                title={t("Pin (temporary importance)")}
              >
                <Pin size={13} fill={note.pinned ? "currentColor" : "none"} />
              </button>
              <button
                className="icon-btn"
                aria-pressed={note.favorite === 1}
                onClick={() => toggleNoteFavorite(note.id).then(onChanged)}
                aria-label={t("Favorite (permanent importance)")}
                title={t("Favorite (permanent importance)")}
              >
                <Heart size={13} fill={note.favorite ? "currentColor" : "none"} />
              </button>
              <button className="icon-btn" onClick={() => setEditing(true)} aria-label={t("Edit note")}>
                <Pencil size={13} />
              </button>
              <button className="icon-btn" onClick={handleToggleHistory} aria-label={t("Edit history")}>
                <Clock size={13} />
              </button>
            </div>
          </div>

          {showHistory && revisions && (
            <div className="note-history">
              {revisions.length === 0 ? (
                <p className="muted">{t("No earlier versions.")}</p>
              ) : (
                revisions.map((revision) => (
                  <div className="note-history-row" key={revision.id}>
                    <span className="muted">{formatDateTime(revision.edited_at)}</span>
                    <p>{revision.markdown_content}</p>
                    <button className="btn btn-secondary" onClick={() => handleRestore(revision.id)}>
                      {t("Restore this version")}
                    </button>
                  </div>
                ))
              )}
            </div>
          )}
        </>
      )}

      {replies.length > 0 && (
        <ul className="note-list">
          {replies.map((reply) => (
            <NoteThread key={reply.id} note={reply} allNotes={allNotes} onChanged={onChanged} />
          ))}
        </ul>
      )}
    </li>
  );
}
