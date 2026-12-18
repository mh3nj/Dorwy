/**
 * Typed wrappers around `@tauri-apps/api`'s `invoke()`.
 *
 * Every function here maps 1:1 onto a `#[tauri::command]` in
 * `src-tauri/src/commands.rs`, which in turn maps 1:1 onto a command
 * in `backend/dorwy/cli.py`. Nothing outside this file should call
 * `invoke()` directly, components import from here so the untyped
 * boundary is crossed in exactly one place.
 *
 * Every call is wrapped so a missing Tauri context (e.g. running
 * `npm run dev` in a plain browser tab during UI work) fails softly
 * into an empty/void result instead of throwing through the UI, * mirroring Part 2's "failures should never crash the application".
 */

import type {
  Anniversary,
  ArtworkItem,
  ArtworkType,
  Attachment,
  AutomationAction,
  AutomationCondition,
  AutomationRule,
  AutomationRuleRun,
  AutomationRuleTestResult,
  AutomationScheduleConfig,
  AutomationTrigger,
  AutomationPriority,
  ActivityTimeline,
  BackupEntry,
  BackupValidationResult,
  BenchmarkReport,
  Bookmark,
  BulkActionResult,
  CacheBreakdown,
  Collection,
  CollectionInsights,
  CommandAlias,
  CommandUsage,
  BenchmarkResult,
  DailyDigestResult,
  DiagnosticSection,
  DiagnosticsReport,
  DiagnosticSnapshot,
  DeprecatedSettingInUse,
  DuplicateGroup,
  EditableField,
  EntityRef,
  EntityType,
  Franchise,
  FieldState,
  FieldStates,
  GalleryImage,
  Genre,
  GraphEdge,
  HealthHistoryDetail,
  HealthHistoryEntry,
  HealthReport,
  HealthScoreSummary,
  HistoryEntry,
  ImportRun,
  InsightsReportFormat,
  InsightsReportScope,
  IntegrityCheckResult,
  Job,
  JobLogEntry,
  JobPriority,
  JobStatus,
  LearningInsights,
  LibraryInsights,
  LibraryStats,
  LinkResolution,
  LogEntry,
  LogLevel,
  Lyrics,
  MaintenanceProfile,
  MediaItem,
  MediaFileInfo,
  MediaProfile,
  MediaType,
  OpenFileResult,
  MetadataHistoryEntry,
  MigrationHistoryEntry,
  MigrationPreview,
  MigrationReport,
  MigrationReportEntry,
  MissingMediaEntry,
  MovieInsights,
  MusicInsights,
  Note,
  NoteRevision,
  NotificationCategory,
  NotificationItem,
  NotificationPreferences,
  Person,
  PersonalImportanceScore,
  Plugin,
  PluginCapability,
  PluginCapabilityEntry,
  PluginError,
  PluginEventLogEntry,
  PluginManifest,
  PluginPermission,
  PluginRunResult,
  PluginState,
  ArchiveExportResult,
  ExportPackageResult,
  ImportMode,
  ImportSummary,
  PortabilityImportRun,
  PortabilitySubEntityType,
  Quote,
  QuoteRevision,
  QuietModeConfig,
  QuietModeWindow,
  Rating,
  RatingTrendPoint,
  RecentItem,
  RecoveryHistoryEntry,
  RecoveryRepairName,
  ReferenceValidationReport,
  ResourceLimits,
  ResourceUsage,
  RollbackExplanation,
  ExportFormat,
  FavoriteScene,
  JournalEntry,
  JournalEntryRevision,
  JournalEntryType,
  JournalMemory,
  LetterboxdImportSummary,
  ScanResult,
  SafeModeStatus,
  SearchResult,
  ShortcutConflict,
  ShortcutMap,
  Snapshot,
  SnapshotDiff,
  SnapshotSummary,
  SnapshotType,
  Tag,
  TagInsights,
  TimelineEvent,
  UndoRedoResult,
  UndoState,
  VerifyReport,
  VersionInfo,
  WatchSession,
  Workspace,
} from "@/types/media";

import { invoke as tauriInvoke } from "@tauri-apps/api/core";

import {
  clearInFlightRequest,
  getInFlightRequest,
  invalidateReadCache,
  isCacheableReadCommand,
  isMutatingCommand,
  makeCacheKey,
  peekReadCache,
  setInFlightRequest,
  writeReadCache,
} from "@/lib/queryCache";

/**
 * True inside the Tauri desktop shell (installed app or `tauri dev`).
 * The `__TAURI_INTERNALS__` bridge is injected by Tauri before any page
 * script runs; its absence means we're in a plain browser tab (e.g.
 * `npm run dev` served by server.ts), where the HTTP fallback applies.
 */
function isTauriRuntime(): boolean {
  return typeof window !== "undefined" && "__TAURI_INTERNALS__" in window;
}

async function safeInvoke<T>(command: string, args?: Record<string, unknown>): Promise<T | null> {
  if (isMutatingCommand(command)) {
    invalidateReadCache();
  } else if (isCacheableReadCommand(command)) {
    const cached = peekReadCache<T>(command, args);
    if (cached !== undefined) {
      return cached;
    }
    const key = makeCacheKey(command, args);
    const pending = getInFlightRequest<T | null>(key);
    if (pending) {
      return pending;
    }
  }

  const runFetch = (async (): Promise<T | null> => {
    try {
      let data: T | null;
      if (isTauriRuntime()) {
        // Desktop app: call the Rust #[tauri::command] directly over IPC.
        // There is no HTTP server in a packaged Tauri build, so the
        // /api/invoke fallback below only exists for browser development.
        data = ((await tauriInvoke<T>(command, args)) ?? null) as T | null;
      } else {
        const response = await fetch("/api/invoke", {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ command, args }),
        });
        if (!response.ok) {
          console.error(`[api:${command}] HTTP ${response.status}`);
          return null;
        }
        const payload = (await response.json()) as { ok: boolean; data?: T; error?: string };
        if (!payload.ok) {
          console.error(`[api:${command}]`, payload.error);
          return null;
        }
        data = (payload.data ?? null) as T | null;
      }
      if (isCacheableReadCommand(command) && data !== null) {
        writeReadCache(command, args, data);
      }
      return data;
    } catch (error) {
      console.error(`[api:${command}]`, error);
      return null;
    }
  })();

  if (isCacheableReadCommand(command)) {
    const key = makeCacheKey(command, args);
    setInFlightRequest(key, runFetch);
    try {
      return await runFetch;
    } finally {
      clearInFlightRequest(key);
    }
  }

  return runFetch;
}

export function initLibrary() {
  return safeInvoke<{ applied_migrations: { version: number; description: string }[] }>(
    "init_library",
  );
}

export function scanFolder(rootPath: string, mediaType: MediaType | string = "movie") {
  return safeInvoke<ScanResult>("scan_folder", { rootPath, mediaType });
}

export function listMedia(options: {
  mediaType?: MediaType;
  favoriteOnly?: boolean;
  pinnedOnly?: boolean;
  orderBy?: "sort_title" | "imported_at" | "updated_at" | "current_rating";
  limit?: number;
  offset?: number;
  minRating?: number;
  maxRating?: number;
} = {}) {
  return safeInvoke<MediaItem[]>("list_media", {
    mediaType: options.mediaType,
    favoriteOnly: options.favoriteOnly ?? false,
    pinnedOnly: options.pinnedOnly ?? false,
    orderBy: options.orderBy ?? "sort_title",
    limit: options.limit ?? 50,
    offset: options.offset ?? 0,
    minRating: options.minRating,
    maxRating: options.maxRating,
  });
}

/** Total rows behind the same filters listMedia applies, the paged
 * grid's "x of y" header and last-page number come from here. */
export function countMedia(options: {
  mediaType?: MediaType;
  favoriteOnly?: boolean;
  pinnedOnly?: boolean;
  minRating?: number;
  maxRating?: number;
} = {}) {
  return safeInvoke<number>("count_media", {
    mediaType: options.mediaType,
    favoriteOnly: options.favoriteOnly ?? false,
    pinnedOnly: options.pinnedOnly ?? false,
    minRating: options.minRating,
    maxRating: options.maxRating,
  });
}

export function getMedia(mediaId: number) {
  return safeInvoke<MediaItem>("get_media", { mediaId });
}

export function toggleFavorite(mediaId: number) {
  return safeInvoke<MediaItem>("toggle_favorite", { mediaId });
}

export function togglePinned(mediaId: number) {
  return safeInvoke<MediaItem>("toggle_pinned", { mediaId });
}

// Idempotent counterparts to the toggles above, automation rules
// (Part 9) use these internally so re-running a rule can never flip a
// value back and forth. Exposed here too since a "set" (vs "toggle")
// control is sometimes the more natural UI, e.g. a checkbox.
export function setFavorite(mediaId: number, value: boolean) {
  return safeInvoke<MediaItem>("set_favorite", { mediaId, value });
}

export function setPinned(mediaId: number, value: boolean) {
  return safeInvoke<MediaItem>("set_pinned", { mediaId, value });
}

export function setArchived(mediaId: number, value: boolean) {
  return safeInvoke<MediaItem>("set_archived", { mediaId, value });
}

export function setHidden(mediaId: number, value: boolean) {
  return safeInvoke<MediaItem>("set_hidden", { mediaId, value });
}

export function setCompleted(mediaId: number, completed: boolean) {
  return safeInvoke<MediaItem>("set_completed", { mediaId, completed });
}

export function addNote(mediaId: number, markdownContent: string, parentNoteId?: number, timestampSeconds?: number) {
  return safeInvoke<Note>("add_note", { mediaId, markdownContent, parentNoteId, timestampSeconds });
}

export function listNotes(mediaId: number) {
  return safeInvoke<Note[]>("list_notes", { mediaId });
}

/** Part 7: EDIT HISTORY, the previous text is archived automatically. */
export function editNote(noteId: number, markdownContent: string) {
  return safeInvoke<Note>("edit_note", { noteId, markdownContent });
}

export function getNoteRevisions(noteId: number) {
  return safeInvoke<NoteRevision[]>("get_note_revisions", { noteId });
}

export function restoreNoteRevision(noteId: number, revisionId: number) {
  return safeInvoke<Note>("restore_note_revision", { noteId, revisionId });
}

export function toggleNotePinned(noteId: number) {
  return safeInvoke<Note>("toggle_note_pinned", { noteId });
}

export function toggleNoteFavorite(noteId: number) {
  return safeInvoke<Note>("toggle_note_favorite", { noteId });
}

export function addRating(mediaId: number, overall: number, comment?: string) {
  return safeInvoke<Rating>("add_rating", { mediaId, overall, comment });
}

export function getRatingHistory(mediaId: number) {
  return safeInvoke<Rating[]>("get_rating_history", { mediaId });
}

export function getLatestRating(mediaId: number) {
  return safeInvoke<Rating | null>("get_latest_rating", { mediaId });
}

export function searchLibrary(query: string, limit = 25, offset = 0) {
  return safeInvoke<SearchResult[]>("search_library", { query, limit, offset });
}

/** Total matches a query has, live search shows "showing x of y". */
export function countSearch(query: string) {
  return safeInvoke<number>("count_search", { query });
}

export function getSetting(key: string) {
  return safeInvoke<string | null>("get_setting", { key });
}

export function setSetting(key: string, value: string) {
  return safeInvoke<null>("set_setting", { key, value });
}

// ---- Collections ----

export function createCollection(name: string, description?: string, parentCollectionId?: number) {
  return safeInvoke<Collection>("create_collection", {
    name,
    description,
    parentCollectionId,
  });
}

export function getCollection(collectionId: number) {
  return safeInvoke<Collection | null>("get_collection", { collectionId });
}

export function listCollections(parentCollectionId?: number) {
  return safeInvoke<Collection[]>("list_collections", { parentCollectionId });
}

export function addMediaToCollection(mediaId: number, collectionId: number) {
  return safeInvoke<null>("add_media_to_collection", { mediaId, collectionId });
}

export function removeMediaFromCollection(mediaId: number, collectionId: number) {
  return safeInvoke<null>("remove_media_from_collection", { mediaId, collectionId });
}

export function listCollectionMedia(collectionId: number) {
  return safeInvoke<MediaItem[]>("list_collection_media", { collectionId });
}

/** Total items in a collection, feeds the paged collection grid. */
export function countCollectionMedia(collectionId: number) {
  return safeInvoke<number>("count_collection_media", { collectionId });
}

export function listCollectionsForMedia(mediaId: number) {
  return safeInvoke<Collection[]>("list_collections_for_media", { mediaId });
}

// ---- Tags ----

export function tagMedia(mediaId: number, tagName: string) {
  return safeInvoke<Tag>("tag_media", { mediaId, tagName });
}

export function untagMedia(mediaId: number, tagName: string) {
  return safeInvoke<null>("untag_media", { mediaId, tagName });
}

export function listTagsForMedia(mediaId: number) {
  return safeInvoke<Tag[]>("list_tags_for_media", { mediaId });
}

export function listAllTags() {
  return safeInvoke<Tag[]>("list_all_tags");
}

export function listMediaByTag(tagName: string) {
  return safeInvoke<MediaItem[]>("list_media_by_tag", { tagName });
}

/** Total items tagged `tagName`, feeds the paged tag grid. */
export function countMediaByTag(tagName: string) {
  return safeInvoke<number>("count_media_by_tag", { tagName });
}

// ---- Bookmarks ----

export function addBookmark(
  mediaId: number,
  timestampSeconds: number,
  options: { name?: string; color?: string; note?: string; isContinueMarker?: boolean } = {},
) {
  return safeInvoke<Bookmark>("add_bookmark", {
    mediaId,
    timestampSeconds,
    name: options.name,
    color: options.color,
    note: options.note,
    isContinueMarker: options.isContinueMarker ?? false,
  });
}

export function listBookmarks(mediaId: number) {
  return safeInvoke<Bookmark[]>("list_bookmarks", { mediaId });
}

export function touchBookmark(bookmarkId: number) {
  return safeInvoke<Bookmark>("touch_bookmark", { bookmarkId });
}

export function listContinueBookmarks() {
  return safeInvoke<Bookmark[]>("list_continue_bookmarks");
}

export function listAllBookmarks() {
  return safeInvoke<Bookmark[]>("list_all_bookmarks");
}

// ---- Timeline ----

export function listTimeline(mediaId: number, eventTypes?: TimelineEvent["event_type"][]) {
  return safeInvoke<TimelineEvent[]>("list_timeline", { mediaId, eventTypes });
}

// ---- Relationships: people & genres ----

export function addPerson(
  mediaId: number,
  personName: string,
  role: string,
  characterName?: string,
) {
  return safeInvoke<Person>("add_person", { mediaId, personName, role, characterName });
}

export function removePerson(mediaId: number, personName: string, role: string) {
  return safeInvoke<null>("remove_person", { mediaId, personName, role });
}

export function listPeopleForMedia(mediaId: number) {
  return safeInvoke<Person[]>("list_people_for_media", { mediaId });
}

export function listMediaByPerson(personName: string) {
  return safeInvoke<MediaItem[]>("list_media_by_person", { personName });
}

export function addGenre(mediaId: number, genreName: string) {
  return safeInvoke<Genre>("add_genre", { mediaId, genreName });
}

export function removeGenre(mediaId: number, genreName: string) {
  return safeInvoke<null>("remove_genre", { mediaId, genreName });
}

export function listGenresForMedia(mediaId: number) {
  return safeInvoke<Genre[]>("list_genres_for_media", { mediaId });
}

export function listMediaByGenre(genreName: string) {
  return safeInvoke<MediaItem[]>("list_media_by_genre", { genreName });
}

// ---- Watch history ----

export function recordWatchSession(
  mediaId: number,
  startedAt: string,
  options: { finishedAt?: string; completionPercentage?: number; playerUsed?: string } = {},
) {
  return safeInvoke<WatchSession>("record_watch_session", {
    mediaId,
    startedAt,
    finishedAt: options.finishedAt,
    completionPercentage: options.completionPercentage,
    playerUsed: options.playerUsed,
  });
}

export function getWatchHistory(mediaId: number) {
  return safeInvoke<WatchSession[]>("get_watch_history", { mediaId });
}

export function listRecentlyWatched() {
  return safeInvoke<WatchSession[]>("list_recently_watched");
}

// ---- History (read-only audit feed) ----

export function listRecentHistory() {
  return safeInvoke<HistoryEntry[]>("list_recent_history");
}

export function listHistoryForMedia(mediaId: number) {
  return safeInvoke<HistoryEntry[]>("list_history_for_media", { mediaId });
}

// ---- Attachments ----

export function addAttachment(mediaId: number, path: string, name: string, attachmentType: string) {
  return safeInvoke<Attachment>("add_attachment", { mediaId, path, name, attachmentType });
}

export function listAttachments(mediaId: number) {
  return safeInvoke<Attachment[]>("list_attachments", { mediaId });
}

export function removeAttachment(attachmentId: number) {
  return safeInvoke<null>("remove_attachment", { attachmentId });
}

// ---- Lyrics ----

export function addLyrics(mediaId: number, content: string, format: "plain" | "synced" = "plain", language?: string) {
  return safeInvoke<Lyrics>("add_lyrics", { mediaId, content, format, language });
}

export function getLatestLyrics(mediaId: number) {
  return safeInvoke<Lyrics | null>("get_latest_lyrics", { mediaId });
}

export function listLyrics(mediaId: number) {
  return safeInvoke<Lyrics[]>("list_lyrics", { mediaId });
}

// ---- Franchises ----

export function createFranchise(name: string, description?: string) {
  return safeInvoke<Franchise>("create_franchise", { name, description });
}

export function getFranchise(franchiseId: number) {
  return safeInvoke<Franchise | null>("get_franchise", { franchiseId });
}

export function listFranchises() {
  return safeInvoke<Franchise[]>("list_franchises");
}

export function setMediaFranchise(mediaId: number, franchiseId: number | null) {
  return safeInvoke<MediaItem>("set_media_franchise", { mediaId, franchiseId });
}

export function listMediaByFranchise(franchiseId: number) {
  return safeInvoke<MediaItem[]>("list_media_by_franchise", { franchiseId });
}

// ---- Statistics ----

export function getLibraryStats() {
  return safeInvoke<LibraryStats>("get_library_stats");
}

// ---- All settings (for a settings page) ----

export function allSettings() {
  return safeInvoke<Record<string, string>>("all_settings");
}

/**
 * Settings → General: the three window-behavior flags. Unlike
 * `setSetting`, this also applies the change immediately, autostart
 * updates the Windows registry, close-to-tray takes effect on the next
 * window close without an app restart.
 */
export function setWindowSetting(key: "run_at_start" | "run_at_start_in_tray" | "close_to_tray", value: boolean) {
  return safeInvoke<Record<string, string>>("set_window_setting", {
    key,
    value: value ? "true" : "false",
  });
}

// ---- Metadata Engine: field confidence, ownership & locking (Part 6) ----

export function getFieldStates(mediaId: number) {
  return safeInvoke<FieldStates>("get_field_states", { mediaId });
}

/** A manual edit from the UI, always wins, even over a locked field. */
export function setFieldFromUser(mediaId: number, fieldName: EditableField, value: unknown, reason?: string) {
  return safeInvoke<FieldState>("set_field_from_user", { mediaId, fieldName, value, reason });
}

export function lockField(mediaId: number, fieldName: EditableField) {
  return safeInvoke<FieldState>("lock_field", { mediaId, fieldName });
}

export function unlockField(mediaId: number, fieldName: EditableField) {
  return safeInvoke<FieldState>("unlock_field", { mediaId, fieldName });
}

export function getFieldHistory(mediaId: number, fieldName?: EditableField) {
  return safeInvoke<MetadataHistoryEntry[]>("get_field_history", { mediaId, fieldName });
}

// ---- Metadata Engine: duplicates, integrity & import log (Part 6) ----

export function findPossibleDuplicates() {
  return safeInvoke<DuplicateGroup[]>("find_possible_duplicates");
}

export function verifyMediaFiles() {
  return safeInvoke<VerifyReport>("verify_media_files");
}

export function listMissingMedia() {
  return safeInvoke<MissingMediaEntry[]>("list_missing_media");
}

export function listImportRuns(limit = 20) {
  return safeInvoke<ImportRun[]>("list_import_runs", { limit });
}

// ---- Artwork: posters/backdrops/gallery/thumbnails (Part 6) ----
//
// `sourcePath` is a path already on disk. The intended flow is a native
// file-picker dialog handing back a path; see ArtworkPanel.tsx for the
// plain-text-input stand-in used until `@tauri-apps/plugin-dialog` is
// wired in.

export function addArtwork(
  mediaId: number,
  artworkType: ArtworkType,
  sourcePath: string,
  setAsFavorite = true,
) {
  return safeInvoke<ArtworkItem>("add_artwork", { mediaId, artworkType, sourcePath, setAsFavorite });
}

export function listArtwork(mediaId: number, artworkType?: ArtworkType) {
  return safeInvoke<ArtworkItem[]>("list_artwork", { mediaId, artworkType });
}

export function setFavoriteArtwork(mediaId: number, artworkId: number) {
  return safeInvoke<ArtworkItem>("set_favorite_artwork", { mediaId, artworkId });
}

export function removeArtwork(artworkId: number) {
  return safeInvoke<null>("remove_artwork", { artworkId });
}

export function addGalleryImage(mediaId: number, sourcePath: string, caption?: string, note?: string) {
  return safeInvoke<GalleryImage>("add_gallery_image", { mediaId, sourcePath, caption, note });
}

export function listGallery(mediaId: number) {
  return safeInvoke<GalleryImage[]>("list_gallery", { mediaId });
}

export function removeGalleryImage(galleryImageId: number) {
  return safeInvoke<null>("remove_gallery_image", { galleryImageId });
}

export function toggleGalleryFavorite(galleryImageId: number) {
  return safeInvoke<GalleryImage>("toggle_gallery_favorite", { galleryImageId });
}

export function generateThumbnail(sourcePath: string, maxSize = 320) {
  return safeInvoke<string>("generate_thumbnail", { sourcePath, maxSize });
}

/**
 * Resolves thumbnails for many source paths in one call instead of one
 * `invoke()` (and therefore one Python subprocess) per image, see
 * `generate_thumbnails_batch` in `backend/dorwy/artwork/service.py`.
 * Missing/unreadable sources are simply absent from the result map;
 * callers should fall back to the full-size image for those.
 */
export function generateThumbnailsBatch(sourcePaths: string[], maxSize = 320) {
  return safeInvoke<Record<string, string>>("generate_thumbnails_batch", { sourcePaths, maxSize });
}

// ---- Journal & Memories (Part 7) ----
//
// Journal entries and Memories share one backend table/command set
// (`entryType` tells them apart); addJournalEntry defaults to
// "journal" so existing callers don't need to think about Memories
// unless they want to.

export function addJournalEntry(
  mediaId: number,
  content: string,
  options?: {
    entryType?: JournalEntryType;
    title?: string;
    entryDate?: string;
    mood?: string;
    ratingSnapshot?: number;
  },
) {
  return safeInvoke<JournalEntry>("add_journal_entry", {
    mediaId,
    content,
    entryType: options?.entryType,
    title: options?.title,
    entryDate: options?.entryDate,
    mood: options?.mood,
    ratingSnapshot: options?.ratingSnapshot,
  });
}

export function getJournalEntry(entryId: number) {
  return safeInvoke<JournalEntry | null>("get_journal_entry", { entryId });
}

export function listJournalEntries(mediaId: number, entryType?: JournalEntryType) {
  return safeInvoke<JournalEntry[]>("list_journal_entries", { mediaId, entryType });
}

export function editJournalEntry(entryId: number, content: string) {
  return safeInvoke<JournalEntry>("edit_journal_entry", { entryId, content });
}

export function getJournalEntryRevisions(entryId: number) {
  return safeInvoke<JournalEntryRevision[]>("get_journal_entry_revisions", { entryId });
}

export function tagJournalEntry(entryId: number, tagName: string) {
  return safeInvoke<Tag>("tag_journal_entry", { entryId, tagName });
}

export function listTagsForJournalEntry(entryId: number) {
  return safeInvoke<Tag[]>("list_tags_for_journal_entry", { entryId });
}

// ---- Quotes (Part 7) ----

export function addQuote(
  mediaId: number,
  quoteText: string,
  options?: { timestampSeconds?: number; speaker?: string; context?: string; personalThoughts?: string },
) {
  return safeInvoke<Quote>("add_quote", {
    mediaId,
    quoteText,
    timestampSeconds: options?.timestampSeconds,
    speaker: options?.speaker,
    context: options?.context,
    personalThoughts: options?.personalThoughts,
  });
}

export function getQuote(quoteId: number) {
  return safeInvoke<Quote | null>("get_quote", { quoteId });
}

export function listQuotes(mediaId: number) {
  return safeInvoke<Quote[]>("list_quotes", { mediaId });
}

export function editQuote(quoteId: number, quoteText: string) {
  return safeInvoke<Quote>("edit_quote", { quoteId, quoteText });
}

export function getQuoteRevisions(quoteId: number) {
  return safeInvoke<QuoteRevision[]>("get_quote_revisions", { quoteId });
}

export function toggleQuoteFavorite(quoteId: number) {
  return safeInvoke<Quote>("toggle_quote_favorite", { quoteId });
}

// ---- Favorite scenes (Part 7) ----

export function addFavoriteScene(
  mediaId: number,
  options?: {
    timestampSeconds?: number;
    sceneName?: string;
    screenshotPath?: string;
    reason?: string;
    personalNotes?: string;
  },
) {
  return safeInvoke<FavoriteScene>("add_favorite_scene", {
    mediaId,
    timestampSeconds: options?.timestampSeconds,
    sceneName: options?.sceneName,
    screenshotPath: options?.screenshotPath,
    reason: options?.reason,
    personalNotes: options?.personalNotes,
  });
}

export function getFavoriteScene(sceneId: number) {
  return safeInvoke<FavoriteScene | null>("get_favorite_scene", { sceneId });
}

export function listFavoriteScenes(mediaId: number) {
  return safeInvoke<FavoriteScene[]>("list_favorite_scenes", { mediaId });
}

export function removeFavoriteScene(sceneId: number) {
  return safeInvoke<null>("remove_favorite_scene", { sceneId });
}

// ---- Export (Part 7) ----
//
// exportMediaKnowledgeToFile takes a plain target path for the same
// reason ArtworkPanel does, no native save dialog wired in yet, see
// docs/ARCHITECTURE.md.

export function exportMediaKnowledge(mediaId: number, format: ExportFormat = "markdown") {
  return safeInvoke<string>("export_media_knowledge", { mediaId, format });
}

export function exportMediaKnowledgeToFile(mediaId: number, targetPath: string, format: ExportFormat = "markdown") {
  return safeInvoke<string>("export_media_knowledge_to_file", { mediaId, targetPath, format });
}

// ---- Snapshots (Part 8) ----

export function createSnapshot(
  mediaId: number,
  options?: { snapshotType?: SnapshotType; trigger?: string; label?: string },
) {
  return safeInvoke<Snapshot>("create_snapshot", {
    mediaId,
    snapshotType: options?.snapshotType ?? "manual",
    trigger: options?.trigger,
    label: options?.label,
  });
}

export function getSnapshot(snapshotId: number) {
  return safeInvoke<Snapshot | null>("get_snapshot", { snapshotId });
}

export function listSnapshots(mediaId: number) {
  return safeInvoke<SnapshotSummary[]>("list_snapshots", { mediaId });
}

export function compareSnapshots(snapshotIdA: number, snapshotIdB: number) {
  return safeInvoke<SnapshotDiff>("compare_snapshots", { snapshotIdA, snapshotIdB });
}

// ---- Notifications (Part 8) ----
//
// Quiet Mode is evaluated on demand (there's no background scheduler
// yet, see docs/ARCHITECTURE.md), so the UI is what decides whether
// to show a transient toast for a given notification; the row itself
// is always written regardless (Part 8's append-only philosophy).

export function listNotifications(options?: { unreadOnly?: boolean; limit?: number }) {
  return safeInvoke<NotificationItem[]>("list_notifications", {
    unreadOnly: options?.unreadOnly ?? false,
    limit: options?.limit ?? 50,
  });
}

export function countUnreadNotifications() {
  return safeInvoke<number>("count_unread_notifications");
}

export function markNotificationRead(notificationId: number) {
  return safeInvoke<NotificationItem>("mark_notification_read", { notificationId });
}

export function markAllNotificationsRead() {
  return safeInvoke<number>("mark_all_notifications_read");
}

export function getNotificationPreferences() {
  return safeInvoke<NotificationPreferences>("get_notification_preferences");
}

export function setNotificationPreference(category: NotificationCategory, enabled: boolean) {
  return safeInvoke<NotificationPreferences>("set_notification_preference", { category, enabled });
}

export function getQuietMode() {
  return safeInvoke<QuietModeConfig>("get_quiet_mode");
}

export function setQuietMode(options?: { enabled?: boolean; schedule?: QuietModeWindow[] }) {
  return safeInvoke<QuietModeConfig>("set_quiet_mode", {
    enabled: options?.enabled,
    schedule: options?.schedule,
  });
}

export function listAnniversaries(options?: { onDate?: string; windowDays?: number }) {
  return safeInvoke<Anniversary[]>("list_anniversaries", {
    onDate: options?.onDate,
    windowDays: options?.windowDays ?? 3,
  });
}

export function listJournalMemories(options?: { onDate?: string; windowDays?: number }) {
  return safeInvoke<JournalMemory[]>("list_journal_memories", {
    onDate: options?.onDate,
    windowDays: options?.windowDays ?? 3,
  });
}

// `force: true` is what the Settings view's "Check digest now" button
// passes, skips the once-a-day gate but still respects the
// daily_digest_enabled setting. `force: false` (or omitted) is what
// the app itself would use if it ever needed to poll from the
// frontend, though in practice the 15-minute Rust thread already
// drives the real schedule, see notifications/digest.py.
export function runDailyDigest(options?: { force?: boolean }) {
  return safeInvoke<DailyDigestResult | null>("run_daily_digest", {
    force: options?.force ?? false,
  });
}

// ---- Automation Engine (Part 9) ----
//
// `updateAutomationRule` sends only the fields being changed, the
// Rust command merges `{ rule_id, ...fields }` itself, so this stays a
// single round trip instead of read-modify-write on the frontend.

export interface CreateAutomationRuleInput {
  name: string;
  trigger: AutomationTrigger;
  actions: AutomationAction[];
  conditions?: AutomationCondition[];
  description?: string;
  groupName?: string;
  priority?: AutomationPriority;
  sortOrder?: number;
  triggerConfig?: AutomationScheduleConfig;
  enabled?: boolean;
}

export function createAutomationRule(input: CreateAutomationRuleInput) {
  return safeInvoke<AutomationRule>("create_automation_rule", {
    name: input.name,
    trigger: input.trigger,
    actions: input.actions,
    conditions: input.conditions ?? [],
    description: input.description,
    groupName: input.groupName,
    priority: input.priority ?? "normal",
    sortOrder: input.sortOrder ?? 0,
    triggerConfig: input.triggerConfig,
    enabled: input.enabled ?? true,
  });
}

export function getAutomationRule(ruleId: number) {
  return safeInvoke<AutomationRule | null>("get_automation_rule", { ruleId });
}

export function listAutomationRules(options?: { groupName?: string; enabledOnly?: boolean }) {
  return safeInvoke<AutomationRule[]>("list_automation_rules", {
    groupName: options?.groupName,
    enabledOnly: options?.enabledOnly ?? false,
  });
}

export function updateAutomationRule(ruleId: number, fields: Partial<CreateAutomationRuleInput>) {
  return safeInvoke<AutomationRule>("update_automation_rule", { ruleId, fields });
}

export function enableAutomationRule(ruleId: number) {
  return safeInvoke<AutomationRule>("enable_automation_rule", { ruleId });
}

export function disableAutomationRule(ruleId: number) {
  return safeInvoke<AutomationRule>("disable_automation_rule", { ruleId });
}

export function deleteAutomationRule(ruleId: number) {
  return safeInvoke<null>("delete_automation_rule", { ruleId });
}

export function duplicateAutomationRule(ruleId: number, newName?: string) {
  return safeInvoke<AutomationRule>("duplicate_automation_rule", { ruleId, newName });
}

export function exportAutomationRule(ruleId: number) {
  return safeInvoke<Record<string, unknown>>("export_automation_rule", { ruleId });
}

export function importAutomationRule(ruleData: Record<string, unknown>) {
  return safeInvoke<AutomationRule>("import_automation_rule", { ruleData });
}

export function testAutomationRule(ruleId: number, mediaId: number) {
  return safeInvoke<AutomationRuleTestResult>("test_automation_rule", { ruleId, mediaId });
}

export function listAutomationRuleRuns(options?: { ruleId?: number; mediaId?: number; limit?: number }) {
  return safeInvoke<AutomationRuleRun[]>("list_automation_rule_runs", {
    ruleId: options?.ruleId,
    mediaId: options?.mediaId,
    limit: options?.limit ?? 50,
  });
}

export function clearAutomationRuleRuns() {
  return safeInvoke<null>("clear_automation_rule_runs");
}

export function runDueScheduledRules() {
  return safeInvoke<AutomationRuleRun[]>("run_due_scheduled_rules");
}

// ---------------------------------------------------------------------
// Command Palette, aliases, favorites, usage, recent items (Part 10)
// ---------------------------------------------------------------------

export function addCommandAlias(alias: string, commandId: string) {
  return safeInvoke<CommandAlias>("add_command_alias", { alias, commandId });
}

export function removeCommandAlias(alias: string) {
  return safeInvoke<null>("remove_command_alias", { alias });
}

export function listCommandAliases() {
  return safeInvoke<CommandAlias[]>("list_command_aliases");
}

export function resolveCommandAlias(alias: string) {
  return safeInvoke<string | null>("resolve_command_alias", { alias });
}

export function favoriteCommand(commandId: string) {
  return safeInvoke<null>("favorite_command", { commandId });
}

export function unfavoriteCommand(commandId: string) {
  return safeInvoke<null>("unfavorite_command", { commandId });
}

export function listFavoriteCommands() {
  return safeInvoke<string[]>("list_favorite_commands");
}

export function recordCommandExecution(commandId: string) {
  return safeInvoke<CommandUsage>("record_command_execution", { commandId });
}

export function listRecentCommands(limit = 10) {
  return safeInvoke<CommandUsage[]>("list_recent_commands", { limit });
}

export function listFrequentCommands(limit = 10) {
  return safeInvoke<CommandUsage[]>("list_frequent_commands", { limit });
}

export function recordRecentItem(itemType: string, itemId: string, itemLabel?: string) {
  return safeInvoke<null>("record_recent_item", { itemType, itemId, itemLabel });
}

export function listRecentItems(options?: { itemType?: string; limit?: number }) {
  return safeInvoke<RecentItem[]>("list_recent_items", {
    itemType: options?.itemType,
    limit: options?.limit ?? 10,
  });
}

// ---------------------------------------------------------------------
// Shortcuts (Part 10)
// ---------------------------------------------------------------------

export function getShortcuts() {
  return safeInvoke<ShortcutMap>("get_shortcuts");
}

export function setShortcut(actionId: string, keyCombo: string) {
  return safeInvoke<{ action_id: string; key_combo: string }>("set_shortcut", { actionId, keyCombo });
}

export function resetShortcut(actionId: string) {
  return safeInvoke<string | null>("reset_shortcut", { actionId });
}

export function resetAllShortcuts() {
  return safeInvoke<ShortcutMap>("reset_all_shortcuts");
}

export function detectShortcutConflicts() {
  return safeInvoke<ShortcutConflict[]>("detect_shortcut_conflicts");
}

export function exportShortcuts() {
  return safeInvoke<string>("export_shortcuts");
}

export function importShortcuts(profileJson: string) {
  return safeInvoke<ShortcutMap>("import_shortcuts", { profileJson });
}

// ---------------------------------------------------------------------
// Workspace Layouts (Part 10)
// ---------------------------------------------------------------------

export function createWorkspace(name: string, sidebarCollapsed: "true" | "false", thumbnailSize: string) {
  return safeInvoke<Workspace>("create_workspace", {
    name,
    sidebarCollapsed,
    thumbnailSize,
  });
}

export function getWorkspace(workspaceId: number) {
  return safeInvoke<Workspace>("get_workspace", { workspaceId });
}

export function listWorkspaces() {
  return safeInvoke<Workspace[]>("list_workspaces");
}

export function renameWorkspace(workspaceId: number, newName: string) {
  return safeInvoke<Workspace>("rename_workspace", { workspaceId, newName });
}

export function updateWorkspace(
  workspaceId: number,
  options?: { sidebarCollapsed?: "true" | "false"; thumbnailSize?: string },
) {
  return safeInvoke<Workspace>("update_workspace", {
    workspaceId,
    sidebarCollapsed: options?.sidebarCollapsed,
    thumbnailSize: options?.thumbnailSize,
  });
}

export function deleteWorkspace(workspaceId: number) {
  return safeInvoke<null>("delete_workspace", { workspaceId });
}

// Applies the saved layout to live settings and records it as a
// recent item (Part 10: "Recent Workspaces").
export function switchWorkspace(workspaceId: number) {
  return safeInvoke<Workspace>("switch_workspace", { workspaceId });
}

// ---------------------------------------------------------------------
// Bulk actions over a multi-selection (Part 10)
// ---------------------------------------------------------------------

export function bulkAddTag(mediaIds: number[], tagName: string) {
  return safeInvoke<BulkActionResult>("bulk_add_tag", { mediaIds, tagName });
}

export function bulkRemoveTag(mediaIds: number[], tagName: string) {
  return safeInvoke<BulkActionResult>("bulk_remove_tag", { mediaIds, tagName });
}

export function bulkSetFavorite(mediaIds: number[], value: boolean) {
  return safeInvoke<BulkActionResult>("bulk_set_favorite", { mediaIds, value });
}

export function bulkSetPinned(mediaIds: number[], value: boolean) {
  return safeInvoke<BulkActionResult>("bulk_set_pinned", { mediaIds, value });
}

export function bulkSetArchived(mediaIds: number[], value: boolean) {
  return safeInvoke<BulkActionResult>("bulk_set_archived", { mediaIds, value });
}

export function bulkAddToCollection(mediaIds: number[], collectionId: number) {
  return safeInvoke<BulkActionResult>("bulk_add_to_collection", { mediaIds, collectionId });
}

export function bulkCreateSnapshot(mediaIds: number[], label?: string) {
  return safeInvoke<BulkActionResult>("bulk_create_snapshot", { mediaIds, label });
}

export function bulkVerifyMetadata(mediaIds: number[]) {
  return safeInvoke<VerifyReport>("bulk_verify_metadata", { mediaIds });
}

// ---------------------------------------------------------------------
// Undo / redo (Part 10)
// ---------------------------------------------------------------------

export function undo() {
  return safeInvoke<UndoRedoResult>("undo");
}

export function redo() {
  return safeInvoke<UndoRedoResult>("redo");
}

export function getUndoState() {
  return safeInvoke<UndoState>("get_undo_state");
}

// ---------------------------------------------------------------------
// Identity, links & knowledge graph (Part 11)
// ---------------------------------------------------------------------

export function getOrCreateUuid(entityType: EntityType, entityId: number) {
  return safeInvoke<string>("get_or_create_uuid", { entityType, entityId });
}

export function resolveUuid(uuidValue: string) {
  return safeInvoke<EntityRef | null>("resolve_uuid", { uuidValue });
}

export function addAlias(entityType: EntityType, entityId: number, alias: string) {
  return safeInvoke<{ entity_type: EntityType; entity_id: number; alias: string }>("add_alias", {
    entityType,
    entityId,
    alias,
  });
}

export function removeAlias(entityType: EntityType, entityId: number, alias: string) {
  return safeInvoke<null>("remove_alias", { entityType, entityId, alias });
}

export function listAliases(entityType: EntityType, entityId: number) {
  return safeInvoke<string[]>("list_aliases", { entityType, entityId });
}

export function resolveLink(text: string) {
  return safeInvoke<LinkResolution>("resolve_link", { text });
}

export function addRelationship(
  sourceType: EntityType,
  sourceId: number,
  targetType: EntityType,
  targetId: number,
  relationshipType: string,
) {
  return safeInvoke<GraphEdge>("add_relationship", {
    sourceType,
    sourceId,
    targetType,
    targetId,
    relationshipType,
  });
}

export function removeRelationship(
  sourceType: EntityType,
  sourceId: number,
  targetType: EntityType,
  targetId: number,
  relationshipType: string,
) {
  return safeInvoke<null>("remove_relationship", { sourceType, sourceId, targetType, targetId, relationshipType });
}

export function listRelationships(sourceType: EntityType, sourceId: number) {
  return safeInvoke<GraphEdge[]>("list_relationships", { sourceType, sourceId });
}

export function listBacklinks(targetType: EntityType, targetId: number) {
  return safeInvoke<GraphEdge[]>("list_backlinks", { targetType, targetId });
}

export function validateReferences() {
  return safeInvoke<ReferenceValidationReport>("validate_references");
}

export function repairBrokenReferences() {
  return safeInvoke<{ removed: number; removed_ids: number[] }>("repair_broken_references");
}

export function renameMedia(mediaId: number, newTitle: string) {
  return safeInvoke<MediaItem>("rename_media", { mediaId, newTitle });
}

// ---- Imported-root management (Settings → Library) ----

export interface ImportedRoot {
  root_path: string;
  media_count: number;
  total_media_count: number;
  exists_on_disk: boolean;
}

export interface ImportedRootPreview {
  root_path: string;
  media_count: number;
  total_count: number;
  shared_count: number;
  items: { id: number; title: string; already_trashed: boolean }[];
}

export interface ImportedRootRemovalResult {
  root_path: string;
  trashed_count: number;
  trashed_media_ids: number[];
  already_trashed_count: number;
  skipped_shared_count: number;
}

export function listImportedRoots() {
  return safeInvoke<ImportedRoot[]>("list_imported_roots");
}

export function previewRemoveImportedRoot(root: string) {
  return safeInvoke<ImportedRootPreview>("preview_remove_imported_root", { root });
}

export function removeImportedRoot(root: string) {
  return safeInvoke<ImportedRootRemovalResult>("remove_imported_root", { root });
}

export function trashMedia(mediaId: number) {
  return safeInvoke<MediaItem>("trash_media", { mediaId });
}

export function restoreMedia(mediaId: number) {
  return safeInvoke<MediaItem>("restore_media", { mediaId });
}

export function listTrash() {
  return safeInvoke<MediaItem[]>("list_trash");
}

/** Restore many trashed items at once (removed-imported-folder recovery). */
export function bulkRestoreMedia(mediaIds: number[]) {
  return safeInvoke<{ restored_count: number; restored_media_ids: number[] }>("bulk_restore_media", {
    mediaIds,
  });
}

/** Was this folder imported and later removed (items restorable from Trash)? */
export function removedRootInfo(root: string) {
  return safeInvoke<{
    root_path: string;
    trashed_media_ids: number[];
    restorable_count: number;
  } | null>("removed_root_info", { root });
}

/** Every imported folder whose media is currently in the Trash. */
export interface RemovedRoot {
  root_path: string;
  trashed_media_ids: number[];
  restorable_count: number;
  media_types: string[];
}

export function listRemovedRoots() {
  return safeInvoke<RemovedRoot[]>("list_removed_roots");
}

/**
 * Permanently remove a trashed item. `deleteFiles: false` (default)
 * purges Dorwy's database records and artwork copies but leaves the
 * media files on disk untouched. `deleteFiles: true` also sends every
 * tracked file to the OS Recycle Bin.
 */
export function purgeTrashedMedia(mediaId: number, deleteFiles = false) {
  return safeInvoke<{
    purged: boolean;
    media_id: number;
    files_deleted: number;
    file_errors: string[];
  }>("purge_trashed_media", { mediaId, deleteFiles });
}

/**
 * Empty the whole trash in one go. `deleteFiles: false` (default)
 * removes every trashed item from Dorwy's database but leaves files on
 * disk; `deleteFiles: true` also sends all tracked files to the OS
 * Recycle Bin.
 */
export function purgeAllTrashedMedia(deleteFiles = false) {
  return safeInvoke<{
    purged_count: number;
    purged_media_ids: number[];
    files_deleted: number;
    file_errors: string[];
  }>("purge_all_trashed_media", { deleteFiles });
}

export function mergeTags(sourceTagId: number, targetTagId: number) {
  return safeInvoke<Tag>("merge_tags", { sourceTagId, targetTagId });
}

export function mergeCollections(sourceCollectionId: number, targetCollectionId: number) {
  return safeInvoke<Collection>("merge_collections", { sourceCollectionId, targetCollectionId });
}

export function mergePeople(sourcePersonId: number, targetPersonId: number) {
  return safeInvoke<Person>("merge_people", { sourcePersonId, targetPersonId });
}

// ---------------------------------------------------------------------
// Insights Engine (Part 12)
// ---------------------------------------------------------------------

export function getMediaProfile(mediaId: number) {
  return safeInvoke<MediaProfile>("get_media_profile", { mediaId });
}

export function getRatingTrend(mediaId: number) {
  return safeInvoke<RatingTrendPoint[]>("get_rating_trend", { mediaId });
}

export function getPersonalImportanceScore(mediaId: number) {
  return safeInvoke<PersonalImportanceScore | null>("get_personal_importance_score", { mediaId });
}

export function setPersonalImportanceEnabled(enabled: boolean) {
  return safeInvoke<null>("set_personal_importance_enabled", { enabled });
}

export function getActivityTimeline(mediaId?: number) {
  return safeInvoke<ActivityTimeline>("get_activity_timeline", { mediaId });
}

export function getLearningInsights(mediaId: number) {
  return safeInvoke<LearningInsights>("get_learning_insights", { mediaId });
}

export function getMusicInsights(mediaId?: number) {
  return safeInvoke<MusicInsights>("get_music_insights", { mediaId });
}

export function getMovieInsights(mediaId: number) {
  return safeInvoke<MovieInsights>("get_movie_insights", { mediaId });
}

export function getLibraryInsights() {
  return safeInvoke<LibraryInsights>("get_library_insights");
}

export function getCollectionInsights(collectionId: number) {
  return safeInvoke<CollectionInsights>("get_collection_insights", { collectionId });
}

export function getTagInsights(tagId: number) {
  return safeInvoke<TagInsights>("get_tag_insights", { tagId });
}

export function exportInsightsReport(
  scope: InsightsReportScope,
  targetId?: number,
  format: InsightsReportFormat = "markdown",
) {
  return safeInvoke<string>("export_insights_report", { scope, targetId, format });
}

export function exportInsightsReportToFile(
  scope: InsightsReportScope,
  targetPath: string,
  targetId?: number,
  format: InsightsReportFormat = "markdown",
) {
  return safeInvoke<string>("export_insights_report_to_file", { scope, targetPath, targetId, format });
}

// ---------------------------------------------------------------------
// Job Queue (Part 13)
// ---------------------------------------------------------------------

export function createJob(
  jobType: string,
  category: string,
  options?: { payload?: Record<string, unknown>; priority?: JobPriority; dependsOnJobId?: number },
) {
  return safeInvoke<Job>("create_job", {
    jobType,
    category,
    payload: options?.payload,
    priority: options?.priority ?? "normal",
    dependsOnJobId: options?.dependsOnJobId,
  });
}

export function getJob(jobId: number) {
  return safeInvoke<Job>("get_job", { jobId });
}

export function listJobs(options?: { status?: JobStatus; category?: string; limit?: number }) {
  return safeInvoke<Job[]>("list_jobs", {
    status: options?.status,
    category: options?.category,
    limit: options?.limit ?? 50,
  });
}

export function runJob(jobId: number) {
  return safeInvoke<Job>("run_job", { jobId });
}

export function pauseJob(jobId: number) {
  return safeInvoke<Job>("pause_job", { jobId });
}

export function resumeJob(jobId: number) {
  return safeInvoke<Job>("resume_job", { jobId });
}

export function cancelJob(jobId: number) {
  return safeInvoke<Job>("cancel_job", { jobId });
}

export function retryJob(jobId: number) {
  return safeInvoke<Job>("retry_job", { jobId });
}

export function duplicateJob(jobId: number) {
  return safeInvoke<Job>("duplicate_job", { jobId });
}

export function setJobPriority(jobId: number, priority: JobPriority) {
  return safeInvoke<Job>("set_job_priority", { jobId, priority });
}

export function deleteJob(jobId: number) {
  return safeInvoke<null>("delete_job", { jobId });
}

export function clearFinishedJobs() {
  return safeInvoke<number>("clear_finished_jobs");
}

export function listJobLogs(jobId: number) {
  return safeInvoke<JobLogEntry[]>("list_job_logs", { jobId });
}

export function exportJobLog(jobId: number) {
  return safeInvoke<string>("export_job_log", { jobId });
}

export function deleteJobLog(jobId: number) {
  return safeInvoke<null>("delete_job_log", { jobId });
}

// ---------------------------------------------------------------------
// Resource Manager: usage, limits, cache, database maintenance (Part 13)
// ---------------------------------------------------------------------

export function getResourceUsage() {
  return safeInvoke<ResourceUsage>("get_resource_usage");
}

export function getResourceLimits() {
  return safeInvoke<ResourceLimits>("get_resource_limits");
}

export function setResourceLimit(key: keyof ResourceLimits, value: string) {
  return safeInvoke<ResourceLimits>("set_resource_limit", { key, value });
}

export function getCacheBreakdown() {
  return safeInvoke<CacheBreakdown>("get_cache_breakdown");
}

export function clearCache(subfolder?: string) {
  return safeInvoke<{ cleared: boolean; bytes_freed: number }>("clear_cache", { subfolder });
}

export function runIntegrityCheck() {
  return safeInvoke<IntegrityCheckResult>("run_integrity_check");
}

export function optimizeDatabase() {
  return safeInvoke<{ optimized: boolean }>("optimize_database");
}

export function vacuumDatabase() {
  return safeInvoke<{ vacuumed: boolean }>("vacuum_database");
}

export function createBackup() {
  return safeInvoke<{ backup_path: string; size_bytes: number }>("create_backup");
}

export function listBackups() {
  return safeInvoke<BackupEntry[]>("list_backups");
}

export function restoreBackup(backupPath: string) {
  return safeInvoke<{ restored_from: string; restored_to: string }>("restore_backup", { backupPath });
}

// ---------------------------------------------------------------------
// Health Center (Part 14)
// ---------------------------------------------------------------------

export function runHealthCheck() {
  return safeInvoke<HealthReport>("run_health_check");
}

export function getHealthScore() {
  return safeInvoke<HealthScoreSummary>("get_health_score");
}

export function listHealthHistory(limit = 20) {
  return safeInvoke<HealthHistoryEntry[]>("list_health_history", { limit });
}

export function getHealthHistoryEntry(runId: number) {
  return safeInvoke<HealthHistoryDetail>("get_health_history_entry", { runId });
}

export function logHealthRepair(check: string, action: string, mediaId?: number) {
  return safeInvoke<null>("log_health_repair", { check, action, mediaId });
}

export function getMaintenanceProfile() {
  return safeInvoke<MaintenanceProfile>("get_maintenance_profile");
}

export function setMaintenanceProfile(profile: "minimal" | "balanced" | "power_user") {
  return safeInvoke<MaintenanceProfile>("set_maintenance_profile", { profile });
}

export function setHealthCheckSchedule(schedule: MaintenanceProfile["health_check_schedule"]) {
  return safeInvoke<MaintenanceProfile>("set_health_check_schedule", { schedule });
}

export function validateBackup(backupPath: string) {
  return safeInvoke<BackupValidationResult>("validate_backup", { backupPath });
}

export function exportHealthReport(format: "markdown" | "csv" | "json" = "markdown") {
  return safeInvoke<string>("export_health_report", { format });
}

// ---------------------------------------------------------------------
// Plugin SDK & Extension System (Part 15)
// ---------------------------------------------------------------------

export function installPlugin(manifest: PluginManifest) {
  return safeInvoke<Plugin>("install_plugin", { manifest });
}

export function getPlugin(pluginId: string) {
  return safeInvoke<Plugin | null>("get_plugin", { pluginId });
}

export function listPlugins(stateFilter?: PluginState) {
  return safeInvoke<Plugin[]>("list_plugins", { stateFilter });
}

export function enablePlugin(pluginId: string) {
  return safeInvoke<Plugin>("enable_plugin", { pluginId });
}

export function disablePlugin(pluginId: string, reason?: string) {
  return safeInvoke<Plugin>("disable_plugin", { pluginId, reason });
}

export function updatePlugin(pluginId: string, manifest: PluginManifest) {
  return safeInvoke<Plugin>("update_plugin", { pluginId, manifest });
}

export function reloadPlugin(pluginId: string) {
  return safeInvoke<Plugin>("reload_plugin", { pluginId });
}

export function removePlugin(pluginId: string, keepData = true) {
  return safeInvoke<{ id: string; removed: boolean; data_kept: boolean }>("remove_plugin", {
    pluginId,
    keepData,
  });
}

export function grantPluginPermission(pluginId: string, permission: PluginPermission) {
  return safeInvoke<Plugin>("grant_plugin_permission", { pluginId, permission });
}

export function revokePluginPermission(pluginId: string, permission: PluginPermission) {
  return safeInvoke<Plugin>("revoke_plugin_permission", { pluginId, permission });
}

export function listPluginPermissions(pluginId: string) {
  return safeInvoke<{ requested: PluginPermission[]; granted: PluginPermission[]; missing: PluginPermission[] }>(
    "list_plugin_permissions",
    { pluginId },
  );
}

export function setPluginData(pluginId: string, key: string, value: string | null) {
  return safeInvoke<{ plugin_id: string; key: string; value: string | null }>("set_plugin_data", {
    pluginId,
    key,
    value,
  });
}

export function getPluginData(pluginId: string, key: string) {
  return safeInvoke<string | null>("get_plugin_data", { pluginId, key });
}

export function listPluginData(pluginId: string) {
  return safeInvoke<Record<string, string | null>>("list_plugin_data", { pluginId });
}

export function registerPluginCapability(
  pluginId: string,
  capabilityType: PluginCapability,
  capabilityKey: string,
  config?: Record<string, unknown>,
) {
  return safeInvoke<PluginCapabilityEntry>("register_plugin_capability", {
    pluginId,
    capabilityType,
    capabilityKey,
    config,
  });
}

export function unregisterPluginCapability(pluginId: string, capabilityType: PluginCapability, capabilityKey: string) {
  return safeInvoke<null>("unregister_plugin_capability", { pluginId, capabilityType, capabilityKey });
}

export function listPluginCapabilities(options?: {
  capabilityType?: PluginCapability;
  pluginId?: string;
  enabledOnly?: boolean;
}) {
  return safeInvoke<PluginCapabilityEntry[]>("list_plugin_capabilities", {
    capabilityType: options?.capabilityType,
    pluginId: options?.pluginId,
    enabledOnly: options?.enabledOnly ?? true,
  });
}

/** Every plugin-registered Command Palette entry, CommandPalette.tsx
 * merges this list in alongside its built-in static commands so a
 * plugin's commands are indistinguishable from Dorwy's own (Part 15:
 * "Users should not distinguish between built-in and plugin commands"). */
export function listPluginCommands() {
  return safeInvoke<PluginCapabilityEntry[]>("list_plugin_commands");
}

// Part 15: PLUGIN RUNTIME, runs the plugin's own code for one of its
// registered Command Palette entries. See PluginRunResult's own
// fields for what "ran: false" can mean (disabled, safe mode, no
// code, crashed, timed out, ...), all handled gracefully, never a
// thrown error for a plugin's own misbehavior.
export function runPluginCommand(pluginId: string, capabilityKey: string, payload?: Record<string, unknown>) {
  return safeInvoke<PluginRunResult>("run_plugin_command", { pluginId, capabilityKey, payload: payload ?? {} });
}

export function subscribePluginEvent(pluginId: string, eventName: string) {
  return safeInvoke<{ plugin_id: string; event_name: string; subscribed: boolean }>("subscribe_plugin_event", {
    pluginId,
    eventName,
  });
}

export function unsubscribePluginEvent(pluginId: string, eventName: string) {
  return safeInvoke<null>("unsubscribe_plugin_event", { pluginId, eventName });
}

export function listPluginEventSubscriptions(pluginId: string) {
  return safeInvoke<string[]>("list_plugin_event_subscriptions", { pluginId });
}

export function listPluginEventLog(pluginId: string, limit = 50) {
  return safeInvoke<PluginEventLogEntry[]>("list_plugin_event_log", { pluginId, limit });
}

export function logPluginError(pluginId: string, message: string, context?: Record<string, unknown>) {
  return safeInvoke<{ plugin_id: string; error_count: number; auto_disabled: boolean }>("log_plugin_error", {
    pluginId,
    message,
    context,
  });
}

export function listPluginErrors(pluginId: string, limit = 50) {
  return safeInvoke<PluginError[]>("list_plugin_errors", { pluginId, limit });
}

export function clearPluginErrors(pluginId: string) {
  return safeInvoke<Plugin>("clear_plugin_errors", { pluginId });
}

// ---------------------------------------------------------------------
// Portability: Import / Export / Archive (Part 15)
// ---------------------------------------------------------------------

export interface ExportScopeInput {
  mediaIds?: number[];
  collectionIds?: number[];
  automationRuleIds?: number[];
  include?: PortabilitySubEntityType[];
}

export function buildExportPackage(scope?: ExportScopeInput) {
  return safeInvoke<Record<string, unknown>>("build_export_package", {
    mediaIds: scope?.mediaIds,
    collectionIds: scope?.collectionIds,
    automationRuleIds: scope?.automationRuleIds,
    include: scope?.include,
  });
}

export function exportPackageToFile(destinationPath: string, scope?: ExportScopeInput & { compressed?: boolean }) {
  return safeInvoke<ExportPackageResult>("export_package_to_file", {
    destinationPath,
    mediaIds: scope?.mediaIds,
    collectionIds: scope?.collectionIds,
    automationRuleIds: scope?.automationRuleIds,
    include: scope?.include,
    compressed: scope?.compressed ?? true,
  });
}

export function previewImport(packagePath: string, mode: ImportMode = "merge") {
  return safeInvoke<ImportSummary>("preview_import", { packagePath, mode });
}

export function importPackage(packagePath: string, mode: ImportMode = "merge", dryRun = false) {
  return safeInvoke<ImportSummary>("import_package", { packagePath, mode, dryRun });
}

export function listPortabilityImportRuns(limit = 20) {
  return safeInvoke<PortabilityImportRun[]>("list_portability_import_runs", { limit });
}

// ---- Migrating from other tools (Part 17) ----

export function previewLetterboxdImport(exportPath: string) {
  return safeInvoke<LetterboxdImportSummary>("preview_letterboxd_import", { exportPath });
}

export function importLetterboxd(exportPath: string) {
  return safeInvoke<LetterboxdImportSummary>("import_letterboxd", { exportPath });
}

export function exportArchive(destinationDir: string, mediaIds?: number[]) {
  return safeInvoke<ArchiveExportResult>("export_archive", { destinationDir, mediaIds });
}

// ---------------------------------------------------------------------
// Testing, Diagnostics, Safe Mode & Recovery (Part 16)
// ---------------------------------------------------------------------

export function listLogs(options?: {
  level?: LogLevel | LogLevel[];
  component?: string;
  search?: string;
  limit?: number;
}) {
  return safeInvoke<LogEntry[]>("list_logs", {
    level: options?.level === undefined ? undefined : ([] as LogLevel[]).concat(options.level),
    component: options?.component,
    search: options?.search,
    limit: options?.limit ?? 200,
  });
}

export function listLogComponents() {
  return safeInvoke<string[]>("list_log_components");
}

export function clearLogs() {
  return safeInvoke<number>("clear_logs");
}

export function exportLogs(format: "markdown" | "json" | "csv" = "markdown", level?: LogLevel | LogLevel[], limit = 500) {
  return safeInvoke<string>("export_logs", {
    format,
    level: level === undefined ? undefined : ([] as LogLevel[]).concat(level),
    limit,
  });
}

export function getSafeModeStatus() {
  return safeInvoke<boolean>("get_safe_mode_status");
}

export function enableSafeMode() {
  return safeInvoke<SafeModeStatus>("enable_safe_mode");
}

export function disableSafeMode() {
  return safeInvoke<SafeModeStatus>("disable_safe_mode");
}

export function resetConfiguration() {
  return safeInvoke<{ settings_reset: number }>("reset_configuration");
}

export function resetTheme() {
  return safeInvoke<{ theme: string }>("reset_theme");
}

export function validateDatabase() {
  return safeInvoke<DiagnosticSection>("validate_database");
}

export function validateSearchIndex() {
  return safeInvoke<DiagnosticSection>("validate_search_index");
}

export function validatePlugins() {
  return safeInvoke<DiagnosticSection>("validate_plugins");
}

export function validateThemes() {
  return safeInvoke<DiagnosticSection>("validate_themes");
}

export function validateWorkspaces() {
  return safeInvoke<DiagnosticSection>("validate_workspaces");
}

export function validateAutomation() {
  return safeInvoke<DiagnosticSection>("validate_automation");
}

export function validateHealth() {
  return safeInvoke<DiagnosticSection>("validate_health");
}

/** Runs every Diagnostics Center check, or just the ones named, see
 * `DIAGNOSTIC_CHECK_NAMES` for the full set. */
export function runDiagnostics(checks?: string[]) {
  return safeInvoke<DiagnosticsReport>("run_diagnostics", { checks });
}

export function simulateExport(mediaIds?: number[]) {
  return safeInvoke<{ would_export_media: number; would_export_collections: number; would_export_automation_rules: number }>(
    "simulate_export",
    { mediaIds },
  );
}

export function simulateImport(packagePath: string, mode: ImportMode = "merge") {
  return safeInvoke<ImportSummary>("simulate_import", { packagePath, mode });
}

export function simulateAutomationRule(ruleId: number, mediaId: number) {
  return safeInvoke<AutomationRuleTestResult>("simulate_automation_rule", { ruleId, mediaId });
}

export function previewRepairBrokenReferences() {
  return safeInvoke<ReferenceValidationReport>("preview_repair_broken_references");
}

export function benchmarkSearch(query = "the", iterations = 20) {
  return safeInvoke<BenchmarkResult>("benchmark_search", { query, iterations });
}

export function benchmarkDatabase(iterations = 20) {
  return safeInvoke<BenchmarkResult>("benchmark_database", { iterations });
}

export function benchmarkThumbnail(iterations = 5) {
  return safeInvoke<BenchmarkResult>("benchmark_thumbnail", { iterations });
}

export function benchmarkMetadata(iterations = 200) {
  return safeInvoke<BenchmarkResult>("benchmark_metadata", { iterations });
}

export function runBenchmarks(include?: Array<"search" | "database" | "thumbnail" | "metadata">) {
  return safeInvoke<BenchmarkReport>("run_benchmarks", { include });
}

export function generateDiagnosticSnapshot() {
  return safeInvoke<DiagnosticSnapshot>("generate_diagnostic_snapshot");
}

export function exportDiagnosticSnapshot(snapshot: DiagnosticSnapshot, format: "json" | "markdown" = "json") {
  return safeInvoke<string>("export_diagnostic_snapshot", { snapshot, format });
}

export function listRecoveryHistory(limit = 50) {
  return safeInvoke<RecoveryHistoryEntry[]>("list_recovery_history", { limit });
}

export function runRepair(repairName: RecoveryRepairName, subfolder?: string) {
  return safeInvoke<Record<string, unknown>>("run_repair", { repairName, subfolder });
}

// ---------------------------------------------------------------------
// Compatibility, Migration & Long-Term Sustainability (Part 17)
// ---------------------------------------------------------------------

export function getVersionInfo() {
  return safeInvoke<VersionInfo>("get_version_info");
}

export function listMigrationHistory() {
  return safeInvoke<MigrationHistoryEntry[]>("list_migration_history");
}

export function previewMigration() {
  return safeInvoke<MigrationPreview>("preview_migration");
}

/** The explicit, user-facing migration flow (a safety backup first by
 * default), distinct from the silent migration every normal app
 * launch already runs on its own. */
export function runMigrationWithBackup(createBackupFirst = true) {
  return safeInvoke<MigrationReport>("run_migration_with_backup", { createBackupFirst });
}

export function listMigrationReports(limit = 20) {
  return safeInvoke<MigrationReportEntry[]>("list_migration_reports", { limit });
}

export function explainRollback() {
  return safeInvoke<RollbackExplanation>("explain_rollback");
}

export function checkPluginCompatibility(manifest: Record<string, unknown>) {
  return safeInvoke<string[]>("check_plugin_compatibility", { manifest });
}

export function listDeprecatedSettingsInUse() {
  return safeInvoke<DeprecatedSettingInUse[]>("list_deprecated_settings_in_use");
}

export function listKnownMediaTypes() {
  return safeInvoke<string[]>("list_known_media_types");
}

// ---------------------------------------------------------------------
// Playback hand-off, "play this in whatever the OS opens it with"
// (Part 2: playback stays with whatever player the user already uses).
// ---------------------------------------------------------------------

/** Every file registered for one media item, primary first. */
export function getMediaFiles(mediaId: number) {
  return safeInvoke<MediaFileInfo[]>("get_media_files", { mediaId });
}

/**
 * Hands the file to the operating system's shell, exactly like a
 * double-click in the file manager, the user's own file-type
 * association decides the app (PotPlayer, KMPlayer, mpv, VLC,
 * MusicBee, ...). Resolves null on backend errors, including the
 * Python side's "no file registered" / "file not on disk" ValueErrors.
 */
export function openFileInDefaultApp(mediaId: number, fileId?: number) {
  return safeInvoke<OpenFileResult>("open_file_in_default_app", { mediaId, fileId });
}

// ---------------------------------------------------------------------
// Semantic Search, Folder Watcher, Enrichment & Encrypted Snapshots
// ---------------------------------------------------------------------

export interface SemanticSearchResult {
  media_id: number;
  title: string;
  media_type: MediaType;
  matched_on: string;
  semantic_score: number;
  rank: number;
}

export interface RelatedMediaItem {
  media_id: number;
  title: string;
  media_type: MediaType;
  similarity: number;
  reasons: string[];
}

export interface WatchConfig {
  enabled: boolean;
  interval_minutes: number;
  last_sync_at: string | null;
}

export interface WatchSyncReport {
  synced_roots: number;
  total_added: number;
  total_restored: number;
  total_scanned: number;
  missing_detected: number;
  synced_at: string;
}

export interface EnrichmentReport {
  media_id: number;
  source: string;
  adapters_used: string[];
  updated_fields: string[];
  skipped_locked_fields: string[];
  added_genres: string[];
  added_tags: string[];
  added_people: string[];
}

export function semanticSearch(query: string, limit = 25, offset = 0) {
  return safeInvoke<SemanticSearchResult[]>("semantic_search", { query, limit, offset });
}

export function findRelatedMedia(mediaId: number, limit = 8) {
  return safeInvoke<RelatedMediaItem[]>("find_related_media", { mediaId, limit });
}

export function getWatchConfig() {
  return safeInvoke<WatchConfig>("get_watch_config");
}

export function setWatchConfig(enabled: boolean, intervalMinutes = 15) {
  return safeInvoke<WatchConfig>("set_watch_config", { enabled, intervalMinutes });
}

export function syncWatchedFolders() {
  return safeInvoke<WatchSyncReport>("sync_watched_folders");
}

export function enrichMediaMetadata(mediaId: number, source: "local" | "public_archive" | "auto" = "local") {
  return safeInvoke<EnrichmentReport>("enrich_media_metadata", { mediaId, source });
}

export function exportEncryptedSnapshot(passphrase: string, targetPath?: string) {
  return safeInvoke<{ target_path: string; raw_size_bytes: number; encrypted_size_bytes: number; format: string }>(
    "export_encrypted_snapshot",
    { passphrase, targetPath },
  );
}

export function listEncryptedSnapshots() {
  return safeInvoke<BackupEntry[]>("list_encrypted_snapshots");
}

export function restoreEncryptedSnapshot(sourcePath: string, passphrase: string) {
  return safeInvoke<{ restored_from: string; restored_to: string; size_bytes: number }>(
    "restore_encrypted_snapshot",
    { sourcePath, passphrase },
  );
}

export interface HomeTypeCount {
  media_type: MediaType | string;
  count: number;
}

export interface HomeSnapshot {
  stats: LibraryStats;
  health: HealthScoreSummary;
  continue_bookmarks: Bookmark[];
  pinned: MediaItem[];
  recently_added: MediaItem[];
  favorites: MediaItem[];
  anniversaries: Anniversary[];
  type_breakdown: HomeTypeCount[];
}

export function getHomeSnapshot() {
  return safeInvoke<HomeSnapshot>("get_home_snapshot");
}

export function getCachedHomeSnapshot(): HomeSnapshot | undefined {
  return peekReadCache<HomeSnapshot>("get_home_snapshot");
}
