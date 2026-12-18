import { useCallback, useEffect, useState, type FormEvent } from "react";
import { Check, Clock, Heart, Pencil, Plus, X } from "lucide-react";
import { addQuote, editQuote, getQuoteRevisions, listQuotes, toggleQuoteFavorite } from "@/lib/tauri";
import { formatDateTime, formatTimestamp } from "@/lib/format";
import { useI18n } from "@/i18n";
import type { Quote, QuoteRevision } from "@/types/media";

interface QuotesPanelProps {
  mediaId: number;
}

/** Part 7: QUOTES, "Quotes deserve their own entity," distinct from Notes. */
export function QuotesPanel({ mediaId }: QuotesPanelProps) {
  const { t } = useI18n();
  const [quotes, setQuotes] = useState<Quote[]>([]);
  const [quoteText, setQuoteText] = useState("");
  const [speaker, setSpeaker] = useState("");
  const [busy, setBusy] = useState(false);

  const refresh = useCallback(() => {
    listQuotes(mediaId).then((result) => setQuotes(result ?? []));
  }, [mediaId]);

  useEffect(() => {
    refresh();
  }, [refresh]);

  async function handleAdd(event: FormEvent) {
    event.preventDefault();
    const trimmed = quoteText.trim();
    if (!trimmed) return;

    setBusy(true);
    await addQuote(mediaId, trimmed, { speaker: speaker.trim() || undefined });
    setBusy(false);
    setQuoteText("");
    setSpeaker("");
    refresh();
  }

  return (
    <div className="quotes-panel">
      <form className="stacked-form" onSubmit={handleAdd}>
        <textarea
          className="input"
          rows={2}
          placeholder={t("A line worth remembering...")}
          value={quoteText}
          onChange={(event) => setQuoteText(event.target.value)}
        />
        <input
          className="input"
          placeholder={t("Speaker (optional)")}
          value={speaker}
          onChange={(event) => setSpeaker(event.target.value)}
        />
        <button className="btn btn-primary" type="submit" disabled={busy || !quoteText.trim()}>
          <Plus size={13} /> {t("Add quote")}
        </button>
      </form>

      {quotes.length === 0 ? (
        <p className="view-subheading">{t("No quotes saved yet.")}</p>
      ) : (
        <ul className="note-list">
          {quotes.map((quote) => (
            <QuoteCard key={quote.id} quote={quote} onChanged={refresh} />
          ))}
        </ul>
      )}
    </div>
  );
}

function QuoteCard({ quote, onChanged }: { quote: Quote; onChanged: () => void }) {
  const { t } = useI18n();
  const [editing, setEditing] = useState(false);
  const [draft, setDraft] = useState(quote.quote_text);
  const [showHistory, setShowHistory] = useState(false);
  const [revisions, setRevisions] = useState<QuoteRevision[] | null>(null);

  async function handleSave(event: FormEvent) {
    event.preventDefault();
    const trimmed = draft.trim();
    if (!trimmed) return;
    await editQuote(quote.id, trimmed);
    setEditing(false);
    onChanged();
  }

  async function handleToggleHistory() {
    if (!showHistory) {
      const result = await getQuoteRevisions(quote.id);
      setRevisions(result ?? []);
    }
    setShowHistory((prev) => !prev);
  }

  return (
    <li className="note-item card">
      {editing ? (
        <form onSubmit={handleSave}>
          <textarea className="input" rows={2} value={draft} onChange={(event) => setDraft(event.target.value)} autoFocus />
          <div className="note-item-actions">
            <button className="icon-btn" type="submit" aria-label={t("Save")}>
              <Check size={13} />
            </button>
            <button
              className="icon-btn"
              type="button"
              onClick={() => {
                setEditing(false);
                setDraft(quote.quote_text);
              }}
              aria-label={t("Cancel")}
            >
              <X size={13} />
            </button>
          </div>
        </form>
      ) : (
        <blockquote className="quote-text">"{quote.quote_text}"</blockquote>
      )}

      <div className="note-item-footer">
        <span className="note-item-meta">
          {quote.speaker && <>{quote.speaker} · </>}
          {quote.timestamp_seconds != null && formatTimestamp(quote.timestamp_seconds)}
        </span>
        {!editing && (
          <div className="note-item-actions">
            <button
              className="icon-btn"
              aria-pressed={quote.favorite === 1}
              onClick={() => toggleQuoteFavorite(quote.id).then(onChanged)}
              aria-label={t("Favorite")}
            >
              <Heart size={13} fill={quote.favorite ? "currentColor" : "none"} />
            </button>
            <button className="icon-btn" onClick={() => setEditing(true)} aria-label={t("Edit")}>
              <Pencil size={13} />
            </button>
            <button className="icon-btn" onClick={handleToggleHistory} aria-label={t("Edit history")}>
              <Clock size={13} />
            </button>
          </div>
        )}
      </div>

      {quote.personal_thoughts && <p className="muted">{quote.personal_thoughts}</p>}

      {showHistory && revisions && (
        <div className="note-history">
          {revisions.length === 0 ? (
            <p className="muted">{t("No earlier versions.")}</p>
          ) : (
            revisions.map((revision) => (
              <div className="note-history-row" key={revision.id}>
                <span className="muted">{formatDateTime(revision.edited_at)}</span>
                <p>"{revision.quote_text}"</p>
              </div>
            ))
          )}
        </div>
      )}
    </li>
  );
}
