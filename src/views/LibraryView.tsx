import { CheckSquare, FolderOpen, Heart, LayoutGrid, Pin, Square, Table2, Trophy, X } from "lucide-react";
import { useCallback, useEffect, useRef, useState } from "react";
import { EmptyState } from "@/components/EmptyState";
import { ImportFolderForm } from "@/components/ImportFolderForm";
import { MediaCard } from "@/components/MediaCard";
import { Pagination } from "@/components/Pagination";
import { useI18n } from "@/i18n";
import { localImageSrc } from "@/lib/assets";
import { formatDate, formatYear, initials, mediaTypeLabel } from "@/lib/format";
import {
  bulkAddTag,
  bulkCreateSnapshot,
  bulkRestoreMedia,
  bulkSetArchived,
  bulkSetFavorite,
  bulkSetPinned,
  countMedia,
  getSetting,
  listMedia,
  listRemovedRoots,
  setSetting,
  type RemovedRoot,
} from "@/lib/tauri";
import { useThumbnailSrc, useWarmThumbnailCache } from "@/lib/thumbnails";
import { computeVirtualWindow } from "@/lib/virtualization";
import type { MediaItem, MediaType } from "@/types/media";

export const DEFAULT_PAGE_SIZE = 20;
type PageMode = "20" | "50" | "200" | "virtual";

function TableRow({
  item,
  rank,
  selectMode,
  selected,
  onToggleSelect,
  onSelectMedia,
}: {
  item: MediaItem;
  rank?: number;
  selectMode: boolean;
  selected: boolean;
  onToggleSelect: (id: number) => void;
  onSelectMedia: (id: number) => void;
}) {
  const { t } = useI18n();
  const thumb = useThumbnailSrc(item.poster_path);
  const src = localImageSrc(thumb ?? item.poster_path ?? undefined);
  const year = formatYear(item.release_date);

  return (
    <tr
      className={selected ? "is-selected" : undefined}
      onClick={() => (selectMode ? onToggleSelect(item.id) : onSelectMedia(item.id))}
    >
      {selectMode && (
        <td style={{ width: 36 }}>
          {selected ? <CheckSquare size={15} /> : <Square size={15} />}
        </td>
      )}
      {rank !== undefined && <td className="tabular-nums">#{rank}</td>}
      <td>
        <div className="library-table-title">
          <span className="library-table-thumb">
            {item.poster_path ? <img src={src} alt="" loading="lazy" /> : initials(item.title)}
          </span>
          <span>{item.title}</span>
        </div>
      </td>
      <td>{mediaTypeLabel(item.media_type)}</td>
      <td className="tabular-nums">{year || "—"}</td>
      <td className="tabular-nums">
        {item.current_rating != null ? `★ ${item.current_rating}` : "—"}
      </td>
      <td>
        <span style={{ display: "inline-flex", gap: 6, alignItems: "center" }}>
          {item.pinned === 1 && <Pin size={13} fill="currentColor" aria-label={t("Pinned")} />}
          {item.favorite === 1 && <Heart size={13} fill="currentColor" aria-label={t("Favorite")} />}
        </span>
      </td>
      <td className="tabular-nums">{formatDate(item.updated_at)}</td>
    </tr>
  );
}

interface LibraryViewProps {
  title: string;
  mediaType?: MediaType;
  favoriteOnly?: boolean;
  pinnedOnly?: boolean;
  /** Sort order for the grid (Rankings reuses this view with rating sort). */
  orderBy?: "sort_title" | "imported_at" | "updated_at" | "current_rating";
  /** Inclusive rating floor, `0` means "rated only" (un-rated items never match). */
  minRating?: number;
  /** Number of items per page (server-side for library sections, client-side for loader views). */
  pageSize?: number;
  /** Show a "#n" rank chip on each card (Rankings view). */
  showRankBadges?: boolean;
  /**
   * Overrides the default `listMedia({ mediaType, favoriteOnly,
   * pinnedOnly })` call, used by CollectionsView / TagsView to reuse
   * this grid for `list_collection_media` / `list_media_by_tag`
   * instead of duplicating the empty-state/grid rendering. The full
   * list is fetched once and paginated client-side.
   */
  loader?: () => Promise<MediaItem[] | null>;
  emptyDescription?: string;
  /** When set, a "Ranking" button appears in the header (one per section). */
  onOpenRanking?: () => void;
  onSelectMedia: (mediaId: number) => void;
}

/**
 * A single filtered, PAGED grid, every "Movies", "Pinned", "Favorites"
 * etc. sidebar section renders through this. Library sections page
 * server-side (20 per page, arrows + a go-to-page field) so a library
 * of thousands of items is fully browsable; the header always shows
 * the real total, not just what fits on one page.
 */
export function LibraryView({
  title,
  mediaType,
  favoriteOnly,
  pinnedOnly,
  orderBy = "sort_title",
  minRating,
  pageSize = DEFAULT_PAGE_SIZE,
  showRankBadges = false,
  loader,
  emptyDescription,
  onOpenRanking,
  onSelectMedia,
}: LibraryViewProps) {
  const { t } = useI18n();
  const [items, setItems] = useState<MediaItem[] | null>(null);
  const [totalCount, setTotalCount] = useState(0);
  const [page, setPage] = useState(1);
  const [selectMode, setSelectMode] = useState(false);
  const [selectedIds, setSelectedIds] = useState<Set<number>>(new Set());
  const [bulkBusy, setBulkBusy] = useState(false);
  const [bulkTagOpen, setBulkTagOpen] = useState(false);
  const [bulkTagDraft, setBulkTagDraft] = useState("");
  const [pageMode, setPageMode] = useState<PageMode>("20");
  const [viewMode, setViewMode] = useState<"grid" | "table">("grid");
  const [removedRoot, setRemovedRoot] = useState<RemovedRoot | null>(null);
  const [restoringRoot, setRestoringRoot] = useState(false);

  const virtualViewportRef = useRef<HTMLDivElement>(null);
  const [virtualScrollTop, setVirtualScrollTop] = useState(0);
  const [virtualSize, setVirtualSize] = useState({ width: 960, height: 640 });

  useEffect(() => {
    getSetting("library_view_mode").then((stored) => {
      if (stored === "table" || stored === "grid") setViewMode(stored);
    });
  }, []);

  useEffect(() => {
    if (pageMode !== "virtual") return;
    const el = virtualViewportRef.current;
    if (!el) return;
    const measure = () => {
      const rect = el.getBoundingClientRect();
      if (rect.width > 0) {
        setVirtualSize({ width: rect.width, height: Math.max(360, rect.height) });
      }
    };
    measure();
    const obs = new ResizeObserver(measure);
    obs.observe(el);
    return () => obs.disconnect();
  }, [pageMode]);

  function changeViewMode(next: "grid" | "table") {
    setViewMode(next);
    void setSetting("library_view_mode", next);
  }

  const effectivePageSize =
    pageMode === "virtual" ? 2000 : pageMode === "200" ? 200 : pageMode === "50" ? 50 : pageSize;

  const filterKey = `${mediaType ?? ""}|${favoriteOnly ? 1 : 0}|${pinnedOnly ? 1 : 0}|${orderBy}|${minRating ?? ""}|${pageMode}`;
  const previousFilterKey = useRef(filterKey);
  const loadSeq = useRef(0);

  const load = useCallback(async () => {
    const seq = ++loadSeq.current;
    if (loader) {
      const result = await loader();
      if (seq !== loadSeq.current) return;
      const all = result ?? [];
      setTotalCount(all.length);
      setItems(all);
      return;
    }
    const offset = pageMode === "virtual" ? 0 : (page - 1) * effectivePageSize;
    const [pageResult, total] = await Promise.all([
      listMedia({ mediaType, favoriteOnly, pinnedOnly, orderBy, minRating, limit: effectivePageSize, offset }),
      countMedia({ mediaType, favoriteOnly, pinnedOnly, minRating }),
    ]);
    if (seq !== loadSeq.current) return;
    setTotalCount(total ?? 0);
    setItems(pageResult ?? []);
  }, [loader, mediaType, favoriteOnly, pinnedOnly, orderBy, minRating, effectivePageSize, pageMode, page]);

  // Recovery flow: when a section renders empty, check whether an
  // imported folder matching this section's media type was removed. If
  // so, offer the one-click "restore what I removed" right where the
  // confusion starts ("where did my music go?"): here is why, and here
  // is the undo. Loader views (collections/tags) skip this.
  useEffect(() => {
    if (!mediaType) {
      setRemovedRoot(null);
      return;
    }
    let cancelled = false;
    listRemovedRoots().then((roots) => {
      if (cancelled) return;
      const match = (roots ?? []).find((root) => root.media_types.includes(mediaType));
      setRemovedRoot(match ?? null);
    });
    return () => {
      cancelled = true;
    };
  }, [mediaType, items]); // re-check whenever the list content changes

  // A filter/section change restarts browsing: back to page 1, no
  // selection. Page changes deliberately do NOT reset selection,
  // picking favorites across several pages is a real workflow.
  useEffect(() => {
    if (previousFilterKey.current !== filterKey) {
      previousFilterKey.current = filterKey;
      setPage(1);
      setSelectMode(false);
      setSelectedIds(new Set());
    }
  }, [filterKey]);

  useEffect(() => {
    setItems(null);
    load();
  }, [load]); // eslint-disable-line react-hooks/exhaustive-deps -- load changes with page/filters

  const totalPages = pageMode === "virtual" ? 1 : Math.max(1, Math.ceil(totalCount / effectivePageSize));
  const allLoadedItems =
    loader && items !== null && pageMode !== "virtual"
      ? items.slice((page - 1) * effectivePageSize, (page - 1) * effectivePageSize + effectivePageSize)
      : items;

  const gridColumns = Math.max(1, Math.floor((virtualSize.width + 16) / (186 + 16)));
  const virtualWindow =
    pageMode === "virtual" && allLoadedItems
      ? computeVirtualWindow({
          scrollTop: virtualScrollTop,
          viewportHeight: virtualSize.height,
          itemCount: allLoadedItems.length,
          columnCount: viewMode === "grid" ? gridColumns : 1,
          rowHeight: viewMode === "grid" ? 316 : 54,
          overscanRows: 2,
        })
      : null;

  const pageItems =
    virtualWindow && allLoadedItems
      ? allLoadedItems.slice(virtualWindow.startIndex, virtualWindow.endIndex)
      : allLoadedItems;

  function changePage(next: number) {
    setPage(Math.min(totalPages, Math.max(1, next)));
    window.scrollTo({ top: 0, behavior: "smooth" });
  }

  useWarmThumbnailCache(pageItems?.map((item) => item.poster_path) ?? []);

  function toggleSelected(mediaId: number) {
    setSelectedIds((current) => {
      const next = new Set(current);
      if (next.has(mediaId)) next.delete(mediaId);
      else next.add(mediaId);
      return next;
    });
  }

  async function runBulk(action: (ids: number[]) => Promise<unknown>) {
    if (selectedIds.size === 0) return;
    setBulkBusy(true);
    try {
      await action([...selectedIds]);
      await load();
    } finally {
      setBulkBusy(false);
      setSelectMode(false);
      setSelectedIds(new Set());
    }
  }



  function rankFor(index: number): number {
    return (page - 1) * pageSize + index + 1;
  }

  return (
    <div>
      <div className="view-header">
        <div>
          <h1 className="view-heading">{title}</h1>
          <p className="view-subheading">
            {items === null
              ? t("Loading...")
              : t("Showing {shown} of {total}", { shown: pageItems?.length ?? 0, total: totalCount })}
          </p>
        </div>
        <div style={{ display: "flex", gap: 8, alignItems: "center", flexWrap: "wrap" }}>
          {items !== null && items.length > 0 && (
            <>
              <div className="view-mode-toggle" role="group" aria-label={t("Page size")}>
                {(["20", "50", "200", "virtual"] as PageMode[]).map((mode) => (
                  <button
                    key={mode}
                    className="view-mode-btn"
                    data-active={pageMode === mode}
                    onClick={() => {
                      setPageMode(mode);
                      setVirtualScrollTop(0);
                    }}
                  >
                    {mode === "virtual" ? t("Virtual") : mode}
                  </button>
                ))}
              </div>
              <div className="view-mode-toggle" role="group" aria-label={t("Layout mode")}>
                <button
                  className="view-mode-btn"
                  data-active={viewMode === "grid"}
                  onClick={() => changeViewMode("grid")}
                  title={t("Grid view")}
                >
                  <LayoutGrid size={14} /> {t("Grid")}
                </button>
                <button
                  className="view-mode-btn"
                  data-active={viewMode === "table"}
                  onClick={() => changeViewMode("table")}
                  title={t("Table view")}
                >
                  <Table2 size={14} /> {t("Table")}
                </button>
              </div>
            </>
          )}
          {onOpenRanking && items !== null && items.length > 0 && (
            <button
              className="btn btn-secondary"
              onClick={onOpenRanking}
              title={t("Ranking for this section")}
            >
              <Trophy size={14} /> {t("Ranking")}
            </button>
          )}
          {items !== null && items.length > 0 && (
            <button
              className="btn btn-secondary"
              onClick={() => {
                setSelectMode((current) => {
                  if (current) {
                    setSelectedIds(new Set());
                    setBulkTagOpen(false);
                  }
                  return !current;
                });
              }}
            >
              {selectMode ? (
                <>
                  <X size={14} /> {t("Cancel")}
                </>
              ) : (
                <>
                  <CheckSquare size={14} /> {t("Select")}
                </>
              )}
            </button>
          )}
        </div>
      </div>

      {selectMode && (
        <div className="bulk-action-bar">
          <button
            className="icon-btn"
            aria-label={
              pageItems && selectedIds.size === pageItems.length ? t("Deselect all") : t("Select all")
            }
            onClick={() =>
              setSelectedIds((current) =>
                pageItems && current.size === pageItems.length
                  ? new Set()
                  : new Set(pageItems?.map((item) => item.id)),
              )
            }
          >
            {pageItems && selectedIds.size === pageItems.length ? <CheckSquare size={16} /> : <Square size={16} />}
          </button>
          <span className="bulk-action-bar-count tabular-nums">{t("{count} selected", { count: selectedIds.size })}</span>
          <div className="bulk-action-bar-actions">
            <button
              className="btn btn-secondary"
              disabled={bulkBusy || selectedIds.size === 0}
              onClick={() => runBulk((ids) => bulkSetFavorite(ids, true))}
            >
              {t("Favorite")}
            </button>
            <button
              className="btn btn-secondary"
              disabled={bulkBusy || selectedIds.size === 0}
              onClick={() => runBulk((ids) => bulkSetPinned(ids, true))}
            >
              {t("Pin")}
            </button>
            <button
              className="btn btn-secondary"
              disabled={bulkBusy || selectedIds.size === 0}
              onClick={() => setBulkTagOpen((v) => !v)}
            >
              {t("Add Tag")}
            </button>
            <button
              className="btn btn-secondary"
              disabled={bulkBusy || selectedIds.size === 0}
              onClick={() => runBulk((ids) => bulkCreateSnapshot(ids))}
            >
              {t("Snapshot")}
            </button>
            <button
              className="btn btn-secondary"
              disabled={bulkBusy || selectedIds.size === 0}
              onClick={() => runBulk((ids) => bulkSetArchived(ids, true))}
            >
              {t("Archive")}
            </button>
          </div>
          {bulkTagOpen && (
            <form
              style={{ display: "flex", gap: 6, alignItems: "center", width: "100%", marginTop: 4 }}
              onSubmit={(e) => {
                e.preventDefault();
                if (!bulkTagDraft.trim()) return;
                const tag = bulkTagDraft.trim();
                setBulkTagDraft("");
                setBulkTagOpen(false);
                void runBulk((ids) => bulkAddTag(ids, tag));
              }}
            >
              <input
                className="input"
                style={{ maxWidth: 240 }}
                placeholder={t("Tag name to add to every selected item:")}
                value={bulkTagDraft}
                onChange={(e) => setBulkTagDraft(e.target.value)}
                autoFocus
              />
              <button className="btn btn-primary" type="submit" disabled={bulkBusy || !bulkTagDraft.trim()}>
                {t("Apply")}
              </button>
            </form>
          )}
        </div>
      )}

      {items === null && (
        <div className="library-skeleton-grid" aria-busy="true" aria-label={t("Loading...")}>
          {Array.from({ length: 10 }, (_, idx) => (
            <div key={idx} className="library-skeleton-card">
              <div className="library-skeleton-poster" />
              <div className="library-skeleton-line" />
              <div className="library-skeleton-line is-short" />
            </div>
          ))}
        </div>
      )}

      {items !== null && items.length === 0 && (
        <EmptyState
          icon={FolderOpen}
          title={t("No items in {section} yet", { section: title })}
          description={
            emptyDescription ??
            (mediaType
              ? t("Import a folder to add items to this section.")
              : t("Items you mark here will show up in this view."))
          }
          action={
            !loader && mediaType ? (
              <div style={{ display: "flex", flexDirection: "column", gap: 12, alignItems: "center" }}>
                {removedRoot && (
                  <div className="removed-root-notice">
                    <p>
                      {t(
                        "The imported folder {path} was removed, and {count} items from it are in the Trash.",
                        { path: removedRoot.root_path, count: removedRoot.restorable_count },
                      )}
                    </p>
                    <button
                      className="btn btn-primary"
                      disabled={restoringRoot}
                      onClick={async () => {
                        setRestoringRoot(true);
                        await bulkRestoreMedia(removedRoot.trashed_media_ids);
                        setRestoringRoot(false);
                        load();
                      }}
                    >
                      {restoringRoot ? t("Restoring…") : t("Restore these items")}
                    </button>
                  </div>
                )}
                <ImportFolderForm onImported={load} />
              </div>
            ) : undefined
          }
        />
      )}

      {pageItems !== null && pageItems.length > 0 && viewMode === "grid" && (
        <div
          ref={pageMode === "virtual" ? virtualViewportRef : undefined}
          className={pageMode === "virtual" ? "library-virtual-viewport" : undefined}
          onScroll={
            pageMode === "virtual"
              ? (e) => setVirtualScrollTop(e.currentTarget.scrollTop)
              : undefined
          }
        >
          {virtualWindow && virtualWindow.topSpacerHeight > 0 && (
            <div style={{ height: virtualWindow.topSpacerHeight }} aria-hidden="true" />
          )}
          <div className="library-grid">
            {pageItems.map((item, index) => (
              <MediaCard
                key={item.id}
                media={item}
                onSelect={onSelectMedia}
                selectable={selectMode}
                selected={selectedIds.has(item.id)}
                onToggleSelect={toggleSelected}
                rankBadge={
                  showRankBadges
                    ? rankFor((virtualWindow?.startIndex ?? 0) + index)
                    : undefined
                }
              />
            ))}
          </div>
          {virtualWindow && virtualWindow.bottomSpacerHeight > 0 && (
            <div style={{ height: virtualWindow.bottomSpacerHeight }} aria-hidden="true" />
          )}
        </div>
      )}

      {pageItems !== null && pageItems.length > 0 && viewMode === "table" && (
        <div
          ref={pageMode === "virtual" ? virtualViewportRef : undefined}
          className={
            pageMode === "virtual"
              ? "library-table-wrap library-virtual-viewport"
              : "library-table-wrap"
          }
          onScroll={
            pageMode === "virtual"
              ? (e) => setVirtualScrollTop(e.currentTarget.scrollTop)
              : undefined
          }
        >
          <table className="library-table">
            <thead>
              <tr>
                {selectMode && <th style={{ width: 36 }} />}
                {showRankBadges && <th>#</th>}
                <th>{t("Title")}</th>
                <th>{t("Type")}</th>
                <th>{t("Year")}</th>
                <th>{t("Rating")}</th>
                <th>{t("Marks")}</th>
                <th>{t("Updated")}</th>
              </tr>
            </thead>
            <tbody>
              {virtualWindow && virtualWindow.topSpacerHeight > 0 && (
                <tr aria-hidden="true">
                  <td colSpan={8} style={{ height: virtualWindow.topSpacerHeight, padding: 0, border: "none" }} />
                </tr>
              )}
              {pageItems.map((item, index) => (
                <TableRow
                  key={item.id}
                  item={item}
                  rank={
                    showRankBadges
                      ? rankFor((virtualWindow?.startIndex ?? 0) + index)
                      : undefined
                  }
                  selectMode={selectMode}
                  selected={selectedIds.has(item.id)}
                  onToggleSelect={toggleSelected}
                  onSelectMedia={onSelectMedia}
                />
              ))}
              {virtualWindow && virtualWindow.bottomSpacerHeight > 0 && (
                <tr aria-hidden="true">
                  <td colSpan={8} style={{ height: virtualWindow.bottomSpacerHeight, padding: 0, border: "none" }} />
                </tr>
              )}
            </tbody>
          </table>
        </div>
      )}

      {totalCount > 0 && pageMode !== "virtual" && (
        <Pagination page={page} totalPages={totalPages} onChange={changePage} />
      )}
    </div>
  );
}
