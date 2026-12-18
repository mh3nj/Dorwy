import {
  ArrowLeft,
  Bookmark as BookmarkIcon,
  Check,
  Copy,
  File as FileIcon,
  Heart,
  MessageSquare,
  Mic2,
  Pencil,
  Pin,
  Play,
  Star,
  Trash2,
  Users,
  X,
} from "lucide-react";
import { useCallback, useEffect, useState, type ChangeEvent, type FormEvent } from "react";
import {
  addAttachment,
  addBookmark,
  addGenre,
  addLyrics,
  addMediaToCollection,
  addNote,
  addPerson,
  addRating,
  createFranchise,
  findRelatedMedia,
  getLatestLyrics,
  getMedia,
  getOrCreateUuid,
  getRatingHistory,
  getMediaFiles,
  listAttachments,
  listBookmarks,
  listCollections,
  listCollectionsForMedia,
  listFranchises,
  listGenresForMedia,
  listNotes,
  openFileInDefaultApp,
  listPeopleForMedia,
  listTagsForMedia,
  listTimeline,
  recordWatchSession,
  removeAttachment,
  removeGenre,
  removeMediaFromCollection,
  removePerson,
  renameMedia,
  setMediaFranchise,
  tagMedia,
  toggleFavorite,
  togglePinned,
  trashMedia,
  untagMedia,
  type RelatedMediaItem,
} from "@/lib/tauri";
import {
  formatDateTime,
  formatRuntime,
  formatYear,
  initials,
  mediaTypeLabel,
} from "@/lib/format";
import { useI18n } from "@/i18n";
import { localImageSrc } from "@/lib/assets";
import { ArtworkPanel } from "@/components/ArtworkPanel";
import { BacklinksPanel } from "@/components/BacklinksPanel";
import { ExportPanel } from "@/components/ExportPanel";
import { InsightsPanel } from "@/components/InsightsPanel";
import { FavoriteScenesPanel } from "@/components/FavoriteScenesPanel";
import { GalleryPanel } from "@/components/GalleryPanel";
import { JournalPanel } from "@/components/JournalPanel";
import { MetadataPanel } from "@/components/MetadataPanel";
import { NoteThread } from "@/components/NoteThread";
import { QuotesPanel } from "@/components/QuotesPanel";
import { RatingStars } from "@/components/RatingStars";
import { SnapshotsPanel } from "@/components/SnapshotsPanel";
import type {
  Attachment,
  Bookmark,
  Collection,
  Franchise,
  Genre,
  Lyrics,
  MediaFileInfo,
  MediaItem,
  Note,
  Person,
  Rating,
  Tag,
  TimelineEvent,
} from "@/types/media";

interface MediaDetailViewProps {
  mediaId: number;
  onBack: () => void;
  onSelectMedia?: (mediaId: number) => void;
}

type Tab =
  | "overview"
  | "metadata"
  | "gallery"
  | "timeline"
  | "notes"
  | "journal"
  | "quotes"
  | "snapshots"
  | "ratings"
  | "tags"
  | "collections"
  | "bookmarks"
  | "relationships"
  | "links"
  | "insights"
  | "attachments"
  | "lyrics";

const MUSIC_TYPES = new Set(["music", "album", "single", "ep", "music_video"]);

const TIMELINE_ICONS: Record<string, typeof Star> = {
  rating: Star,
  comment: MessageSquare,
  bookmark: BookmarkIcon,
  milestone: Star,
};

// Raw backend values stay in English; these are only the display labels.
const TIMELINE_LABELS: Record<string, string> = {
  rating: "Rating",
  comment: "Comment",
  bookmark: "Bookmark",
  milestone: "Milestone",
};

const ROLE_OPTIONS = ["director", "actor", "artist", "author", "narrator", "composer", "other"];

const ROLE_LABELS: Record<string, string> = {
  director: "Director",
  actor: "Actor",
  artist: "Artist",
  author: "Author",
  narrator: "Narrator",
  composer: "Composer",
  other: "Other",
};

const ATTACHMENT_TYPE_OPTIONS = ["image", "markdown", "pdf", "text", "subtitle", "lyrics", "other"];

const ATTACHMENT_TYPE_LABELS: Record<string, string> = {
  image: "Image",
  markdown: "Markdown",
  pdf: "PDF",
  text: "Text",
  subtitle: "Subtitle",
  lyrics: "Lyrics",
  other: "Other",
};

/**
 * The media page. Overview, Metadata, Gallery, Timeline, Notes, Journal,
 * Quotes, Snapshots, Ratings, Tags, Collections, Bookmarks,
 * Relationships (people + genres), Attachments and Lyrics are all wired
 * up end to end against real backend commands.
 */
export function MediaDetailView({ mediaId, onBack, onSelectMedia }: MediaDetailViewProps) {
  const { t } = useI18n();
  const [media, setMedia] = useState<MediaItem | null>(null);
  const [notes, setNotes] = useState<Note[]>([]);
  const [ratings, setRatings] = useState<Rating[]>([]);
  const [timeline, setTimeline] = useState<TimelineEvent[]>([]);
  const [tags, setTags] = useState<Tag[]>([]);
  const [mediaCollections, setMediaCollections] = useState<Collection[]>([]);
  const [allCollections, setAllCollections] = useState<Collection[]>([]);
  const [bookmarks, setBookmarks] = useState<Bookmark[]>([]);
  const [people, setPeople] = useState<Person[]>([]);
  const [genres, setGenres] = useState<Genre[]>([]);
  const [attachments, setAttachments] = useState<Attachment[]>([]);
  const [latestLyrics, setLatestLyrics] = useState<Lyrics | null>(null);
  const [franchises, setFranchises] = useState<Franchise[]>([]);
  const [mediaFiles, setMediaFiles] = useState<MediaFileInfo[]>([]);
  const [relatedMedia, setRelatedMedia] = useState<RelatedMediaItem[]>([]);
  const [playingFileId, setPlayingFileId] = useState<number | null>(null);
  const [playMessage, setPlayMessage] = useState<string | null>(null);
  const [markingWatched, setMarkingWatched] = useState(false);
  const [newFranchiseName, setNewFranchiseName] = useState("");

  useEffect(() => {
    if (!playMessage) return;
    const timer = window.setTimeout(() => setPlayMessage(null), 2000);
    return () => window.clearTimeout(timer);
  }, [playMessage]);

  // Inline-rename state. This MUST live with the other hooks above the
  // `if (!media)` early return below, hooks declared after a
  // conditional return change the hook count between renders (loading
  // vs loaded) and crash React with "Rendered more hooks than during
  // the previous render", taking the whole window down to a blank
  // screen exactly when a media item finishes loading.
  const [renaming, setRenaming] = useState(false);
  const [titleDraft, setTitleDraft] = useState("");
  const [loadFailed, setLoadFailed] = useState(false);
  const [entityUuid, setEntityUuid] = useState<string | null>(null);
  const [uuidCopied, setUuidCopied] = useState(false);
  const [timelineFilter, setTimelineFilter] = useState<string>("all");

  const [tab, setTab] = useState<Tab>("overview");
  const [noteDraft, setNoteDraft] = useState("");
  const [ratingDraft, setRatingDraft] = useState(8);
  const [tagDraft, setTagDraft] = useState("");
  const [collectionToAdd, setCollectionToAdd] = useState("");
  const [bookmarkTimestampDraft, setBookmarkTimestampDraft] = useState(0);
  const [bookmarkNoteDraft, setBookmarkNoteDraft] = useState("");
  const [personNameDraft, setPersonNameDraft] = useState("");
  const [personRoleDraft, setPersonRoleDraft] = useState(ROLE_OPTIONS[0]);
  const [genreDraft, setGenreDraft] = useState("");
  const [attachmentPathDraft, setAttachmentPathDraft] = useState("");
  const [attachmentNameDraft, setAttachmentNameDraft] = useState("");
  const [attachmentTypeDraft, setAttachmentTypeDraft] = useState(ATTACHMENT_TYPE_OPTIONS[0]);
  const [lyricsDraft, setLyricsDraft] = useState("");

  const load = useCallback(async () => {
    const [
      mediaResult,
      notesResult,
      ratingsResult,
      timelineResult,
      tagsResult,
      mediaCollectionsResult,
      allCollectionsResult,
      bookmarksResult,
      peopleResult,
      genresResult,
      attachmentsResult,
      lyricsResult,
      franchisesResult,
      filesResult,
      uuidResult,
      relatedResult,
    ] = await Promise.all([
      getMedia(mediaId),
      listNotes(mediaId),
      getRatingHistory(mediaId),
      listTimeline(mediaId),
      listTagsForMedia(mediaId),
      listCollectionsForMedia(mediaId),
      listCollections(),
      listBookmarks(mediaId),
      listPeopleForMedia(mediaId),
      listGenresForMedia(mediaId),
      listAttachments(mediaId),
      getLatestLyrics(mediaId),
      listFranchises(),
      getMediaFiles(mediaId),
      getOrCreateUuid("media", mediaId),
      findRelatedMedia(mediaId, 6),
    ]);
    setMedia(mediaResult);
    if (!mediaResult) setLoadFailed(true);
    setNotes(notesResult ?? []);
    setRatings(ratingsResult ?? []);
    setTimeline(timelineResult ?? []);
    setTags(tagsResult ?? []);
    setMediaCollections(mediaCollectionsResult ?? []);
    setAllCollections(allCollectionsResult ?? []);
    setBookmarks(bookmarksResult ?? []);
    setPeople(peopleResult ?? []);
    setGenres(genresResult ?? []);
    setAttachments(attachmentsResult ?? []);
    setLatestLyrics(lyricsResult ?? null);
    setFranchises(franchisesResult ?? []);
    setMediaFiles(filesResult ?? []);
    setEntityUuid(uuidResult);
    setRelatedMedia(relatedResult ?? []);
  }, [mediaId]);

  useEffect(() => {
    load();
  }, [load]);

  useEffect(() => {
    function handleMediaAction(event: Event) {
      const action = (event as CustomEvent<{ action?: Tab }>).detail?.action;
      if (action === "notes" || action === "bookmarks" || action === "timeline" || action === "journal") {
        setTab(action);
      }
    }
    window.addEventListener("dorwy:media-action", handleMediaAction);
    return () => window.removeEventListener("dorwy:media-action", handleMediaAction);
  }, []);

  if (!media) {
    return (
      <div className="media-detail">
        <button className="btn btn-secondary media-detail-back" onClick={onBack}>
          <ArrowLeft size={15} /> {t("Back")}
        </button>
        {loadFailed ? (
          <p className="view-subheading">
            {t(
              "Couldn't load this item. The backend call failed. Check the console (F12) for the exact error.",
            )}
          </p>
        ) : (
          <div className="media-detail-skeleton" aria-busy="true" aria-label={t("Loading...")}>
            <div className="media-detail-skeleton-hero" />
            <div className="media-detail-skeleton-tabs" />
            <div className="media-detail-skeleton-body" />
          </div>
        )}
      </div>
    );
  }

  async function handleFavorite() {
    const updated = await toggleFavorite(mediaId);
    if (updated) setMedia(updated);
  }

  async function handlePin() {
    const updated = await togglePinned(mediaId);
    if (updated) setMedia(updated);
  }

  // Playback hand-off: hand the file to the OS shell and let the user's
  // own file-type association decide the app (Dorwy has no player of
  // its own). fileId omitted = the item's primary file.
  async function handlePlayFile(fileId?: number) {
    if (playingFileId !== null) return;
    setPlayingFileId(fileId ?? 0);
    const result = await openFileInDefaultApp(mediaId, fileId);
    setPlayingFileId(null);
    setPlayMessage(
      result
        ? t("Opening {file} in your default player…", {
            file: result.opened_path.split(/[\\/]/).pop() ?? result.opened_path,
          })
        : t(
            "Couldn't open the file. It may have been moved or deleted. Run Health → Verify media files to refresh the library.",
          ),
    );
  }

  function startRename() {
    if (!media) return;
    setTitleDraft(media.title);
    setRenaming(true);
  }

  async function handleRename(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const trimmed = titleDraft.trim();
    if (!trimmed) return;
    const updated = await renameMedia(mediaId, trimmed);
    if (updated) setMedia(updated);
    setRenaming(false);
  }

  async function handleTrash() {
    if (!window.confirm(t('Move "{title}" to Trash? You can restore it later from the Trash view.', { title: media?.title ?? "" })))
      return;
    await trashMedia(mediaId);
    onBack();
  }

  async function handleAddNote(event: FormEvent) {
    event.preventDefault();
    if (!noteDraft.trim()) return;
    await addNote(mediaId, noteDraft.trim());
    setNoteDraft("");
    load();
  }

  async function handleAddRating(event: FormEvent) {
    event.preventDefault();
    await addRating(mediaId, ratingDraft);
    load();
  }

  async function handleAddTag(event: FormEvent) {
    event.preventDefault();
    if (!tagDraft.trim()) return;
    await tagMedia(mediaId, tagDraft.trim());
    setTagDraft("");
    load();
  }

  async function handleRemoveTag(tagName: string) {
    await untagMedia(mediaId, tagName);
    load();
  }

  async function handleAddToCollection(event: FormEvent) {
    event.preventDefault();
    const collectionId = Number(collectionToAdd);
    if (!collectionId) return;
    await addMediaToCollection(mediaId, collectionId);
    setCollectionToAdd("");
    load();
  }

  async function handleRemoveFromCollection(collectionId: number) {
    await removeMediaFromCollection(mediaId, collectionId);
    load();
  }

  async function handleAddBookmark(event: FormEvent) {
    event.preventDefault();
    await addBookmark(mediaId, bookmarkTimestampDraft, {
      note: bookmarkNoteDraft.trim() || undefined,
      isContinueMarker: true,
    });
    setBookmarkNoteDraft("");
    load();
  }

  async function handleAddPerson(event: FormEvent) {
    event.preventDefault();
    if (!personNameDraft.trim()) return;
    await addPerson(mediaId, personNameDraft.trim(), personRoleDraft);
    setPersonNameDraft("");
    load();
  }

  async function handleRemovePerson(personName: string, role: string) {
    await removePerson(mediaId, personName, role);
    load();
  }

  async function handleAddGenre(event: FormEvent) {
    event.preventDefault();
    if (!genreDraft.trim()) return;
    await addGenre(mediaId, genreDraft.trim());
    setGenreDraft("");
    load();
  }

  async function handleRemoveGenre(genreName: string) {
    await removeGenre(mediaId, genreName);
    load();
  }

  async function handleAddAttachment(event: FormEvent) {
    event.preventDefault();
    if (!attachmentPathDraft.trim() || !attachmentNameDraft.trim()) return;
    await addAttachment(mediaId, attachmentPathDraft.trim(), attachmentNameDraft.trim(), attachmentTypeDraft);
    setAttachmentPathDraft("");
    setAttachmentNameDraft("");
    load();
  }

  async function handleRemoveAttachment(attachmentId: number) {
    await removeAttachment(attachmentId);
    load();
  }

  async function handleAddLyrics(event: FormEvent) {
    event.preventDefault();
    if (!lyricsDraft.trim()) return;
    await addLyrics(mediaId, lyricsDraft.trim());
    setLyricsDraft("");
    load();
  }

  async function handleSetFranchise(event: ChangeEvent<HTMLSelectElement>) {
    const value = event.target.value;
    const updated = await setMediaFranchise(mediaId, value ? Number(value) : null);
    if (updated) setMedia(updated);
  }

  async function handleCreateFranchise(event: FormEvent) {
    event.preventDefault();
    if (!newFranchiseName.trim()) return;
    const franchise = await createFranchise(newFranchiseName.trim());
    setNewFranchiseName("");
    if (franchise) {
      const updated = await setMediaFranchise(mediaId, franchise.id);
      if (updated) setMedia(updated);
      load();
    }
  }

  async function handleMarkWatched() {
    setMarkingWatched(true);
    await recordWatchSession(mediaId, new Date().toISOString(), { completionPercentage: 100 });
    setMarkingWatched(false);
    load();
  }

  const metaLine = [
    mediaTypeLabel(media.media_type),
    formatYear(media.release_date),
    formatRuntime(media.runtime_seconds),
  ]
    .filter(Boolean)
    .join(" · ");

  const availableCollections = allCollections.filter(
    (collection) => !mediaCollections.some((existing) => existing.id === collection.id),
  );
  const isMusic = MUSIC_TYPES.has(media.media_type);

  const tabList: [Tab, string, Record<string, string | number>?][] = [
    ["overview", "Overview"],
    ["metadata", "Metadata"],
    ["gallery", "Gallery"],
    ["quotes", "Quotes"],
    ["timeline", "Timeline ({count})", { count: timeline.length }],
    ["notes", "Notes ({count})", { count: notes.length }],
    ["journal", "Journal"],
    ["snapshots", "Snapshots"],
    ["ratings", "Ratings ({count})", { count: ratings.length }],
    ["bookmarks", "Bookmarks ({count})", { count: bookmarks.length }],
    ["relationships", "People ({count})", { count: people.length + genres.length }],
    ["links", "Links"],
    ["insights", "Insights"],
    ["collections", "Collections ({count})", { count: mediaCollections.length }],
    ["tags", "Tags ({count})", { count: tags.length }],
    ["attachments", "Attachments ({count})", { count: attachments.length }],
  ];
  if (isMusic) {
    tabList.push(["lyrics", "Lyrics"]);
  }

  const backdropUrl = localImageSrc(media.backdrop_path ?? undefined);
  const posterUrl = localImageSrc(media.poster_path ?? undefined);
  const detailYear = formatYear(media.release_date);

  return (
    <div className="media-detail">
      <div className="media-detail-topbar">
        <button className="btn btn-secondary media-detail-back" onClick={onBack}>
          <ArrowLeft size={15} /> {t("Back")}
        </button>
      </div>

      <section className="media-detail-hero">
        {backdropUrl && (
          <div
            className="media-detail-backdrop"
            style={{ backgroundImage: `url(${backdropUrl})` }}
            aria-hidden="true"
          />
        )}
        <div className="media-detail-header">
          <div className="media-detail-poster">
            {posterUrl ? (
              <img src={posterUrl} alt="" />
            ) : (
              <div className="media-detail-folio" aria-hidden="true">
                <span className="media-detail-folio-frame" />
                <span className="media-detail-folio-monogram">{initials(media.title)}</span>
                <span className="media-detail-folio-foot">
                  {[mediaTypeLabel(media.media_type), detailYear].filter(Boolean).join(" · ")}
                </span>
              </div>
            )}
          </div>

          <div className="media-detail-info">
            {renaming ? (
              <form className="import-form-row" onSubmit={handleRename}>
                <input
                  className="input"
                  type="text"
                  value={titleDraft}
                  autoFocus
                  onChange={(event) => setTitleDraft(event.target.value)}
                  onKeyDown={(event) => {
                    if (event.key === "Escape") setRenaming(false);
                  }}
                />
                <button className="icon-btn" type="submit" aria-label={t("Save title")}>
                  <Check size={16} />
                </button>
                <button
                  className="icon-btn"
                  type="button"
                  aria-label={t("Cancel rename")}
                  onClick={() => setRenaming(false)}
                >
                  <X size={16} />
                </button>
              </form>
            ) : (
              <h1 className="media-detail-title-row">
                <span>{media.title}</span>
                <button
                  className="icon-btn media-detail-rename-btn"
                  aria-label={t("Rename")}
                  onClick={startRename}
                >
                  <Pencil size={14} />
                </button>
              </h1>
            )}

            {(metaLine || media.current_rating != null || genres.length > 0 || tags.length > 0 || entityUuid) && (
              <div className="media-detail-meta-strip">
                {metaLine && <span>{metaLine}</span>}
                {media.current_rating != null && (
                  <>
                    {metaLine && <span aria-hidden="true">·</span>}
                    <span className="media-detail-rating">★ {media.current_rating.toFixed(1)}</span>
                  </>
                )}
                {genres.map((g) => (
                  <span key={`genre-${g.id}`} className="media-detail-taxonomy">
                    <span aria-hidden="true">·</span> {g.name}
                  </span>
                ))}
                {tags.map((tag) => (
                  <span key={`tag-${tag.id}`} className="media-detail-taxonomy">
                    <span aria-hidden="true">·</span> #{tag.name}
                  </span>
                ))}
                {entityUuid && (
                  <button
                    type="button"
                    className="media-uuid-btn"
                    title={entityUuid}
                    onClick={() => {
                      navigator.clipboard?.writeText(entityUuid);
                      setUuidCopied(true);
                      window.setTimeout(() => setUuidCopied(false), 1600);
                    }}
                  >
                    {uuidCopied ? <Check size={11} /> : <Copy size={11} />}
                    <span>{uuidCopied ? t("Copied") : entityUuid.slice(0, 8)}</span>
                  </button>
                )}
              </div>
            )}

            <div className="media-detail-actions">
              {mediaFiles.length > 0 && (
                <button
                  className="btn btn-primary"
                  onClick={() => handlePlayFile()}
                  disabled={playingFileId !== null}
                  title={mediaFiles[0].absolute_path}
                >
                  <Play size={14} fill="currentColor" />
                  {playingFileId === 0 ? t("Opening…") : t("Play in default player")}
                </button>
              )}
              <button
                className="icon-btn"
                aria-pressed={media.favorite === 1}
                aria-label={t("Toggle favorite")}
                onClick={handleFavorite}
              >
                <Heart size={16} fill={media.favorite === 1 ? "currentColor" : "none"} />
              </button>
              <button
                className="icon-btn"
                aria-pressed={media.pinned === 1}
                aria-label={t("Toggle pinned")}
                onClick={handlePin}
              >
                <Pin size={16} fill={media.pinned === 1 ? "currentColor" : "none"} />
              </button>
              <button
                className="icon-btn"
                aria-label={t("Move to trash")}
                title={t("Move to Trash")}
                onClick={handleTrash}
              >
                <Trash2 size={16} />
              </button>
            </div>
          </div>
        </div>
      </section>

      <div className="media-detail-tabs" role="tablist">
        {tabList.map(([key, label, vars]) => (
          <button
            key={key}
            role="tab"
            className="media-detail-tab"
            data-active={tab === key}
            onClick={() => setTab(key)}
          >
            {t(label, vars)}
          </button>
        ))}
      </div>

      <div className="media-detail-tab-content">
        {tab === "overview" && (
          <div>
            <p className="media-detail-description">
              {media.description ||
                t("No description yet. Metadata lookup isn't available in this build, so add one yourself or leave a note instead.")}
            </p>

            {playMessage && <p className="view-subheading">{playMessage}</p>}

            <div className="stacked-form-inline" style={{ display: "flex", gap: 12, marginTop: 20, alignItems: "center" }}>
              <button className="btn btn-secondary" onClick={handleMarkWatched} disabled={markingWatched}>
                {markingWatched ? t("Marking...") : t("Mark as watched")}
              </button>

              <label className="view-subheading" htmlFor="franchise-select" style={{ marginLeft: 12 }}>
                {t("Franchise")}
              </label>
              <select
                id="franchise-select"
                className="input"
                style={{ width: 220 }}
                value={media.franchise_id ?? ""}
                onChange={handleSetFranchise}
              >
                <option value="">{t("None")}</option>
                {franchises.map((franchise) => (
                  <option key={franchise.id} value={franchise.id}>
                    {franchise.name}
                  </option>
                ))}
              </select>

              <form onSubmit={handleCreateFranchise} style={{ display: "flex", gap: 8 }}>
                <input
                  className="input"
                  style={{ width: 160 }}
                  placeholder={t("New franchise...")}
                  value={newFranchiseName}
                  onChange={(event) => setNewFranchiseName(event.target.value)}
                />
                <button className="btn btn-secondary" type="submit" disabled={!newFranchiseName.trim()}>
                  {t("Create & assign")}
                </button>
              </form>
            </div>

            <ExportPanel mediaId={mediaId} />

            {mediaFiles.length > 1 && (
              <div style={{ marginTop: 20 }}>
                <h3 className="view-subheading" style={{ marginBottom: 8 }}>
                  {t("Files ({count})", { count: mediaFiles.length })}
                </h3>
                <ul className="rating-history">
                  {mediaFiles.map((file) => (
                    <li key={file.id} className="card">
                      <div className="rating-history-row">
                        <FileIcon size={14} />
                        <span
                          className="note-item-meta"
                          style={{ flex: 1, overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap" }}
                          title={file.absolute_path}
                        >
                          {file.absolute_path.split(/[\\/]/).pop() ?? file.absolute_path}
                        </span>
                        {file.missing_since && <span className="chip">{t("missing")}</span>}
                        <button
                          className="btn btn-secondary"
                          disabled={playingFileId !== null}
                          onClick={() => handlePlayFile(file.id)}
                        >
                          <Play size={13} /> {t("Play")}
                        </button>
                      </div>
                    </li>
                  ))}
                </ul>
              </div>
            )}

            {relatedMedia.length > 0 && (
              <div className="related-media-section">
                <h3 className="view-subheading">{t("Similar in your archive")}</h3>
                <div className="related-media-grid">
                  {relatedMedia.map((item) => (
                    <button
                      key={item.media_id}
                      type="button"
                      className="related-media-card"
                      onClick={() => onSelectMedia?.(item.media_id)}
                    >
                      <div className="related-media-card-head">
                        <span className="related-media-title">{item.title}</span>
                        <span className="topbar-search-score">
                          {Math.round(Math.min(1, Math.max(0, item.similarity)) * 100)}%
                        </span>
                      </div>
                      <span className="muted" style={{ fontSize: "var(--text-xs)" }}>
                        {mediaTypeLabel(item.media_type)}
                      </span>
                      {item.reasons.length > 0 && (
                        <div className="related-media-reasons">
                          {item.reasons.slice(0, 3).map((reason) => (
                            <span key={reason} className="related-media-reason">
                              {reason}
                            </span>
                          ))}
                        </div>
                      )}
                    </button>
                  ))}
                </div>
              </div>
            )}
          </div>
        )}

        {tab === "metadata" && (
          <div className="metadata-tab">
            <div className="artwork-panel-row">
              <ArtworkPanel mediaId={mediaId} artworkType="poster" label={t("Poster")} onFavoriteChanged={load} />
              <ArtworkPanel
                mediaId={mediaId}
                artworkType="backdrop"
                label={t("Backdrop")}
                onFavoriteChanged={load}
              />
            </div>
            <MetadataPanel media={media} onFieldUpdated={load} />
          </div>
        )}

        {tab === "gallery" && (
          <div className="gallery-tab">
            <GalleryPanel mediaId={mediaId} />
            <FavoriteScenesPanel mediaId={mediaId} />
          </div>
        )}

        {tab === "quotes" && <QuotesPanel mediaId={mediaId} />}

        {tab === "timeline" && (
          <div>
            {timeline.length === 0 ? (
              <p className="view-subheading">
                {t("Nothing here yet. Notes, ratings, and bookmarks show up in this timeline automatically, in order.")}
              </p>
            ) : (
              <>
                <div className="timeline-filter-bar">
                  <button
                    className="timeline-filter-btn"
                    data-active={timelineFilter === "all"}
                    onClick={() => setTimelineFilter("all")}
                  >
                    {t("All")} ({timeline.length})
                  </button>
                  {[...new Set(timeline.map((e) => e.event_type))].map((type) => (
                    <button
                      key={type}
                      className="timeline-filter-btn"
                      data-active={timelineFilter === type}
                      onClick={() => setTimelineFilter(type)}
                    >
                      {t(TIMELINE_LABELS[type] ?? type.replace(/_/g, " "))} (
                      {timeline.filter((e) => e.event_type === type).length})
                    </button>
                  ))}
                </div>
                <ol className="timeline">
                  {timeline
                    .filter((event) => timelineFilter === "all" || event.event_type === timelineFilter)
                    .map((event) => {
                      const Icon = TIMELINE_ICONS[event.event_type] ?? Star;
                      return (
                        <li key={event.id} className="timeline-event">
                          <span className="timeline-event-marker">
                            <Icon size={11} />
                          </span>
                          <div className="timeline-event-body">
                            <span className="timeline-event-type">
                              {t(TIMELINE_LABELS[event.event_type] ?? event.event_type.replace(/_/g, " "))}
                            </span>
                            <p className="timeline-event-meta">
                              {event.timestamp_seconds != null
                                ? t("at {time} · {date}", {
                                    time: formatRuntime(event.timestamp_seconds),
                                    date: formatDateTime(event.created_at),
                                  })
                                : formatDateTime(event.created_at)}
                            </p>
                          </div>
                        </li>
                      );
                    })}
                </ol>
              </>
            )}
          </div>
        )}

        {tab === "notes" && (
          <div>
            <form className="stacked-form" onSubmit={handleAddNote}>
              <textarea
                className="input"
                rows={3}
                placeholder={t("Write a note about this...")}
                value={noteDraft}
                onChange={(event) => setNoteDraft(event.target.value)}
              />
              <button className="btn btn-primary" type="submit" disabled={!noteDraft.trim()}>
                {t("Add note")}
              </button>
            </form>

            {notes.length === 0 ? (
              <p className="view-subheading">{t("No notes yet.")}</p>
            ) : (
              <ul className="note-list">
                {notes
                  .filter((note) => note.parent_note_id === null)
                  .map((note) => (
                    <NoteThread key={note.id} note={note} allNotes={notes} onChanged={load} />
                  ))}
              </ul>
            )}
          </div>
        )}

        {tab === "journal" && <JournalPanel mediaId={mediaId} />}

        {tab === "snapshots" && <SnapshotsPanel mediaId={mediaId} />}

        {tab === "ratings" && (
          <div>
            <form className="stacked-form stacked-form-inline" onSubmit={handleAddRating}>
              <label className="view-subheading" htmlFor="rating-input">
                {t("Overall rating (0–10)")}
              </label>
              <span
                onClick={(event) => {
                  // Keep the card-less form from doing anything odd;
                  // stars are self-contained.
                  event.stopPropagation();
                }}
              >
                <RatingStars
                  value={ratingDraft}
                  onChange={(value) => setRatingDraft(value)}
                  size={20}
                />
              </span>
              <input
                id="rating-input"
                className="input"
                type="number"
                min={0}
                max={10}
                step={0.5}
                style={{ width: 76 }}
                value={ratingDraft}
                onChange={(event) => setRatingDraft(Number(event.target.value))}
              />
              <button className="btn btn-primary" type="submit">
                {t("Save rating")}
              </button>
            </form>

            {ratings.length === 0 ? (
              <p className="view-subheading">
                {t("No ratings yet. Every rating you save is kept, and older ones are never overwritten.")}
              </p>
            ) : (
              <ul className="rating-history">
                {ratings.map((rating) => (
                  <li key={rating.id} className="card">
                    <div className="rating-history-row">
                      <span className="chip">★ {rating.overall ?? "-"}</span>
                      <span className="note-item-meta">
                        {formatDateTime(rating.rated_at)}
                      </span>
                    </div>
                    {rating.comment && <p>{rating.comment}</p>}
                  </li>
                ))}
              </ul>
            )}
          </div>
        )}

        {tab === "bookmarks" && (
          <div>
            <form className="stacked-form" onSubmit={handleAddBookmark}>
              <label className="view-subheading" htmlFor="bookmark-timestamp">
                {t("Timestamp (seconds)")}
              </label>
              <input
                id="bookmark-timestamp"
                className="input"
                type="number"
                min={0}
                value={bookmarkTimestampDraft}
                onChange={(event) => setBookmarkTimestampDraft(Number(event.target.value))}
              />
              <input
                className="input"
                placeholder={t("Optional note")}
                value={bookmarkNoteDraft}
                onChange={(event) => setBookmarkNoteDraft(event.target.value)}
              />
              <button className="btn btn-primary" type="submit">
                {t("Add bookmark & mark as Continue point")}
              </button>
            </form>

            {bookmarks.length === 0 ? (
              <p className="view-subheading">
                {t("No bookmarks yet. Add one to save a moment, or to set where Continue picks up.")}
              </p>
            ) : (
              <ul className="rating-history">
                {bookmarks.map((bookmark) => (
                  <li key={bookmark.id} className="card">
                    <div className="rating-history-row">
                      <span className="chip">{formatRuntime(bookmark.timestamp_seconds) || "0m"}</span>
                      {bookmark.is_continue_marker === 1 && (
                        <span className="chip">{t("Continue point")}</span>
                      )}
                      <span className="note-item-meta">
                        {formatDateTime(bookmark.created_at)}
                      </span>
                    </div>
                    {bookmark.note && <p>{bookmark.note}</p>}
                  </li>
                ))}
              </ul>
            )}
          </div>
        )}

        {tab === "relationships" && (
          <div>
            <h3 className="view-subheading" style={{ marginBottom: 8 }}>
              <Users size={13} style={{ verticalAlign: "-2px", marginRight: 4 }} />
              {t("People")}
            </h3>
            <form className="stacked-form stacked-form-inline" onSubmit={handleAddPerson}>
              <input
                className="input"
                placeholder={t("Name")}
                value={personNameDraft}
                onChange={(event) => setPersonNameDraft(event.target.value)}
              />
              <select
                className="input"
                value={personRoleDraft}
                onChange={(event) => setPersonRoleDraft(event.target.value)}
              >
                {ROLE_OPTIONS.map((role) => (
                  <option key={role} value={role}>
                    {t(ROLE_LABELS[role] ?? role)}
                  </option>
                ))}
              </select>
              <button className="btn btn-primary" type="submit" disabled={!personNameDraft.trim()}>
                {t("Add")}
              </button>
            </form>

            {people.length === 0 ? (
              <p className="view-subheading">{t("No cast or crew added yet.")}</p>
            ) : (
              <div className="tag-cloud">
                {people.map((person) => (
                  <span key={`${person.id}-${person.role}`} className="tag-pill">
                    {person.name}{" "}
                    <span className="tag-pill-count">
                      {t(ROLE_LABELS[person.role ?? ""] ?? person.role ?? "")}
                    </span>
                    <button
                      className="tag-pill-remove"
                      aria-label={t("Remove {name}", { name: person.name })}
                      onClick={() => handleRemovePerson(person.name, person.role ?? "")}
                    >
                      <X size={12} />
                    </button>
                  </span>
                ))}
              </div>
            )}

            <h3 className="view-subheading" style={{ margin: "20px 0 8px" }}>
              {t("Genres")}
            </h3>
            <form className="stacked-form stacked-form-inline" onSubmit={handleAddGenre}>
              <input
                className="input"
                placeholder={t("Add a genre")}
                value={genreDraft}
                onChange={(event) => setGenreDraft(event.target.value)}
              />
              <button className="btn btn-primary" type="submit" disabled={!genreDraft.trim()}>
                {t("Add")}
              </button>
            </form>

            {genres.length === 0 ? (
              <p className="view-subheading">{t("No genres added yet.")}</p>
            ) : (
              <div className="tag-cloud">
                {genres.map((genre) => (
                  <span key={genre.id} className="tag-pill">
                    {genre.name}
                    <button
                      className="tag-pill-remove"
                      aria-label={t("Remove genre {name}", { name: genre.name })}
                      onClick={() => handleRemoveGenre(genre.name)}
                    >
                      <X size={12} />
                    </button>
                  </span>
                ))}
              </div>
            )}
          </div>
        )}

        {tab === "links" && <BacklinksPanel mediaId={mediaId} />}

        {tab === "insights" && <InsightsPanel mediaId={mediaId} />}

        {tab === "collections" && (
          <div>
            <form className="stacked-form stacked-form-inline" onSubmit={handleAddToCollection}>
              <select
                className="input"
                value={collectionToAdd}
                onChange={(event) => setCollectionToAdd(event.target.value)}
              >
                <option value="">{t("Add to collection...")}</option>
                {availableCollections.map((collection) => (
                  <option key={collection.id} value={collection.id}>
                    {collection.name}
                  </option>
                ))}
              </select>
              <button className="btn btn-primary" type="submit" disabled={!collectionToAdd}>
                {t("Add")}
              </button>
            </form>

            {mediaCollections.length === 0 ? (
              <p className="view-subheading">{t("Not in any collection yet.")}</p>
            ) : (
              <div className="tag-cloud">
                {mediaCollections.map((collection) => (
                  <span key={collection.id} className="tag-pill">
                    {collection.name}
                    <button
                      className="tag-pill-remove"
                      aria-label={t("Remove from {name}", { name: collection.name })}
                      onClick={() => handleRemoveFromCollection(collection.id)}
                    >
                      <X size={12} />
                    </button>
                  </span>
                ))}
              </div>
            )}
          </div>
        )}

        {tab === "tags" && (
          <div>
            <form className="stacked-form stacked-form-inline" onSubmit={handleAddTag}>
              <input
                className="input"
                placeholder={t("Add a tag")}
                value={tagDraft}
                onChange={(event) => setTagDraft(event.target.value)}
              />
              <button className="btn btn-primary" type="submit" disabled={!tagDraft.trim()}>
                {t("Add")}
              </button>
            </form>

            {tags.length === 0 ? (
              <p className="view-subheading">{t("No tags yet.")}</p>
            ) : (
              <div className="tag-cloud">
                {tags.map((tag) => (
                  <span key={tag.id} className="tag-pill">
                    {tag.name}
                    <button
                      className="tag-pill-remove"
                      aria-label={t("Remove tag {name}", { name: tag.name })}
                      onClick={() => handleRemoveTag(tag.name)}
                    >
                      <X size={12} />
                    </button>
                  </span>
                ))}
              </div>
            )}
          </div>
        )}

        {tab === "attachments" && (
          <div>
            <form className="stacked-form" onSubmit={handleAddAttachment}>
              <input
                className="input"
                placeholder={t("Absolute path")}
                value={attachmentPathDraft}
                onChange={(event) => setAttachmentPathDraft(event.target.value)}
              />
              <div className="stacked-form-inline" style={{ display: "flex", gap: 8 }}>
                <input
                  className="input"
                  placeholder={t("Display name")}
                  value={attachmentNameDraft}
                  onChange={(event) => setAttachmentNameDraft(event.target.value)}
                />
                <select
                  className="input"
                  value={attachmentTypeDraft}
                  onChange={(event) => setAttachmentTypeDraft(event.target.value)}
                >
                  {ATTACHMENT_TYPE_OPTIONS.map((type) => (
                    <option key={type} value={type}>
                      {t(ATTACHMENT_TYPE_LABELS[type] ?? type)}
                    </option>
                  ))}
                </select>
              </div>
              <button
                className="btn btn-primary"
                type="submit"
                disabled={!attachmentPathDraft.trim() || !attachmentNameDraft.trim()}
              >
                {t("Add attachment")}
              </button>
            </form>

            {attachments.length === 0 ? (
              <p className="view-subheading">
                {t("No attachments yet. Screenshots, subtitle files, PDFs, anything that belongs with this item.")}
              </p>
            ) : (
              <ul className="rating-history">
                {attachments.map((attachment) => (
                  <li key={attachment.id} className="card">
                    <div className="rating-history-row">
                      <FileIcon size={14} />
                      <span style={{ fontWeight: "var(--weight-medium)" }}>{attachment.name}</span>
                      <span className="chip">
                        {t(
                          ATTACHMENT_TYPE_LABELS[attachment.attachment_type] ?? attachment.attachment_type,
                        )}
                      </span>
                      <button
                        className="tag-pill-remove"
                        aria-label={t("Remove {name}", { name: attachment.name })}
                        onClick={() => handleRemoveAttachment(attachment.id)}
                      >
                        <X size={14} />
                      </button>
                    </div>
                    <p className="note-item-meta">{attachment.path}</p>
                  </li>
                ))}
              </ul>
            )}
          </div>
        )}

        {tab === "lyrics" && isMusic && (
          <div>
            <form className="stacked-form" onSubmit={handleAddLyrics}>
              <textarea
                className="input"
                rows={6}
                placeholder={t("Paste or write lyrics...")}
                value={lyricsDraft}
                onChange={(event) => setLyricsDraft(event.target.value)}
              />
              <button className="btn btn-primary" type="submit" disabled={!lyricsDraft.trim()}>
                {t("Save lyrics")}
              </button>
            </form>

            {latestLyrics ? (
              <div className="card">
                <p style={{ whiteSpace: "pre-wrap" }}>{latestLyrics.content}</p>
              </div>
            ) : (
              <p className="view-subheading">
                <Mic2 size={13} style={{ verticalAlign: "-2px", marginRight: 4 }} />
                {t("No lyrics saved yet.")}
              </p>
            )}
          </div>
        )}
      </div>
    </div>
  );
}
