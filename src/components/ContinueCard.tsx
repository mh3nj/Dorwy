import { Play } from "lucide-react";
import { memo } from "react";
import { formatRuntime, initials, mediaTypeLabel } from "@/lib/format";
import { localImageSrc } from "@/lib/assets";
import { useThumbnailSrc } from "@/lib/thumbnails";
import { useI18n } from "@/i18n";
import type { Bookmark } from "@/types/media";

interface ContinueCardProps {
  bookmark: Bookmark;
  onSelect: (mediaId: number) => void;
}

export const ContinueCard = memo(function ContinueCard({ bookmark, onSelect }: ContinueCardProps) {
  const { t } = useI18n();
  const title = bookmark.title ?? t("Media #{id}", { id: bookmark.media_id });
  const thumbnailSrc = useThumbnailSrc(bookmark.poster_path);
  const posterSrc = localImageSrc(thumbnailSrc ?? bookmark.poster_path ?? undefined);

  return (
    <button className="continue-card" onClick={() => onSelect(bookmark.media_id)}>
      <div className="continue-card-poster">
        {bookmark.poster_path ? (
          <img src={posterSrc} alt="" loading="lazy" />
        ) : (
          <div className="media-card-folio" aria-hidden="true">
            <span className="media-card-folio-frame" />
            <span className="media-card-poster-fallback">{initials(title)}</span>
          </div>
        )}
        <span className="continue-card-play-badge" aria-hidden="true">
          <Play size={12} fill="currentColor" />
        </span>
      </div>
      <p className="continue-card-title" title={title}>
        {title}
      </p>
      <p className="continue-card-meta">
        {[
          bookmark.media_type ? mediaTypeLabel(bookmark.media_type) : null,
          t("at {time}", { time: formatRuntime(bookmark.timestamp_seconds) || "0m" }),
        ]
          .filter(Boolean)
          .join(" · ")}
      </p>
    </button>
  );
});
