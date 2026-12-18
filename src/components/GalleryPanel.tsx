import { useCallback, useEffect, useState, type FormEvent } from "react";
import { Trash2 } from "lucide-react";
import { addGalleryImage, listGallery, removeGalleryImage } from "@/lib/tauri";
import { localImageSrc } from "@/lib/assets";
import { useI18n } from "@/i18n";
import type { GalleryImage } from "@/types/media";

interface GalleryPanelProps {
  mediaId: number;
}

/**
 * Part 6: GALLERY, screenshots, favorite scenes, and any other images
 * the user collects for a media item, distinct from the single
 * poster/backdrop slot managed by ArtworkPanel.
 */
export function GalleryPanel({ mediaId }: GalleryPanelProps) {
  const { t } = useI18n();
  const [images, setImages] = useState<GalleryImage[]>([]);
  const [pathDraft, setPathDraft] = useState("");
  const [captionDraft, setCaptionDraft] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const refresh = useCallback(() => {
    listGallery(mediaId).then((result) => setImages(result ?? []));
  }, [mediaId]);

  useEffect(() => {
    refresh();
  }, [refresh]);

  async function handleAdd(event: FormEvent) {
    event.preventDefault();
    const path = pathDraft.trim();
    if (!path) return;

    setBusy(true);
    setError(null);
    const result = await addGalleryImage(mediaId, path, captionDraft.trim() || undefined);
    setBusy(false);

    if (result) {
      setPathDraft("");
      setCaptionDraft("");
      refresh();
    } else {
      setError(t("Couldn't add that image. Check the path and try again."));
    }
  }

  async function handleRemove(id: number) {
    await removeGalleryImage(id);
    refresh();
  }

  return (
    <div className="gallery-panel">
      <div className="gallery-grid">
        {images.map((image) => (
          <figure className="gallery-item" key={image.id}>
            <img src={localImageSrc(image.path)} alt={image.caption ?? ""} />
            {image.caption && <figcaption>{image.caption}</figcaption>}
            <button
              className="icon-btn gallery-item-remove"
              onClick={() => handleRemove(image.id)}
              aria-label={t("Remove image")}
              title={t("Remove image")}
            >
              <Trash2 size={13} />
            </button>
          </figure>
        ))}
        {images.length === 0 && <p className="muted">{t("No gallery images yet.")}</p>}
      </div>

      <form className="artwork-add-form" onSubmit={handleAdd}>
        <input
          className="input"
          placeholder={t("/absolute/path/to/an/image.jpg")}
          dir="ltr"
          value={pathDraft}
          onChange={(event) => setPathDraft(event.target.value)}
        />
        <input
          className="input"
          placeholder={t("Caption (optional)")}
          value={captionDraft}
          onChange={(event) => setCaptionDraft(event.target.value)}
        />
        <button className="btn btn-secondary" type="submit" disabled={busy || !pathDraft.trim()}>
          {busy ? t("Adding...") : t("Add image")}
        </button>
      </form>
      {error && <p className="metadata-panel-error">{error}</p>}
    </div>
  );
}
