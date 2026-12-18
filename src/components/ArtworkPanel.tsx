import { Star, Trash2, ImagePlus } from "lucide-react";
import { useCallback, useEffect, useRef, useState, type FormEvent } from "react";
import { addArtwork, listArtwork, removeArtwork, setFavoriteArtwork } from "@/lib/tauri";
import { localImageSrc } from "@/lib/assets";
import { useI18n } from "@/i18n";
import type { ArtworkItem, ArtworkType } from "@/types/media";

interface ArtworkPanelProps {
  mediaId: number;
  artworkType: ArtworkType;
  label: string;
  /** Called after the active image changes, so the parent can re-fetch
   * `media` (poster_path/backdrop_path is a cached pointer that just moved). */
  onFavoriteChanged?: () => void;
}

/**
 * Part 6: ARTWORK ENGINE + MULTIPLE ARTWORKS, several images per slot,
 * one marked as the active ("favorite") one.
 */
export function ArtworkPanel({ mediaId, artworkType, label, onFavoriteChanged }: ArtworkPanelProps) {
  const { t } = useI18n();
  const slotLabel = t(label);
  const [items, setItems] = useState<ArtworkItem[]>([]);
  const [pathDraft, setPathDraft] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [dropActive] = useState(false);
  const panelRef = useRef<HTMLDivElement | null>(null);

  const refresh = useCallback(() => {
    listArtwork(mediaId, artworkType).then((result) => setItems(result ?? []));
  }, [mediaId, artworkType]);

  useEffect(() => {
    refresh();
  }, [refresh]);

  async function addByPath(path: string): Promise<boolean> {
    const result = await addArtwork(mediaId, artworkType, path);
    return result !== null && result !== undefined;
  }

  async function handleAdd(event: FormEvent) {
    event.preventDefault();
    const path = pathDraft.trim();
    if (!path) return;

    setBusy(true);
    setError(null);
    const ok = await addByPath(path).catch(() => false);
    setBusy(false);

    if (ok) {
      setPathDraft("");
      refresh();
      onFavoriteChanged?.();
    } else {
      setError(t("Couldn't add that image. Check the path and try again."));
    }
  }

  async function handleFavorite(artworkId: number) {
    await setFavoriteArtwork(mediaId, artworkId);
    refresh();
    onFavoriteChanged?.();
  }

  async function handleRemove(artworkId: number) {
    await removeArtwork(artworkId);
    refresh();
    onFavoriteChanged?.();
  }

  return (
    <div
      className="artwork-panel"
      ref={panelRef}
      data-drop-active={dropActive}
      style={
        dropActive
          ? { outline: "2px dashed var(--color-accent)", outlineOffset: 4, borderRadius: "var(--radius-md)" }
          : undefined
      }
    >
      <h3 className="view-subheading">
        {slotLabel}
        <span className="muted" style={{ fontWeight: "normal", fontSize: "var(--text-xs)", marginLeft: 8 }}>
          <ImagePlus size={12} style={{ verticalAlign: "-2px", marginRight: 3 }} />
          {t("drag and drop an image here")}
        </span>
      </h3>
      <div className="artwork-grid">
        {items.map((item) => (
          <div className="artwork-thumb" key={item.id} data-favorite={item.is_favorite === 1}>
            <img src={localImageSrc(item.path)} alt="" />
            <div className="artwork-thumb-actions">
              <button
                className="icon-btn"
                aria-pressed={item.is_favorite === 1}
                onClick={() => handleFavorite(item.id)}
                aria-label={t("Set as active")}
                title={t("Set as active")}
              >
                <Star size={13} fill={item.is_favorite === 1 ? "currentColor" : "none"} />
              </button>
              <button
                className="icon-btn"
                onClick={() => handleRemove(item.id)}
                aria-label={t("Remove")}
                title={t("Remove")}
              >
                <Trash2 size={13} />
              </button>
            </div>
          </div>
        ))}
        {items.length === 0 && (
          <p className="muted">{t("No {label} yet, drop an image above.", { label: slotLabel.toLowerCase() })}</p>
        )}
      </div>

      <form className="artwork-add-form" onSubmit={handleAdd}>
        <input
          className="input"
          placeholder={`/absolute/path/to/a/${artworkType}.jpg`}
          value={pathDraft}
          onChange={(event) => setPathDraft(event.target.value)}
        />
        <button className="btn btn-secondary" type="submit" disabled={busy || !pathDraft.trim()}>
          {busy ? t("Adding...") : t("Add")}
        </button>
      </form>
      {error && <p className="metadata-panel-error">{error}</p>}
    </div>
  );
}
