import { FolderOpen, Layers } from "lucide-react";
import { useCallback, useEffect, useState } from "react";
import { EmptyState } from "@/components/EmptyState";
import { useI18n } from "@/i18n";
import { LibraryView } from "@/views/LibraryView";
import { createCollection, getCollectionInsights, listCollectionMedia, listCollections } from "@/lib/tauri";
import type { Collection, CollectionInsights } from "@/types/media";

interface CollectionsViewProps {
  selectedCollectionId: number | null;
  onSelectCollection: (collectionId: number | null) => void;
  onSelectMedia: (mediaId: number) => void;
}

function CollectionInsightsPanel({ insights }: { insights: CollectionInsights }) {
  const { t } = useI18n();
  return (
    <div className="card insights-section">
      <ul className="health-run-list">
        <li className="health-run-row">
          <span className="health-run-path">{t("Items")}</span>
          <span className="muted">{insights.media_count}</span>
        </li>
        {insights.average_rating !== null && (
          <li className="health-run-row">
            <span className="health-run-path">{t("Average rating")}</span>
            <span className="muted">{insights.average_rating.toFixed(1)}</span>
          </li>
        )}
        <li className="health-run-row">
          <span className="health-run-path">{t("Favorites")}</span>
          <span className="muted">{insights.favorite_count}</span>
        </li>
        <li className="health-run-row">
          <span className="health-run-path">{t("Completion rate")}</span>
          <span className="muted">{Math.round(insights.completion_rate * 100)}%</span>
        </li>
        {insights.watch_time_hours > 0 && (
          <li className="health-run-row">
            <span className="health-run-path">{t("Watch time")}</span>
            <span className="muted">{insights.watch_time_hours.toFixed(1)}h</span>
          </li>
        )}
        {insights.listening_time_hours > 0 && (
          <li className="health-run-row">
            <span className="health-run-path">{t("Listening time")}</span>
            <span className="muted">{insights.listening_time_hours.toFixed(1)}h</span>
          </li>
        )}
        {insights.learning_time_hours > 0 && (
          <li className="health-run-row">
            <span className="health-run-path">{t("Learning time")}</span>
            <span className="muted">{insights.learning_time_hours.toFixed(1)}h</span>
          </li>
        )}
      </ul>
    </div>
  );
}

/**
 * Collections should feel like folders, but they are virtual. This view
 * lists every top-level collection as a card, and drills into one with
 * a plain `list_collection_media` call plus the shared `LibraryView`
 * grid.
 */
export function CollectionsView({
  selectedCollectionId,
  onSelectCollection,
  onSelectMedia,
}: CollectionsViewProps) {
  const { t } = useI18n();
  const [collections, setCollections] = useState<Collection[] | null>(null);
  const [newName, setNewName] = useState("");
  const [creating, setCreating] = useState(false);
  const [insights, setInsights] = useState<CollectionInsights | null>(null);

  const load = useCallback(async () => {
    const result = await listCollections();
    setCollections(result ?? []);
  }, []);

  useEffect(() => {
    load();
  }, [load]);

  useEffect(() => {
    if (selectedCollectionId === null) {
      setInsights(null);
      return;
    }
    getCollectionInsights(selectedCollectionId).then((result) => setInsights(result));
  }, [selectedCollectionId]);

  const selected = collections?.find((c) => c.id === selectedCollectionId) ?? null;

  if (selectedCollectionId !== null) {
    return (
      <div>
        <button className="btn btn-secondary media-detail-back" onClick={() => onSelectCollection(null)}>
          ← {t("All collections")}
        </button>
        {insights && <CollectionInsightsPanel insights={insights} />}
        <LibraryView
          title={selected?.name ?? t("Collection")}
          loader={() => listCollectionMedia(selectedCollectionId)}
          emptyDescription={t("Add media to this collection from its Collections tab on a media page.")}
          onSelectMedia={onSelectMedia}
        />
      </div>
    );
  }

  const handleCreate = async () => {
    const name = newName.trim();
    if (!name) return;
    setCreating(true);
    const created = await createCollection(name);
    setCreating(false);
    setNewName("");
    if (created) {
      await load();
    }
  };

  return (
    <div>
      <div className="view-header">
        <div>
          <h1 className="view-heading">{t("Collections")}</h1>
          <p className="view-subheading">
            {collections === null
              ? t("Loading...")
              : t("{count} collections", { count: collections.length })}
          </p>
        </div>
      </div>

      <div className="stacked-form stacked-form-inline">
        <input
          className="input"
          placeholder={t("New collection name")}
          value={newName}
          onChange={(event) => setNewName(event.target.value)}
          onKeyDown={(event) => event.key === "Enter" && handleCreate()}
        />
        <button className="btn btn-primary" onClick={handleCreate} disabled={creating || !newName.trim()}>
          {t("Create")}
        </button>
      </div>

      {collections !== null && collections.length === 0 && (
        <EmptyState
          icon={FolderOpen}
          title={t("No collections yet")}
          description={t(
            "Group media any way you like: by franchise, by mood, a rewatch list, whatever makes sense to you.",
          )}
        />
      )}

      {collections !== null && collections.length > 0 && (
        <div className="collections-grid">
          {collections.map((collection) => (
            <button
              key={collection.id}
              className="card collection-card"
              onClick={() => onSelectCollection(collection.id)}
            >
              <div className="collection-card-icon">
                <Layers size={18} />
              </div>
              <p className="collection-card-name">{collection.name}</p>
              <p className="collection-card-meta">
                {t("{count} items", { count: collection.item_count ?? 0 })}
              </p>
            </button>
          ))}
        </div>
      )}
    </div>
  );
}
