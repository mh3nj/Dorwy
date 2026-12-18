import { CheckCircle2, Circle, Heart, Pin, Play } from "lucide-react";
import { memo, useEffect, useState } from "react";
import { formatYear, initials, mediaTypeLabel } from "@/lib/format";
import { localImageSrc } from "@/lib/assets";
import { useThumbnailSrc } from "@/lib/thumbnails";
import { usePlayback } from "@/lib/playback";
import { useI18n } from "@/i18n";
import type { MediaItem } from "@/types/media";

interface MediaCardProps {
  media: MediaItem;
  onSelect: (mediaId: number) => void;
  selectable?: boolean;
  selected?: boolean;
  onToggleSelect?: (mediaId: number) => void;
  rankBadge?: number;
}

export const MediaCard = memo(function MediaCard({
  media,
  onSelect,
  selectable,
  selected,
  onToggleSelect,
  rankBadge,
}: MediaCardProps) {
  const { t } = useI18n();
  const year = formatYear(media.release_date);
  const thumbnailSrc = useThumbnailSrc(media.poster_path);
  const posterSrc = localImageSrc(thumbnailSrc ?? media.poster_path ?? undefined);

  const { ensureFiles, openInDefaultApp } = usePlayback();
  const [hasFile, setHasFile] = useState(false);
  const [opening, setOpening] = useState(false);
  const [toast, setToast] = useState<string | null>(null);

  useEffect(() => {
    if (!toast) return;
    const timer = window.setTimeout(() => setToast(null), 2000);
    return () => window.clearTimeout(timer);
  }, [toast]);

  async function handlePlay(event: React.MouseEvent) {
    event.stopPropagation();
    if (opening) return;
    setOpening(true);
    try {
      const hasFiles = await ensureFiles(media.id);
      if (!hasFiles) {
        setToast(t("No file registered for this item"));
        return;
      }
      const result = await openInDefaultApp(media.id);
      setToast(result.message);
    } finally {
      setOpening(false);
    }
  }

  return (
    <button
      className={selected ? "media-card is-selected" : "media-card"}
      onClick={() => (selectable ? onToggleSelect?.(media.id) : onSelect(media.id))}
    >
      <div
        className="media-card-poster"
        onMouseEnter={() => {
          if (!selectable && !hasFile) ensureFiles(media.id).then(setHasFile);
        }}
      >
        {media.poster_path ? (
          <img src={posterSrc} alt="" loading="lazy" />
        ) : (
          <div className="media-card-folio" aria-hidden="true">
            <span className="media-card-folio-frame" />
            <span className="media-card-poster-fallback">{initials(media.title)}</span>
            {year && <span className="media-card-folio-year">{year}</span>}
          </div>
        )}

        {selectable && (
          <span className="media-card-select-indicator" aria-hidden="true">
            {selected ? <CheckCircle2 size={18} /> : <Circle size={18} />}
          </span>
        )}

        <div className="media-card-badges">
          {rankBadge !== undefined && (
            <span className="media-card-badge media-card-badge-rank" aria-label={t("Rank {rank}", { rank: rankBadge })}>
              #{rankBadge}
            </span>
          )}
          {media.pinned === 1 && (
            <span className="media-card-badge" aria-label={t("Pinned")}>
              <Pin size={11} fill="currentColor" />
            </span>
          )}
          {media.favorite === 1 && (
            <span className="media-card-badge media-card-badge-favorite" aria-label={t("Favorite")}>
              <Heart size={11} fill="currentColor" />
            </span>
          )}
        </div>

        {!selectable && (
          <span
            className="media-card-play"
            role="button"
            tabIndex={0}
            aria-label={t("Play {title} in your default player", { title: media.title })}
            title={t("Play in your default player")}
            onClick={handlePlay}
            onKeyDown={(event) => {
              if (event.key === "Enter" || event.key === " ") {
                event.preventDefault();
                handlePlay(event as unknown as React.MouseEvent);
              }
            }}
          >
            <Play size={14} fill="currentColor" />
          </span>
        )}

        {toast && (
          <span className="media-card-toast" role="status">
            {toast}
          </span>
        )}
      </div>

      <p className="media-card-title" title={media.title}>
        {media.title}
      </p>
      <p className="media-card-meta">
        {[
          year,
          mediaTypeLabel(media.media_type),
          media.current_rating != null ? `★ ${media.current_rating.toFixed(1)}` : null,
        ]
          .filter(Boolean)
          .join(" · ")}
      </p>
    </button>
  );
});
