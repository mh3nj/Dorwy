import { ArrowRight } from "lucide-react";
import type { MediaItem } from "@/types/media";
import { MediaCard } from "@/components/MediaCard";
import { formatNumber } from "@/lib/format";
import { useI18n } from "@/i18n";

interface SectionRowProps {
  title: string;
  items: MediaItem[];
  onSelectMedia: (mediaId: number) => void;
  onViewAll?: () => void;
  emptyHint?: string;
}

/**
 * Editorial shelf on Home: concise header with total counter + optional
 * section jump action, followed by a smooth horizontal card track.
 */
export function SectionRow({ title, items, onSelectMedia, onViewAll, emptyHint }: SectionRowProps) {
  const { t } = useI18n();

  if (items.length === 0 && !emptyHint) return null;

  return (
    <section className="section-row">
      <div className="section-row-head">
        <div className="section-row-heading-wrap">
          <h2 className="section-row-title">{t(title)}</h2>
          {items.length > 0 && <span className="section-row-count">{formatNumber(items.length)}</span>}
        </div>
        {onViewAll && items.length > 0 && (
          <button type="button" className="btn-text section-row-more" onClick={onViewAll}>
            <span>{t("View all")}</span>
            <ArrowRight size={13} />
          </button>
        )}
      </div>
      {items.length > 0 ? (
        <div className="section-row-track">
          {items.map((item) => (
            <MediaCard key={item.id} media={item} onSelect={onSelectMedia} />
          ))}
        </div>
      ) : (
        <p className="section-row-empty-hint">{t(emptyHint ?? "")}</p>
      )}
    </section>
  );
}
