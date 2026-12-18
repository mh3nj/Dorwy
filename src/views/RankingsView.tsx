import { ChevronLeft, Trophy } from "lucide-react";
import { useCallback, useEffect, useRef, useState } from "react";
import { EmptyState } from "@/components/EmptyState";
import { MediaCard } from "@/components/MediaCard";
import { Pagination } from "@/components/Pagination";
import { RatingStars } from "@/components/RatingStars";
import { addRating, countMedia, listMedia } from "@/lib/tauri";
import { useWarmThumbnailCache } from "@/lib/thumbnails";
import type { MediaItem, MediaType } from "@/types/media";
import { useI18n } from "@/i18n";

const PAGE_SIZE = 20;

/** The sidebar's own section list, a ranking exists for each. */
const RANKABLE_SECTIONS: { key: string; label: string; mediaType?: MediaType }[] = [
  { key: "movie", label: "Movies", mediaType: "movie" },
  { key: "tv_series", label: "Series", mediaType: "tv_series" },
  { key: "anime", label: "Anime", mediaType: "anime" },
  { key: "animation", label: "Animation", mediaType: "animation" },
  { key: "documentary", label: "Documentaries", mediaType: "documentary" },
  { key: "course", label: "Courses", mediaType: "course" },
  { key: "music", label: "Music", mediaType: "music" },
  { key: "audiobook", label: "Audiobooks", mediaType: "audiobook" },
  { key: "podcast", label: "Podcasts", mediaType: "podcast" },
  { key: "all", label: "Everything", mediaType: undefined },
];

interface RankingsViewProps {
  /** Section preselected via the "Ranking" button on a section's grid. */
  initialSection?: string;
  /** Preselected filters when opened from the Favorites / Pinned grids. */
  initialFavoriteOnly?: boolean;
  initialPinnedOnly?: boolean;
  onSelectMedia: (mediaId: number) => void;
  onBack?: () => void;
}

/**
 * One ranking per section: every item the section contains, ordered by
 * the rating it deserves (highest first, un-rated last), paged 20 at a
 * time so a huge section stays browsable. Each card carries inline
 * stars, rank a media item right in the list, and the list re-sorts
 * on the next load. Ties break alphabetically, exactly what
 * `order_by: current_rating` sorts by server-side.
 */
export function RankingsView({
  initialSection,
  initialFavoriteOnly = false,
  initialPinnedOnly = false,
  onSelectMedia,
  onBack,
}: RankingsViewProps) {
  const { t } = useI18n();
  const [sectionKey, setSectionKey] = useState(initialSection ?? "all");
  const [favoriteOnly, setFavoriteOnly] = useState(initialFavoriteOnly);
  const [pinnedOnly, setPinnedOnly] = useState(initialPinnedOnly);
  const [ratedOnly, setRatedOnly] = useState(false);
  const [items, setItems] = useState<MediaItem[] | null>(null);
  const [totalCount, setTotalCount] = useState(0);
  const [page, setPage] = useState(1);
  const loadSeq = useRef(0);

  const section = RANKABLE_SECTIONS.find((s) => s.key === sectionKey) ?? RANKABLE_SECTIONS[0];

  const load = useCallback(async () => {
    const seq = ++loadSeq.current;
    const offset = (page - 1) * PAGE_SIZE;
    const [pageResult, total] = await Promise.all([
      listMedia({
        mediaType: section.mediaType,
        favoriteOnly,
        pinnedOnly,
        orderBy: "current_rating",
        minRating: ratedOnly ? 0 : undefined,
        limit: PAGE_SIZE,
        offset,
      }),
      countMedia({ mediaType: section.mediaType, favoriteOnly, pinnedOnly, minRating: ratedOnly ? 0 : undefined }),
    ]);
    // Only the newest request may write state, switching sections or
    // pages quickly must never let a stale response land last.
    if (seq !== loadSeq.current) return;
    setTotalCount(total ?? 0);
    setItems(pageResult ?? []);
  }, [section.mediaType, favoriteOnly, pinnedOnly, ratedOnly, page]);

  useEffect(() => {
    setItems(null);
    load();
  }, [load]);

  const totalPages = Math.max(1, Math.ceil(totalCount / PAGE_SIZE));

  function changePage(next: number) {
    setPage(Math.min(totalPages, Math.max(1, next)));
    window.scrollTo({ top: 0, behavior: "smooth" });
  }

  async function rate(mediaId: number, value: number) {
    // Ratings are append-only: re-ranking records a new rating and
    // refreshes the cached current_rating the sort uses.
    await addRating(mediaId, value);
    await load();
  }

  useWarmThumbnailCache(items?.map((item) => item.poster_path) ?? []);

  return (
    <div>
      <div className="view-header">
        <div>
          <h1 className="view-heading">
            <Trophy size={20} style={{ verticalAlign: "-3px", marginRight: 8 }} />
            {t("{section}, Ranking", { section: t(section.label) })}
          </h1>
          <p className="view-subheading">
            {items === null
              ? t("Loading...")
              : t("Showing {from}–{to} of {total} · highest rated first", {
                  from: (page - 1) * PAGE_SIZE + 1,
                  to: (page - 1) * PAGE_SIZE + (items.length ?? 0),
                  total: totalCount,
                })}
          </p>
        </div>
        <div style={{ display: "flex", gap: 8, alignItems: "center" }}>
          {onBack && (
            <button className="btn btn-secondary" onClick={onBack}>
              <ChevronLeft size={14} /> {t("Back")}
            </button>
          )}
          <label className="view-subheading" style={{ display: "flex", alignItems: "center", gap: 6 }}>
            <input
              type="checkbox"
              checked={ratedOnly}
              onChange={(event) => {
                setRatedOnly(event.target.checked);
                setPage(1);
              }}
            />
            {t("Rated only")}
          </label>
          <select
            className="input"
            value={sectionKey}
            onChange={(event) => {
              setSectionKey(event.target.value);
              // Switching sections drops the Favorites/Pinned scope
              // that brought you here, the dropdown ranks whole sections.
              setFavoriteOnly(false);
              setPinnedOnly(false);
              setPage(1);
            }}
            aria-label={t("Section to rank")}
          >
            {RANKABLE_SECTIONS.map((s) => (
              <option key={s.key} value={s.key}>
                {t(s.label)}
              </option>
            ))}
          </select>
        </div>
      </div>

      {items !== null && items.length === 0 && (
        <EmptyState
          icon={Trophy}
          title={ratedOnly ? t("Nothing rated yet here") : t("Nothing to rank yet here")}
          description={
            ratedOnly
              ? t("Give something a rating, on its card or on its page, and it will show up here.")
              : t("Import media into this section first, then rank it here.")
          }
        />
      )}

      {items !== null && items.length > 0 && (
        <div className="rankings-list">
          {items.map((item, index) => {
            const rank = (page - 1) * PAGE_SIZE + index + 1;
            return (
              <div key={item.id} className="rankings-row">
                <span className="rankings-rank">#{rank}</span>
                <MediaCard media={item} onSelect={onSelectMedia} />
                <span className="rankings-stars" title={t("Rate this item")}>
                  <RatingStars value={item.current_rating} onChange={(value) => rate(item.id, value)} size={13} />
                </span>
              </div>
            );
          })}
        </div>
      )}

      {totalCount > 0 && <Pagination page={page} totalPages={totalPages} onChange={changePage} />}
    </div>
  );
}
