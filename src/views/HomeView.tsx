import { ArrowRight, ChevronLeft, ChevronRight, Network, Palette, Play, Search } from "lucide-react";
import { useCallback, useEffect, useMemo, useState } from "react";
import { ImportFolderForm } from "@/components/ImportFolderForm";
import { DorwyWordmark } from "@/components/DorwyBrand";
import { OnThisDay } from "@/components/OnThisDay";
import { HomeCharts } from "@/components/HomeCharts";
import { SectionRow } from "@/components/SectionRow";
import { ContinueCard } from "@/components/ContinueCard";
import { useI18n } from "@/i18n";
import { localImageSrc } from "@/lib/assets";
import { formatBytes, formatNumber, formatYear, initials, mediaTypeLabel } from "@/lib/format";
import { usePlayback } from "@/lib/playback";
import { useWarmThumbnailCache } from "@/lib/thumbnails";
import { getCachedHomeSnapshot, getHomeSnapshot, type HomeSnapshot } from "@/lib/tauri";
import type { MediaItem } from "@/types/media";

interface HomeViewProps {
  onSelectMedia: (mediaId: number) => void;
  onNavigate?: (key: string) => void;
}

const SECTION_FOR_MEDIA_TYPE: Record<string, string> = {
  movie: "movies",
  tv_series: "series",
  tv_season: "series",
  tv_episode: "series",
  mini_series: "series",
  anime: "anime",
  anime_season: "anime",
  anime_episode: "anime",
  animation: "animation",
  documentary: "documentaries",
  course: "courses",
  course_module: "courses",
  course_lesson: "courses",
  music: "music",
  album: "music",
  single: "music",
  ep: "music",
  audiobook: "audiobooks",
  audiobook_chapter: "audiobooks",
  podcast: "podcasts",
  podcast_episode: "podcasts",
};

/**
 * Architectural Curator's Stage:
 * - Uses 1 batched RPC call (`get_home_snapshot`) + synchronous cache hydration so revisiting Home renders in <1ms.
 * - Leads with a single editorial Spotlight frame, balanced 4-column Archive Ledger + clickable collection mix bar,
 *   refined shelf tracks, On This Day memory ledger, and quiet import bar.
 */
export function HomeView({ onSelectMedia, onNavigate }: HomeViewProps) {
  const { t } = useI18n();
  const { ensureFiles, openInDefaultApp } = usePlayback();
  const [snapshot, setSnapshot] = useState<HomeSnapshot | null>(() => getCachedHomeSnapshot() ?? null);
  const [loading, setLoading] = useState(() => !getCachedHomeSnapshot());
  const [spotlightIndex, setSpotlightIndex] = useState(0);
  const [playFeedback, setPlayFeedback] = useState<string | null>(null);

  const load = useCallback(async () => {
    const fresh = await getHomeSnapshot();
    if (fresh) {
      setSnapshot(fresh);
    }
    setLoading(false);
  }, []);

  useEffect(() => {
    load();
  }, [load]);

  useEffect(() => {
    if (!playFeedback) return;
    const timer = window.setTimeout(() => setPlayFeedback(null), 2400);
    return () => window.clearTimeout(timer);
  }, [playFeedback]);

  const continueBookmarks = snapshot?.continue_bookmarks ?? [];
  const pinned = snapshot?.pinned ?? [];
  const recentlyAdded = snapshot?.recently_added ?? [];
  const favorites = snapshot?.favorites ?? [];
  const anniversaries = snapshot?.anniversaries ?? [];
  const stats = snapshot?.stats ?? null;
  const health = snapshot?.health ?? null;
  const typeBreakdown = snapshot?.type_breakdown ?? [];

  const warmPaths = useMemo(() => {
    const all: (string | null | undefined)[] = [];
    continueBookmarks.forEach((b) => all.push(b.poster_path));
    pinned.forEach((m) => all.push(m.poster_path));
    recentlyAdded.forEach((m) => all.push(m.poster_path));
    favorites.forEach((m) => all.push(m.poster_path));
    return all;
  }, [continueBookmarks, pinned, recentlyAdded, favorites]);

  useWarmThumbnailCache(warmPaths);

  const spotlightPool = useMemo<MediaItem[]>(() => {
    const seen = new Set<number>();
    const out: MediaItem[] = [];
    for (const item of [...favorites, ...pinned, ...recentlyAdded]) {
      if (seen.has(item.id)) continue;
      seen.add(item.id);
      out.push(item);
      if (out.length >= 6) break;
    }
    return out;
  }, [favorites, pinned, recentlyAdded]);

  const activeSpotlight =
    spotlightPool.length > 0 ? spotlightPool[spotlightIndex % spotlightPool.length] : null;

  async function handlePlaySpotlight() {
    if (!activeSpotlight) return;
    const hasFiles = await ensureFiles(activeSpotlight.id);
    if (!hasFiles) {
      setPlayFeedback(t("No file registered for this item"));
      return;
    }
    const res = await openInDefaultApp(activeSpotlight.id);
    setPlayFeedback(res.message);
  }

  if (loading && !snapshot) {
    return (
      <div className="home-skeleton" aria-busy="true" aria-label={t("Loading...")}>
        <div className="home-skeleton-hero" />
        <div className="home-skeleton-ledger" />
        <div className="home-skeleton-row">
          <div className="home-skeleton-card" />
          <div className="home-skeleton-card" />
          <div className="home-skeleton-card" />
          <div className="home-skeleton-card" />
          <div className="home-skeleton-card" />
        </div>
      </div>
    );
  }

  const isEmpty =
    !loading &&
    continueBookmarks.length === 0 &&
    recentlyAdded.length === 0 &&
    pinned.length === 0 &&
    favorites.length === 0;

  if (isEmpty) {
    return (
      <div className="home-welcome">
        <div className="home-welcome-main">
          <DorwyWordmark height={36} brandColor="signature" />
          <h2 className="home-welcome-title">
            {t("A quiet vault for everything you watch, read, and listen to.")}
          </h2>
          <p className="home-welcome-desc">
            {t(
              "Point Dorwy at a folder of movies, shows, or music to get started. It only reads from that folder. Nothing gets moved, renamed, or copied.",
            )}
          </p>
          <div className="home-welcome-form">
            <ImportFolderForm onImported={load} />
          </div>
          <div className="home-welcome-shortcuts">
            {onNavigate && (
              <button type="button" className="btn btn-secondary" onClick={() => onNavigate("themes")}>
                <Palette size={15} />
                {t("Browse Mh3nj Themes")}
              </button>
            )}
            <button
              type="button"
              className="btn btn-secondary"
              onClick={() => window.dispatchEvent(new Event("dorwy:open-command-palette"))}
            >
              <Search size={15} />
              {t("Open command palette")}
            </button>
          </div>
        </div>

        <aside className="home-welcome-ledger" aria-label={t("Archive overview")}>
          <div className="home-welcome-pillar">
            <span className="home-welcome-index">01</span>
            <div>
              <h3 className="home-welcome-pillar-title">{t("Private SQLite vault")}</h3>
              <p className="home-welcome-pillar-desc">
                {t("Zero cloud lock-in, full offline ownership of every record, file link, and rating.")}
              </p>
            </div>
          </div>
          <div className="home-welcome-pillar">
            <span className="home-welcome-index">02</span>
            <div>
              <h3 className="home-welcome-pillar-title">{t("Graph & knowledge links")}</h3>
              <p className="home-welcome-pillar-desc">
                {t("Connect films, series, notes, people, and favorite timestamps into a navigable archive.")}
              </p>
            </div>
          </div>
          <div className="home-welcome-pillar">
            <span className="home-welcome-index">03</span>
            <div>
              <h3 className="home-welcome-pillar-title">{t("Instant local discovery")}</h3>
              <p className="home-welcome-pillar-desc">
                {t("Live FTS5 full-text indexing paired with on-device fuzzy & semantic similarity search.")}
              </p>
            </div>
          </div>
        </aside>
      </div>
    );
  }

  const totalTyped = typeBreakdown.reduce((acc, item) => acc + item.count, 0) || 1;
  const spotYear = activeSpotlight ? formatYear(activeSpotlight.release_date) : "";
  const spotArtwork = activeSpotlight
    ? localImageSrc(activeSpotlight.backdrop_path ?? activeSpotlight.poster_path ?? undefined)
    : undefined;

  return (
    <div className="home-stage">
      {activeSpotlight && (
        <section className="home-spotlight" aria-label={t("Spotlight")}>
          <div className="home-spotlight-body">
            <div className="home-spotlight-top">
              <div className="home-spotlight-meta">
                <span>{t("Spotlight")}</span>
                <span aria-hidden="true">·</span>
                <span>{mediaTypeLabel(activeSpotlight.media_type)}</span>
                {spotYear && (
                  <>
                    <span aria-hidden="true">·</span>
                    <span>{spotYear}</span>
                  </>
                )}
                {activeSpotlight.current_rating != null && (
                  <>
                    <span aria-hidden="true">·</span>
                    <span>★ {activeSpotlight.current_rating.toFixed(1)}</span>
                  </>
                )}
              </div>

              {spotlightPool.length > 1 && (
                <div className="home-spotlight-pager">
                  <button
                    type="button"
                    className="icon-btn"
                    aria-label={t("Previous item")}
                    onClick={() =>
                      setSpotlightIndex((curr) => (curr - 1 + spotlightPool.length) % spotlightPool.length)
                    }
                  >
                    <ChevronLeft size={15} />
                  </button>
                  <span className="home-spotlight-counter" dir="ltr">
                    {formatNumber((spotlightIndex % spotlightPool.length) + 1)} / {formatNumber(spotlightPool.length)}
                  </span>
                  <button
                    type="button"
                    className="icon-btn"
                    aria-label={t("Next item")}
                    onClick={() => setSpotlightIndex((curr) => (curr + 1) % spotlightPool.length)}
                  >
                    <ChevronRight size={15} />
                  </button>
                </div>
              )}
            </div>

            <h2 className="home-spotlight-title">{activeSpotlight.title}</h2>
            <p className="home-spotlight-desc">
              {activeSpotlight.description?.trim() ||
                t("Ready in your personal archive. Add notes, timestamps, quotes, and connections locally.")}
            </p>

            <div className="home-spotlight-actions">
              <button
                type="button"
                className="btn btn-primary"
                onClick={() => onSelectMedia(activeSpotlight.id)}
              >
                {t("Open item")}
              </button>
              <button type="button" className="btn btn-secondary" onClick={handlePlaySpotlight}>
                <Play size={14} />
                {t("Play in default player")}
              </button>
              {onNavigate && (
                <button
                  type="button"
                  className="btn-text home-spotlight-graph-link"
                  onClick={() => onNavigate("graph")}
                >
                  <Network size={14} />
                  <span>{t("Knowledge Graph")}</span>
                  <ArrowRight size={13} />
                </button>
              )}
            </div>
            {playFeedback && (
              <p className="home-spotlight-feedback" role="status">
                {playFeedback}
              </p>
            )}
          </div>

          <button
            type="button"
            className="home-spotlight-poster-btn"
            onClick={() => onSelectMedia(activeSpotlight.id)}
            aria-label={activeSpotlight.title}
          >
            {spotArtwork ? (
              <img src={spotArtwork} alt="" className="home-spotlight-poster-img" />
            ) : (
              <div className="home-spotlight-folio" aria-hidden="true">
                <span className="home-spotlight-folio-frame" />
                <span className="home-spotlight-folio-monogram">{initials(activeSpotlight.title)}</span>
                <span className="home-spotlight-folio-foot">
                  {[mediaTypeLabel(activeSpotlight.media_type), spotYear].filter(Boolean).join(" · ")}
                </span>
              </div>
            )}
          </button>
        </section>
      )}

      {stats && (
        <section className="home-ledger" aria-label={t("Archive overview")}>
          <div className="home-ledger-grid">
            <button
              type="button"
              className="home-ledger-cell"
              onClick={() => onNavigate?.("statistics")}
            >
              <span className="home-ledger-label">{t("Archive items")}</span>
              <span className="home-ledger-value">{formatNumber(stats.total_media)}</span>
              <span className="home-ledger-sub">
                {t("{count} files · {size}", {
                  count: formatNumber(stats.total_files),
                  size: formatBytes(stats.total_file_size_bytes),
                })}
              </span>
            </button>

            <button
              type="button"
              className="home-ledger-cell"
              onClick={() => onNavigate?.("favorites")}
            >
              <span className="home-ledger-label">{t("Curated")}</span>
              <span className="home-ledger-value">
                {formatNumber(stats.total_favorites + stats.total_pinned)}
              </span>
              <span className="home-ledger-sub">
                {t("{favorites} favorites · {pinned} pinned", {
                  favorites: formatNumber(stats.total_favorites),
                  pinned: formatNumber(stats.total_pinned),
                })}
              </span>
            </button>

            <button
              type="button"
              className="home-ledger-cell"
              onClick={() => onNavigate?.("collections")}
            >
              <span className="home-ledger-label">{t("Knowledge")}</span>
              <span className="home-ledger-value">
                {formatNumber(stats.total_notes + stats.total_bookmarks)}
              </span>
              <span className="home-ledger-sub">
                {t("{collections} collections · {tags} tags", {
                  collections: formatNumber(stats.total_collections),
                  tags: formatNumber(stats.total_tags),
                })}
              </span>
            </button>

            <button
              type="button"
              className="home-ledger-cell"
              onClick={() => onNavigate?.("health")}
            >
              <span className="home-ledger-label">{t("Archive health")}</span>
              <span className="home-ledger-value">{health ? `${health.score_value}%` : "—"}</span>
              <span className="home-ledger-sub">
                {stats.average_rating != null
                  ? t("Avg rating ★ {rating}", { rating: stats.average_rating.toFixed(1) })
                  : t("{count} watch sessions", { count: formatNumber(stats.total_watch_sessions) })}
              </span>
            </button>
          </div>

          {typeBreakdown.length > 0 && (
            <div className="home-mix-bar">
              <div className="home-mix-track" aria-hidden="true">
                {typeBreakdown.map((entry, idx) => (
                  <span
                    key={entry.media_type}
                    className={`home-mix-segment home-mix-tone-${idx % 4}`}
                    style={{ width: `${Math.max(4, (entry.count / totalTyped) * 100)}%` }}
                  />
                ))}
              </div>
              <div className="home-mix-legend">
                <span className="home-mix-caption">{t("Collection mix")}</span>
                <div className="home-mix-items">
                  {typeBreakdown.slice(0, 6).map((entry, idx) => {
                    const targetKey = SECTION_FOR_MEDIA_TYPE[entry.media_type];
                    return (
                      <button
                        key={entry.media_type}
                        type="button"
                        className="home-mix-item"
                        onClick={() => {
                          if (targetKey && onNavigate) onNavigate(targetKey);
                        }}
                      >
                        <span className={`home-mix-swatch home-mix-tone-${idx % 4}`} aria-hidden="true" />
                        <span>{mediaTypeLabel(entry.media_type)}</span>
                        <span className="home-mix-count">{formatNumber(entry.count)}</span>
                      </button>
                    );
                  })}
                </div>
              </div>
            </div>
          )}
        </section>
      )}

      {typeBreakdown.length > 0 && <HomeCharts typeBreakdown={typeBreakdown} />}

      {continueBookmarks.length > 0 && (
        <section className="section-row">
          <div className="section-row-head">
            <div className="section-row-heading-wrap">
              <h2 className="section-row-title">{t("Continue")}</h2>
              <span className="section-row-count">{formatNumber(continueBookmarks.length)}</span>
            </div>
            {onNavigate && (
              <button
                type="button"
                className="btn-text section-row-more"
                onClick={() => onNavigate("bookmarks")}
              >
                <span>{t("View all")}</span>
                <ArrowRight size={13} />
              </button>
            )}
          </div>
          <div className="section-row-track">
            {continueBookmarks.map((bookmark) => (
              <div key={bookmark.id} style={{ flex: "0 0 156px" }}>
                <ContinueCard bookmark={bookmark} onSelect={onSelectMedia} />
              </div>
            ))}
          </div>
        </section>
      )}

      <SectionRow
        title="Pinned"
        items={pinned}
        onSelectMedia={onSelectMedia}
        onViewAll={onNavigate ? () => onNavigate("pinned") : undefined}
      />
      <SectionRow
        title="Favorites"
        items={favorites}
        onSelectMedia={onSelectMedia}
        onViewAll={onNavigate ? () => onNavigate("favorites") : undefined}
      />
      <SectionRow
        title="Recently Added"
        items={recentlyAdded}
        onSelectMedia={onSelectMedia}
        onViewAll={onNavigate ? () => onNavigate("movies") : undefined}
      />

      <OnThisDay onSelectMedia={onSelectMedia} initialHits={anniversaries} />

      <section className="home-import-band">
        <div className="home-import-band-copy">
          <h2 className="section-row-title">{t("Import more")}</h2>
          <p className="muted">
            {t("Add a local media folder without copying or moving your files.")}
          </p>
        </div>
        <div className="home-import-band-form">
          <ImportFolderForm onImported={load} />
        </div>
      </section>
    </div>
  );
}
