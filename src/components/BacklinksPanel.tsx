import { Link2, Plus, X } from "lucide-react";
import { useCallback, useEffect, useState, type FormEvent } from "react";
import {
  addAlias,
  addRelationship,
  listAliases,
  listBacklinks,
  listRelationships,
  removeAlias,
  removeRelationship,
  resolveLink,
} from "@/lib/tauri";
import { useI18n } from "@/i18n";
import type { GraphEdge, LinkMatch } from "@/types/media";

interface BacklinksPanelProps {
  mediaId: number;
}

const ENTITY_TYPE_LABELS: Record<string, string> = {
  media: "Media",
  person: "Person",
  collection: "Collection",
  note: "Note",
  journal_entry: "Journal entry",
  quote: "Quote",
  favorite_scene: "Favorite scene",
  tag: "Tag",
  genre: "Genre",
  franchise: "Franchise",
  bookmark: "Bookmark",
  snapshot: "Snapshot",
  automation_rule: "Automation rule",
  attachment: "Attachment",
};

/**
 * Part 11: ALIASES, BACKLINKS, CUSTOM RELATIONSHIPS. Everything here
 * reads through `identity/service.py`, the underlying edges (both
 * this media's outgoing wiki-link mentions/custom relationships, and
 * everything that points back at it) already update automatically the
 * moment a note, journal entry, or quote mentioning `[[This Title]]`
 * is saved anywhere in the library; this panel is just where they
 * become visible.
 */
export function BacklinksPanel({ mediaId }: BacklinksPanelProps) {
  const { t } = useI18n();
  const [aliases, setAliases] = useState<string[]>([]);
  const [aliasDraft, setAliasDraft] = useState("");
  const [backlinks, setBacklinks] = useState<GraphEdge[]>([]);
  const [relationships, setRelationships] = useState<GraphEdge[]>([]);
  const [relationTarget, setRelationTarget] = useState("");
  const [relationType, setRelationType] = useState("");
  const [candidates, setCandidates] = useState<LinkMatch[]>([]);
  const [busy, setBusy] = useState(false);

  const refresh = useCallback(() => {
    listAliases("media", mediaId).then((result) => setAliases(result ?? []));
    listBacklinks("media", mediaId).then((result) => setBacklinks(result ?? []));
    listRelationships("media", mediaId).then((result) => setRelationships(result ?? []));
  }, [mediaId]);

  useEffect(() => {
    refresh();
  }, [refresh]);

  async function handleAddAlias(event: FormEvent) {
    event.preventDefault();
    if (!aliasDraft.trim()) return;
    await addAlias("media", mediaId, aliasDraft.trim());
    setAliasDraft("");
    refresh();
  }

  async function handleRemoveAlias(alias: string) {
    await removeAlias("media", mediaId, alias);
    refresh();
  }

  async function handleLookupTarget() {
    if (!relationTarget.trim()) return;
    const result = await resolveLink(relationTarget.trim());
    setCandidates(result?.matches ?? []);
  }

  async function handleAddRelationship(match: LinkMatch) {
    if (!relationType.trim()) return;
    setBusy(true);
    await addRelationship("media", mediaId, match.entity_type, match.entity_id, relationType.trim());
    setBusy(false);
    setRelationTarget("");
    setRelationType("");
    setCandidates([]);
    refresh();
  }

  async function handleRemoveRelationship(edge: GraphEdge) {
    await removeRelationship("media", mediaId, edge.target_type, edge.target_id, edge.relationship_type);
    refresh();
  }

  const customRelationships = relationships.filter((edge) => edge.relationship_type !== "mentions");
  const mentionEdges = relationships.filter((edge) => edge.relationship_type === "mentions");

  return (
    <div className="backlinks-panel">
      <section>
        <h3 className="view-subheading">{t("Aliases")}</h3>
        <p className="import-form-summary">
          {t("Other names this item can be found under. Search and [[wiki links]] understand these too.")}
        </p>
        <div className="chip-row">
          {aliases.length === 0 && <span className="import-form-summary">{t("No aliases yet.")}</span>}
          {aliases.map((alias) => (
            <span className="chip chip-removable" key={alias}>
              {alias}
              <button aria-label={t("Remove alias {alias}", { alias })} onClick={() => handleRemoveAlias(alias)}>
                <X size={11} />
              </button>
            </span>
          ))}
        </div>
        <form className="inline-form" onSubmit={handleAddAlias}>
          <input
            className="input"
            placeholder={t("e.g. LOTR")}
            value={aliasDraft}
            onChange={(event) => setAliasDraft(event.target.value)}
          />
          <button className="btn btn-secondary" type="submit">
            <Plus size={13} /> {t("Add alias")}
          </button>
        </form>
      </section>

      <section>
        <h3 className="view-subheading">{t("Referenced by")}</h3>
        {backlinks.length === 0 && (
          <p className="import-form-summary">
            {t(
              "Nothing links here yet. Mention this item as [[Title]] in a note, journal entry, or quote and it will show up automatically.",
            )}
          </p>
        )}
        <ul className="backlink-list">
          {backlinks.map((edge) => (
            <li key={edge.id}>
              <Link2 size={13} />
              <span className="chip">{t(ENTITY_TYPE_LABELS[edge.source_type] ?? edge.source_type)}</span>
              <span>{edge.source_exists ? edge.source_label ?? t("Untitled") : t("Deleted item")}</span>
              {edge.relationship_type !== "mentions" && <span className="chip">{edge.relationship_type}</span>}
            </li>
          ))}
        </ul>
      </section>

      <section>
        <h3 className="view-subheading">{t("Relationships")}</h3>
        {mentionEdges.length > 0 && (
          <p className="import-form-summary">
            {mentionEdges.length === 1
              ? t("Mentions 1 other item via wiki links. See its notes, journal, or quotes.")
              : t("Mentions {count} other items via wiki links. See its notes, journal, or quotes.", {
                  count: mentionEdges.length,
                })}
          </p>
        )}
        <ul className="backlink-list">
          {customRelationships.map((edge) => (
            <li key={edge.id}>
              <span className="chip">{edge.relationship_type}</span>
              <span>{edge.target_exists ? edge.target_label ?? t("Untitled") : t("Deleted item")}</span>
              <button className="icon-btn" aria-label={t("Remove relationship")} onClick={() => handleRemoveRelationship(edge)}>
                <X size={12} />
              </button>
            </li>
          ))}
        </ul>

        <div className="inline-form">
          <input
            className="input"
            placeholder={t("Search a title, person, or collection...")}
            value={relationTarget}
            onChange={(event) => setRelationTarget(event.target.value)}
            onBlur={handleLookupTarget}
          />
          <input
            className="input"
            placeholder={t("Relationship, e.g. Inspired By")}
            value={relationType}
            onChange={(event) => setRelationType(event.target.value)}
            style={{ maxWidth: 180 }}
          />
        </div>
        {candidates.length > 0 && (
          <ul className="backlink-list">
            {candidates.map((match) => (
              <li key={`${match.entity_type}-${match.entity_id}`}>
                <span className="chip">{t(ENTITY_TYPE_LABELS[match.entity_type] ?? match.entity_type)}</span>
                <span>{match.label ?? t("Untitled")}</span>
                <button className="btn btn-secondary" disabled={busy || !relationType.trim()} onClick={() => handleAddRelationship(match)}>
                  {t("Link")}
                </button>
              </li>
            ))}
          </ul>
        )}
      </section>
    </div>
  );
}
