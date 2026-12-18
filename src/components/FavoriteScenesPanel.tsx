import { useCallback, useEffect, useState, type FormEvent } from "react";
import { Star, Trash2 } from "lucide-react";
import { addFavoriteScene, listFavoriteScenes, removeFavoriteScene } from "@/lib/tauri";
import { formatTimestamp } from "@/lib/format";
import { useI18n } from "@/i18n";
import type { FavoriteScene } from "@/types/media";

interface FavoriteScenesPanelProps {
  mediaId: number;
}

/**
 * Part 7: FAVORITE SCENES, "not bookmarks... they represent memorable
 * moments." Embedded in the Gallery tab rather than given a top-level
 * tab of its own: Part 4's tab list doesn't name one, and a scene is
 * visually close enough to a gallery item (moment + note) that a
 * dedicated tab would mostly duplicate this layout.
 */
export function FavoriteScenesPanel({ mediaId }: FavoriteScenesPanelProps) {
  const { t } = useI18n();
  const [scenes, setScenes] = useState<FavoriteScene[]>([]);
  const [sceneName, setSceneName] = useState("");
  const [reason, setReason] = useState("");
  const [busy, setBusy] = useState(false);

  const refresh = useCallback(() => {
    listFavoriteScenes(mediaId).then((result) => setScenes(result ?? []));
  }, [mediaId]);

  useEffect(() => {
    refresh();
  }, [refresh]);

  async function handleAdd(event: FormEvent) {
    event.preventDefault();
    if (!sceneName.trim()) return;
    setBusy(true);
    await addFavoriteScene(mediaId, { sceneName: sceneName.trim(), reason: reason.trim() || undefined });
    setBusy(false);
    setSceneName("");
    setReason("");
    refresh();
  }

  async function handleRemove(id: number) {
    await removeFavoriteScene(id);
    refresh();
  }

  return (
    <div className="favorite-scenes-panel">
      <h3 className="view-subheading">{t("Favorite scenes")}</h3>
      {scenes.length === 0 ? (
        <p className="muted">{t("No favorite scenes yet.")}</p>
      ) : (
        <ul className="note-list">
          {scenes.map((scene) => (
            <li className="note-item card" key={scene.id}>
              <div className="note-item-footer">
                <span style={{ fontWeight: "var(--weight-medium)" }}>
                  <Star size={13} style={{ verticalAlign: "-2px", marginRight: 4 }} />
                  {scene.scene_name || t("Untitled scene")}
                </span>
                <button className="icon-btn" onClick={() => handleRemove(scene.id)} aria-label={t("Remove")}>
                  <Trash2 size={13} />
                </button>
              </div>
              {scene.timestamp_seconds != null && (
                <span className="note-item-meta">{formatTimestamp(scene.timestamp_seconds)}</span>
              )}
              {scene.reason && <p>{scene.reason}</p>}
              {scene.personal_notes && <p className="muted">{scene.personal_notes}</p>}
            </li>
          ))}
        </ul>
      )}

      <form className="artwork-add-form" onSubmit={handleAdd}>
        <input
          className="input"
          placeholder={t("Scene name")}
          value={sceneName}
          onChange={(event) => setSceneName(event.target.value)}
        />
        <input
          className="input"
          placeholder={t("Why it stuck with you (optional)")}
          value={reason}
          onChange={(event) => setReason(event.target.value)}
        />
        <button className="btn btn-secondary" type="submit" disabled={busy || !sceneName.trim()}>
          {busy ? t("Adding...") : t("Add scene")}
        </button>
      </form>
    </div>
  );
}
