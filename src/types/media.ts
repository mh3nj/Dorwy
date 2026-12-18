/**
 * Types mirroring the tables in backend/dorwy/db/migrations/0001_initial.sql.
 * Kept intentionally close to the SQL shape so a payload coming back
 * from a Tauri command needs no translation layer.
 */

export type MediaType =
  | "movie"
  | "tv_series"
  | "tv_season"
  | "tv_episode"
  | "mini_series"
  | "anime"
  | "anime_season"
  | "anime_episode"
  | "animation"
  | "documentary"
  | "course"
  | "course_module"
  | "course_lesson"
  | "audiobook"
  | "audiobook_chapter"
  | "music"
  | "album"
  | "single"
  | "ep"
  | "podcast"
  | "podcast_episode"
  | "lecture"
  | "talk"
  | "concert"
  | "music_video"
  | "personal_video";

export interface MediaItem {
  id: number;
  parent_media_id: number | null;
  media_type: MediaType;
  title: string;
  original_title: string | null;
  sort_title: string | null;
  description: string | null;
  release_date: string | null;
  runtime_seconds: number | null;
  language: string | null;
  country: string | null;
  sort_order: number;
  favorite: 0 | 1;
  pinned: 0 | 1;
  archived: 0 | 1;
  hidden: 0 | 1;
  completed: 0 | 1;
  current_rating: number | null;
  poster_path: string | null;
  backdrop_path: string | null;
  franchise_id: number | null;
  created_at: string;
  updated_at: string;
  imported_at: string;
}

/** One row of the backend's `media_files` table (see get_media_files). */
export interface MediaFileInfo {
  id: number;
  media_id: number;
  absolute_path: string;
  relative_path: string | null;
  file_size: number | null;
  last_modified: string | null;
  // Set when a verification scan found the file gone (migration 0002).
  missing_since: string | null;
  created_at: string;
}

/** Returned by open_file_in_default_app after handing the file to the OS shell. */
export interface OpenFileResult {
  media_id: number;
  file_id: number;
  opened_path: string;
  exists: boolean;
}

export interface Note {
  id: number;
  media_id: number;
  parent_note_id: number | null;
  depth: 0 | 1 | 2;
  timestamp_seconds: number | null;
  markdown_content: string;
  pinned: 0 | 1;
  favorite: 0 | 1;
  created_at: string;
  updated_at: string;
}

/** Part 7: EDIT HISTORY, the text a note held before an edit replaced it. */
export interface NoteRevision {
  id: number;
  note_id: number;
  markdown_content: string;
  edited_at: string;
}

export interface Rating {
  id: number;
  media_id: number;
  overall: number | null;
  story: number | null;
  characters: number | null;
  music: number | null;
  visuals: number | null;
  animation: number | null;
  voice_acting: number | null;
  comedy: number | null;
  pacing: number | null;
  ending: number | null;
  rewatch_value: number | null;
  originality: number | null;
  emotional_impact: number | null;
  technical_quality: number | null;
  comment: string | null;
  rated_at: string;
}

export interface SearchResult {
  media_id: number;
  title: string;
  media_type: MediaType;
  matched_on: string;
  rank: number;
}

export interface ScanResult {
  scanned: number;
  added: number;
  skipped_existing: number;
  skipped_unsupported: number;
  unknown_count: number;
  added_media_ids: number[];
  import_run_id: number | null;
}

/** A navigable section in the left sidebar (Part 4: LEFT SIDEBAR). */
export interface SidebarSection {
  key: string;
  label: string;
  mediaType?: MediaType;
}

export interface Collection {
  id: number;
  parent_collection_id: number | null;
  name: string;
  description: string | null;
  cover_path: string | null;
  banner_path: string | null;
  color: string | null;
  icon: string | null;
  pinned: 0 | 1;
  sort_order: number;
  created_at: string;
  updated_at: string;
  /** Only present on rows returned by `list_collections`. */
  item_count?: number;
}

export interface Tag {
  id: number;
  name: string;
  /** Only present on rows returned by `list_all_tags`. */
  usage_count?: number;
}

export interface Bookmark {
  id: number;
  media_id: number;
  timestamp_seconds: number;
  name: string | null;
  color: string | null;
  note: string | null;
  is_continue_marker: 0 | 1;
  created_at: string;
  last_accessed_at: string | null;
  /** Only present on rows returned by `list_continue_bookmarks`. */
  title?: string;
  media_type?: MediaType;
  poster_path?: string | null;
}

export interface TimelineEvent {
  id: number;
  media_id: number;
  event_type:
    | "bookmark"
    | "favorite_scene"
    | "screenshot"
    | "quote"
    | "comment"
    | "milestone"
    | "rating"
    | "journal"
    | "memory";
  timestamp_seconds: number | null;
  icon: string | null;
  note_id: number | null;
  color: string | null;
  created_at: string;
}

export interface Person {
  id: number;
  name: string;
  photo_path: string | null;
  /** Only present on rows returned by `list_people_for_media`. */
  role?: string;
  character_name?: string | null;
}

export interface Genre {
  id: number;
  name: string;
}

export interface HistoryEntry {
  id: number;
  media_id: number | null;
  action: string;
  details_json: string | null;
  created_at: string;
  /** Only present on rows returned by `list_recent_history`. */
  title?: string;
  media_type?: MediaType;
}

export interface Attachment {
  id: number;
  media_id: number;
  path: string;
  name: string;
  attachment_type: "image" | "markdown" | "pdf" | "text" | "subtitle" | "lyrics" | "other";
  size_bytes: number | null;
  created_at: string;
}

export interface Lyrics {
  id: number;
  media_id: number;
  format: "plain" | "synced";
  language: string | null;
  content: string;
  created_at: string;
}

export interface Franchise {
  id: number;
  name: string;
  description: string | null;
  created_at: string;
  /** Only present on rows returned by `list_franchises`. */
  item_count?: number;
}

export interface WatchSession {
  id: number;
  media_id: number;
  started_at: string;
  finished_at: string | null;
  completion_percentage: number | null;
  player_used: string | null;
  created_at: string;
  /** Only present on rows returned by `list_recently_watched`. */
  title?: string;
  media_type?: MediaType;
  poster_path?: string | null;
}

/**
 * Editable `media` fields tracked by the Metadata Engine (Part 6:
 * METADATA CONFIDENCE SYSTEM, FIELD OWNERSHIP, LOCKED FIELDS).
 * Matches `dorwy.metadata.service.EDITABLE_FIELDS` exactly.
 */
export type EditableField =
  | "title"
  | "original_title"
  | "sort_title"
  | "description"
  | "release_date"
  | "runtime_seconds"
  | "language"
  | "country"
  | "poster_path"
  | "backdrop_path";

export type FieldConfidence = "verified" | "imported" | "guessed" | "missing";
export type FieldOwner = "user" | "importer" | "metadata_source" | "migration" | "plugin";

export interface FieldState {
  confidence: FieldConfidence;
  owner: FieldOwner;
  locked: boolean;
  updated_at: string | null;
}

/** Return shape of `get_field_states`, one entry per `EditableField`. */
export type FieldStates = Record<EditableField, FieldState>;

export interface MetadataHistoryEntry {
  id: number;
  media_id: number;
  field_name: string;
  previous_value: string | null;
  new_value: string | null;
  source: FieldOwner;
  reason: string | null;
  changed_at: string;
}

export interface DuplicateGroup {
  sort_title: string;
  media_type: MediaType;
  items: MediaItem[];
  same_release_date: boolean;
  same_runtime: boolean;
}

export interface MissingMediaEntry {
  id: number;
  title: string;
  absolute_path: string;
  missing_since: string;
}

export interface VerifyReport {
  checked: number;
  newly_missing_media_ids: number[];
  recovered_media_ids: number[];
}

export interface ImportRun {
  id: number;
  source_path: string;
  media_type_hint: MediaType | "unknown";
  started_at: string;
  finished_at: string | null;
  scanned_count: number;
  added_count: number;
  skipped_existing_count: number;
  skipped_unsupported_count: number;
  unknown_count: number;
}

export type ArtworkType = "poster" | "backdrop" | "logo" | "artist_image" | "album_cover";

export interface ArtworkItem {
  id: number;
  media_id: number;
  artwork_type: ArtworkType;
  path: string;
  is_favorite: 0 | 1;
  source: FieldOwner;
  added_at: string;
}

export interface GalleryImage {
  id: number;
  media_id: number;
  path: string;
  caption: string | null;
  note: string | null;
  sort_order: number;
  /** Present when this gallery image is a Screenshot (Part 7). */
  timestamp_seconds: number | null;
  favorite: 0 | 1;
  added_at: string;
}

export type JournalEntryType = "journal" | "memory";

export interface JournalEntry {
  id: number;
  media_id: number;
  entry_type: JournalEntryType;
  title: string | null;
  entry_date: string | null;
  content: string;
  mood: string | null;
  rating_snapshot: number | null;
  created_at: string;
  updated_at: string;
}

export interface JournalEntryRevision {
  id: number;
  journal_entry_id: number;
  content: string;
  edited_at: string;
}

export interface Quote {
  id: number;
  media_id: number;
  quote_text: string;
  timestamp_seconds: number | null;
  speaker: string | null;
  context: string | null;
  personal_thoughts: string | null;
  favorite: 0 | 1;
  created_at: string;
  updated_at: string;
}

export interface QuoteRevision {
  id: number;
  quote_id: number;
  quote_text: string;
  edited_at: string;
}

export interface FavoriteScene {
  id: number;
  media_id: number;
  timestamp_seconds: number | null;
  scene_name: string | null;
  screenshot_path: string | null;
  reason: string | null;
  personal_notes: string | null;
  created_at: string;
}

export type ExportFormat = "markdown" | "plain_text";

export interface LibraryStats {
  total_media: number;
  media_by_type: Record<string, number>;
  total_favorites: number;
  total_pinned: number;
  total_completed: number;
  total_notes: number;
  total_ratings: number;
  average_rating: number | null;
  total_collections: number;
  total_tags: number;
  total_bookmarks: number;
  total_watch_sessions: number;
  total_files: number;
  total_file_size_bytes: number;
}

// ---- Snapshots (Part 8) ----
//
// `state` is deliberately loose (Record<string, unknown>) rather than a
// exhaustively-typed interface: it is a frozen point-in-time bundle of
// rating/collections/tags/notes/journal/bookmarks/metadata/people/genres,
// each already typed elsewhere. Re-declaring that whole shape here would
// drift the moment any one of those types changes.

export type SnapshotType = "manual" | "automatic";

export interface SnapshotSummary {
  id: number;
  media_id: number;
  snapshot_type: SnapshotType;
  trigger: string | null;
  label: string | null;
  created_at: string;
}

export interface Snapshot extends SnapshotSummary {
  state_json: string;
  state: Record<string, unknown>;
}

export interface SnapshotDiffScalar<T = unknown> {
  before: T;
  after: T;
}

export interface SnapshotDiffSet {
  added: string[];
  removed: string[];
}

export interface SnapshotDiff {
  media_id: number;
  from: { id: number; created_at: string; label: string | null };
  to: { id: number; created_at: string; label: string | null };
  rating_overall: SnapshotDiffScalar<number | null> | null;
  tags: SnapshotDiffSet;
  collections: SnapshotDiffSet;
  genres: SnapshotDiffSet;
  people: SnapshotDiffSet;
  note_count: SnapshotDiffScalar<number> | null;
  journal_entry_count: SnapshotDiffScalar<number> | null;
  bookmark_count: SnapshotDiffScalar<number> | null;
  timeline_event_count: SnapshotDiffScalar<number> | null;
  favorite: SnapshotDiffScalar<0 | 1> | null;
  completed: SnapshotDiffScalar<0 | 1> | null;
}

// ---- Notifications (Part 8) ----

export type NotificationPriority = "low" | "normal" | "important" | "critical";

// Mirrors `DEFAULT_CATEGORIES` in backend/dorwy/notifications/service.py.
export type NotificationCategory =
  | "bookmarks"
  | "pinned_notes"
  | "comments"
  | "replies"
  | "journal_entries"
  | "favorite_scenes"
  | "favorite_quotes"
  | "history_events"
  | "import_finished"
  | "metadata_review"
  | "artwork_missing"
  | "snapshot_created"
  | "plugin_errors" // was missing from this union despite being a real backend category
  | "daily_digest";

export interface NotificationItem {
  id: number;
  category: NotificationCategory;
  priority: NotificationPriority;
  title: string;
  body: string | null;
  media_id: number | null;
  created_at: string;
  read_at: string | null;
}

export type NotificationPreferences = Record<NotificationCategory, boolean>;

export interface QuietModeWindow {
  start: string; // "HH:MM"
  end: string; // "HH:MM", may be earlier than start (wraps past midnight)
}

export interface QuietModeConfig {
  enabled: boolean;
  schedule: QuietModeWindow[];
}

export interface Anniversary {
  id: number;
  media_id: number;
  action: string;
  created_at: string;
  title: string;
  media_type: MediaType;
  years_ago: number;
}

export interface JournalMemory {
  id: number;
  media_id: number;
  title: string | null;
  content: string;
  mood: string | null;
  effective_date: string;
  media_title: string;
  media_type: MediaType;
  years_ago: number;
}

export interface DailyDigestResult {
  date: string;
  anniversaries: Anniversary[];
  journal_memories: JournalMemory[];
  notified: boolean;
}

// ---- Workspace Layouts (Part 10: COMMAND PALETTE & PRODUCTIVITY) ----
// Deliberately narrow: a workspace saves the settings that are
// genuinely layout state today (sidebar + thumbnail size), not every
// key in Settings, see migration 0012's comment for why theme and
// sort order stay global instead of per-workspace.
export interface Workspace {
  id: number;
  name: string;
  sidebar_collapsed: "true" | "false";
  thumbnail_size: "small" | "medium" | "large";
  created_at: string;
  updated_at: string;
}

// ---- Automation Engine (Part 9) ----
// Mirrors TRIGGERS / ACTION_TYPES / CONDITION_FIELDS in
// backend/dorwy/automation/service.py, keep in sync by hand, there's
// no codegen between the two yet.

export type AutomationTrigger =
  | "media_imported"
  | "media_completed"
  | "rating_changed"
  | "bookmark_created"
  | "favorited"
  | "unfavorited"
  | "pinned"
  | "unpinned"
  | "tag_added"
  | "journal_entry_created"
  | "note_created"
  | "reply_added"
  | "snapshot_created"
  | "collection_changed"
  | "schedule";

export type AutomationPriority = "low" | "normal" | "high" | "critical";

export type ConditionOperator = "equals" | "at_least" | "at_most";

export type ConditionField =
  | "media_type"
  | "rating"
  | "genre"
  | "collection"
  | "tag"
  | "language"
  | "country"
  | "runtime_seconds"
  | "year"
  | "completed"
  | "favorite"
  | "pinned";

export interface AutomationCondition {
  field: ConditionField;
  operator: ConditionOperator;
  value: string | number | boolean;
}

export type AutomationActionType =
  | "add_tag"
  | "remove_tag"
  | "add_collection"
  | "remove_collection"
  | "create_bookmark"
  | "create_timeline_event"
  | "create_notification"
  | "set_favorite"
  | "set_pinned"
  | "set_archived"
  | "set_hidden"
  | "create_journal_entry"
  | "create_snapshot"
  | "create_note"
  | "mark_metadata_verified";

// Loose on purpose (Record<string, unknown> for the type-specific
// fields), each action type has a different shape (tag_name,
// collection_id, content, ...) and this is what gets sent straight
// through to the backend, which validates it for real.
export interface AutomationAction {
  type: AutomationActionType;
  [key: string]: unknown;
}

export interface AutomationScheduleConfig {
  frequency: "daily" | "weekly" | "monthly" | "yearly";
  day_of_week?: number;
  day_of_month?: number;
  at?: string;
}

export interface AutomationRule {
  id: number;
  name: string;
  description: string | null;
  group_name: string | null;
  enabled: boolean;
  priority: AutomationPriority;
  sort_order: number;
  trigger: AutomationTrigger;
  trigger_config: AutomationScheduleConfig | null;
  conditions: AutomationCondition[];
  actions: AutomationAction[];
  last_run_at: string | null;
  created_at: string;
  updated_at: string;
}

export interface AutomationRuleTestResult {
  rule_id: number;
  media_id: number;
  would_match: boolean;
  would_perform: AutomationAction[];
}

export interface AutomationRuleRun {
  id: number;
  rule_id: number;
  rule_name: string;
  media_id: number | null;
  triggered_by: string;
  actions_performed: AutomationAction[];
  executed_at: string;
  error: string | null;
}

// ---------------------------------------------------------------------
// Command Palette & Productivity (Part 10)
// ---------------------------------------------------------------------

export interface CommandAlias {
  id: number;
  alias: string;
  command_id: string;
  created_at: string;
}

export interface CommandUsage {
  command_id: string;
  use_count: number;
  last_used_at: string;
}

export interface RecentItem {
  id: number;
  item_type: string;
  item_id: string;
  item_label: string | null;
  accessed_at: string;
}

/** action_id -> key combo, e.g. { "undo": "Ctrl+Z" }. */
export type ShortcutMap = Record<string, string>;

export interface ShortcutConflict {
  key_combo: string;
  action_ids: string[];
}

export interface BulkActionResult {
  succeeded: number[];
  failed: { media_id: number; error: string }[];
}

export interface UndoRedoResult {
  undone?: boolean;
  redone?: boolean;
  description: string | null;
}

export interface UndoState {
  can_undo: boolean;
  next_undo_description: string | null;
  can_redo: boolean;
  next_redo_description: string | null;
}

// ---------------------------------------------------------------------
// Identity, links & knowledge graph (Part 11)
// ---------------------------------------------------------------------

/** The object types the identity system knows about, matches
 * backend/dorwy/identity/service.py's ENTITY_TABLES keys. */
export type EntityType =
  | "media"
  | "person"
  | "collection"
  | "tag"
  | "genre"
  | "franchise"
  | "note"
  | "journal_entry"
  | "quote"
  | "favorite_scene"
  | "bookmark"
  | "snapshot"
  | "automation_rule"
  | "attachment";

export interface EntityRef {
  entity_type: EntityType;
  entity_id: number;
}

export interface LinkMatch extends EntityRef {
  label: string | null;
  match_kind: "uuid" | "exact_title" | "original_title" | "alias" | "partial";
  uuid: string;
}

export interface LinkResolution {
  query: string;
  exact: boolean;
  matches: LinkMatch[];
}

export interface ReferenceSyncReport {
  resolved: (LinkMatch & { query: string })[];
  ambiguous: { query: string; candidates: LinkMatch[] }[];
  unresolved: string[];
}

export interface GraphEdge {
  id: number;
  source_type: EntityType;
  source_id: number;
  target_type: EntityType;
  target_id: number;
  relationship_type: string;
  created_at: string;
  // list_relationships() adds target_*; list_backlinks() adds source_*.
  target_label?: string | null;
  target_exists?: boolean;
  source_label?: string | null;
  source_exists?: boolean;
}

export interface ReferenceValidationReport {
  checked: number;
  broken: (GraphEdge & { source_exists: boolean; target_exists: boolean })[];
}

// ---------------------------------------------------------------------
// Insights Engine (Part 12)
// ---------------------------------------------------------------------

export type ActivityCategory = "watch" | "listen" | "learn";
export type CompletionStatus = "not_started" | "in_progress" | "completed";

export interface MediaProfile {
  media_id: number;
  title: string;
  media_type: string;
  activity_category: ActivityCategory;
  first_opened: string | null;
  last_opened: string | null;
  completion_status: CompletionStatus;
  current_rating: number | null;
  rating_history: Rating[];
  journal_count: number;
  notes_count: number;
  bookmarks_count: number;
  favorite_scenes_count: number;
  quotes_count: number;
  snapshots_count: number;
  timeline_events_count: number;
  collections_count: number;
  tags_count: number;
  watch_count?: number;
  listen_count?: number;
  learning_sessions?: number;
}

export interface RatingTrendPoint {
  year: string;
  rating: number;
}

export interface ImportanceFactor {
  factor: string;
  count: number;
  weight: number;
  contribution: number;
}

export interface PersonalImportanceScore {
  media_id: number;
  score: number;
  breakdown: ImportanceFactor[];
}

export interface ActivityTimeline {
  first_imported: string | null;
  first_viewed: string | null;
  most_recent_viewing: string | null;
  longest_break_days: number;
  most_active_year: number | null;
  most_active_month: string | null;
  recent_activity: HistoryEntry[];
}

export interface LearningInsights {
  media_id: number;
  lessons_completed: number;
  lessons_remaining: number;
  hours_studied: number;
  study_sessions: number;
  current_streak_days: number;
  longest_streak_days: number;
  most_reviewed_lessons: { media_id: number; title: string; session_count: number }[];
  notes_written: number;
  journal_entries: number;
  bookmarks: number;
}

export interface MusicInsights {
  listen_count: number;
  listening_time_hours: number;
  favorite_songs: { media_id: number; title: string }[];
  favorite_albums: { media_id: number; title: string }[];
  favorite_artists: { id: number; name: string; song_count: number }[];
  most_played_tracks: { media_id: number; title: string; play_count: number }[];
  lyric_usage: number;
  bookmarks: number;
}

export interface MovieInsights {
  media_id: number;
  watch_count: number;
  viewing_history: WatchSession[];
  completion_history: HistoryEntry[];
  favorite_scenes_count: number;
  quotes_count: number;
  bookmarks_count: number;
  journal_entries_count: number;
}

export interface LibraryInsights {
  total_media: number;
  media_by_type: Record<string, number>;
  total_favorites: number;
  total_pinned: number;
  total_completed: number;
  total_notes: number;
  total_ratings: number;
  average_rating: number | null;
  total_collections: number;
  total_tags: number;
  total_bookmarks: number;
  total_watch_sessions: number;
  total_files: number;
  total_file_size_bytes: number;
  storage_used_bytes: number;
  themes_count: number;
  automation_rules_count: number;
  recent_import_runs: ImportRun[];
}

export interface CollectionInsights {
  collection_id: number;
  media_count: number;
  average_rating: number | null;
  favorite_count: number;
  completion_rate: number;
  watch_time_hours: number;
  listening_time_hours: number;
  learning_time_hours: number;
  recently_added: { id: number; title: string; added_at: string }[];
}

export interface TagInsights {
  tag_id: number;
  name: string;
  usage_count: number;
  related_tags: { id: number; name: string; co_occurrences: number }[];
  associated_collections: { id: number; name: string; media_count: number }[];
  average_rating: number | null;
  associated_genres: { id: number; name: string; media_count: number }[];
}

export type InsightsReportScope = "media_profile" | "library" | "collection" | "tag";
export type InsightsReportFormat = "markdown" | "csv" | "json";

// ---------------------------------------------------------------------
// Job System & Resource Manager (Part 13)
// ---------------------------------------------------------------------

export type JobStatus = "pending" | "running" | "paused" | "completed" | "cancelled" | "failed" | "waiting" | "retrying";
export type JobPriority = "low" | "normal" | "high" | "critical";
export type JobCategory = "import" | "maintenance" | "export" | "cache";

export interface Job {
  id: number;
  job_type: string;
  category: JobCategory | string;
  status: JobStatus;
  priority: JobPriority;
  progress_current: number;
  progress_total: number | null;
  current_step: string | null;
  error_message: string | null;
  depends_on_job_id: number | null;
  created_at: string;
  started_at: string | null;
  finished_at: string | null;
  payload: Record<string, unknown> | null;
  checkpoint: Record<string, unknown> | null;
  result: Record<string, unknown> | null;
}

export interface JobLogEntry {
  id: number;
  job_id: number;
  level: "info" | "warning" | "error";
  message: string;
  created_at: string;
}

export interface ResourceUsage {
  database_size_bytes: number;
  cache_size_bytes: number;
  thumbnail_cache_bytes: number;
  artwork_size_bytes: number;
  search_index_entries: number;
  active_jobs: number;
  open_libraries: number;
  cpu_percent: number | null;
  memory_bytes: number | null;
}

export interface ResourceLimits {
  max_concurrent_jobs: string;
  max_cache_size_mb: string;
  max_thumbnail_cache_mb: string;
  max_search_index_cache_mb: string;
  pause_heavy_jobs_on_battery: string;
  reduce_cpu_on_battery: string;
  delay_indexing_while_media_playing: string;
}

export interface CacheBreakdown {
  total_bytes: number;
  by_subfolder: Record<string, number>;
}

export interface BackupEntry {
  path: string;
  name: string;
  size_bytes: number;
  created_at: string;
}

export interface IntegrityCheckResult {
  ok: boolean;
  messages: string[];
}

// ---------------------------------------------------------------------
// Health Center (Part 14)
// ---------------------------------------------------------------------

export type HealthSeverity = "ok" | "info" | "warning" | "critical";
export type HealthScoreLabel = "excellent" | "good" | "needs_attention" | "warning" | "critical";

export interface HealthIssue {
  check: string;
  severity: HealthSeverity;
  count: number;
  summary: string;
  repair_action: string | null;
  sample_ids: (number | string)[];
}

export interface HealthReport {
  score_label: HealthScoreLabel;
  score_value: number;
  issue_count: number;
  critical_count: number;
  warning_count: number;
  checks: HealthIssue[];
}

export interface HealthScoreSummary {
  score_label: HealthScoreLabel;
  score_value: number;
  issue_count: number;
  critical_count: number;
  warning_count: number;
}

export interface HealthHistoryEntry {
  id: number;
  score_label: HealthScoreLabel;
  score_value: number;
  issue_count: number;
  critical_count: number;
  warning_count: number;
  created_at: string;
}

export interface HealthHistoryDetail extends HealthHistoryEntry {
  report: HealthReport;
}

export type MaintenanceProfileName = "minimal" | "balanced" | "power_user" | "custom";
export type HealthCheckSchedule = "daily" | "weekly" | "monthly" | "only_on_startup" | "only_on_demand" | "never";

export interface MaintenanceProfile {
  profile: MaintenanceProfileName;
  health_check_schedule: HealthCheckSchedule;
  health_background_validation: string;
  health_maintenance_reminders: string;
  health_automatic_recommendations: string;
}

export interface BackupValidationResult {
  exists: boolean;
  readable: boolean;
  matches_current_version: boolean;
  contains_required_data: boolean;
  ok: boolean;
  media_count?: number;
}

// ---------------------------------------------------------------------
// Plugin SDK & Extension System (Part 15)
// ---------------------------------------------------------------------

export type PluginCapability =
  | "metadata_provider"
  | "artwork_provider"
  | "importer"
  | "exporter"
  | "theme"
  | "workspace"
  | "automation_action"
  | "automation_trigger"
  | "notification_provider"
  | "timeline_event"
  | "media_type"
  | "search_provider"
  | "statistics_provider"
  | "health_check"
  | "background_job"
  | "command_palette_command"
  | "settings_page"
  | "ui_panel"
  | "context_menu_action";

export type PluginPermission =
  | "read_database"
  | "create_timeline_events"
  | "create_notifications"
  | "create_jobs"
  | "read_metadata"
  | "register_commands"
  | "access_settings"
  | "import_data"
  | "export_data";

export type PluginState = "installed" | "enabled" | "disabled";

export interface PluginManifest {
  id: string;
  name: string;
  version: string;
  description?: string;
  author?: string;
  sdk_version: string;
  capabilities?: PluginCapability[];
  permissions?: PluginPermission[];
  subscribes_to?: string[];
}

export interface Plugin {
  id: string;
  name: string;
  version: string;
  description: string | null;
  author: string | null;
  sdk_version: string;
  state: PluginState;
  capabilities: PluginCapability[];
  permissions_requested: PluginPermission[];
  permissions_granted: PluginPermission[];
  disabled_reason: string | null;
  error_count: number;
  entry_point: string | null;
  installed_at: string;
  updated_at: string;
  last_reloaded_at: string | null;
}

// ---- Plugin Runtime (Part 15) ----
export interface PluginRunResult {
  ran: boolean;
  reason?: "not_enabled" | "safe_mode_active" | "no_entry_point" | "entry_point_missing" | "timeout" | "crashed" | "invalid_response" | "response_too_large" | "spawn_failed";
  executed?: Array<{ type: string; [key: string]: unknown }>;
  failed?: Array<{ type?: string; error: string }>;
  log?: string | null;
  stderr?: string;
}

export interface PluginCapabilityEntry {
  id: number;
  plugin_id: string;
  plugin_name: string;
  plugin_state: PluginState;
  capability_type: PluginCapability;
  capability_key: string;
  config: Record<string, unknown>;
  created_at: string;
}

export interface PluginEventLogEntry {
  id: number;
  plugin_id: string;
  event_name: string;
  payload: Record<string, unknown>;
  created_at: string;
}

export interface PluginError {
  id: number;
  plugin_id: string;
  message: string;
  context: Record<string, unknown> | null;
  created_at: string;
}

// ---------------------------------------------------------------------
// Portability: Import / Export / Archive (Part 15)
// ---------------------------------------------------------------------

export const PORTABILITY_SUB_ENTITY_TYPES = [
  "notes",
  "journal_entries",
  "bookmarks",
  "quotes",
  "snapshots",
  "ratings",
  "tags",
  "relationships",
  "attachments",
  "metadata",
] as const;
export type PortabilitySubEntityType = (typeof PORTABILITY_SUB_ENTITY_TYPES)[number];

export type ImportMode = "merge" | "replace" | "skip_existing";

export interface ExportPackageResult {
  path: string;
  compressed: boolean;
  media_count: number;
  asset_count?: number;
}

export interface ImportSummary {
  media_created: number;
  media_matched: number;
  media_fields_filled: number;
  sub_entities_created: number;
  sub_entities_skipped: number;
  collections_created: number;
  collections_matched: number;
  automation_rules_imported: number;
  media_items: Array<{
    title: string;
    match: "existing" | "new";
    media_id?: number;
    action: string;
    sub_entities: { created: number; skipped: number };
  }>;
  dry_run: boolean;
  package_version: string;
}

export interface PortabilityImportRun {
  id: number;
  source_path: string;
  mode: ImportMode;
  dry_run: boolean;
  package_version: string;
  summary: ImportSummary;
  created_at: string;
}

// ---- Migrating from other tools (Part 17: Letterboxd) ----
export interface LetterboxdImportSummary {
  ratings_imported: number;
  watch_sessions_imported: number;
  reviews_imported: number;
  favorites_imported: number;
  watchlist_added: number;
  skipped: number;
  created_media: Array<{ title: string; year: number | null; media_id?: number }>;
  media_created: number;
  files_found: string[];
  dry_run: boolean;
}

export interface ArchiveExportResult {
  destination: string;
  media_count: number;
}

// ---------------------------------------------------------------------
// Testing, Diagnostics, Safe Mode & Recovery (Part 16)
// ---------------------------------------------------------------------

export type LogLevel = "debug" | "info" | "warning" | "error";

export interface LogEntry {
  id: number;
  level: LogLevel;
  component: string;
  message: string;
  context: Record<string, unknown> | null;
  created_at: string;
}

export interface SafeModeStatus {
  safe_mode_enabled: boolean;
}

export type DiagnosticStatus = "pass" | "warning" | "fail" | "not_applicable";

export interface DiagnosticCheckResult {
  name: string;
  status: DiagnosticStatus;
  message: string;
  [key: string]: unknown;
}

export interface DiagnosticSection {
  checks: DiagnosticCheckResult[];
  healthy: boolean;
  [key: string]: unknown;
}

export const DIAGNOSTIC_CHECK_NAMES = [
  "database",
  "search",
  "plugins",
  "themes",
  "workspaces",
  "automation",
  "health",
] as const;
export type DiagnosticCheckName = (typeof DIAGNOSTIC_CHECK_NAMES)[number];

export interface DiagnosticsReport {
  checks_run: DiagnosticCheckName[];
  results: Partial<Record<DiagnosticCheckName, DiagnosticSection>>;
  healthy: boolean;
}

export interface BenchmarkResult {
  name: string;
  iterations: number;
  total_ms: number;
  avg_ms: number;
  min_ms: number;
  max_ms: number;
  skipped?: boolean;
  reason?: string;
}

export interface BenchmarkReport {
  results: Partial<Record<"search" | "database" | "thumbnail" | "metadata", BenchmarkResult>>;
}

export interface DiagnosticSnapshot {
  application_version: string;
  database_version: number;
  database_version_current: boolean;
  operating_system: { system: string; release: string; machine: string };
  installed_plugins: number;
  enabled_plugins: number;
  theme: string | null;
  workspace: null;
  safe_mode_active: boolean;
  resource_usage: Record<string, unknown>;
  job_queue: Record<string, number>;
  recent_error_count: number;
  recent_errors: Array<{ component: string; message: string; created_at: string }>;
  health_summary: { score_label: string; score_value: number; issue_count: number };
  search_index_entries: number;
  configuration_summary: Record<string, string>;
}

export interface RecoveryHistoryEntry {
  id: number;
  action_type: "repair" | "diagnostic" | "benchmark" | "reset";
  action_name: string;
  outcome: "success" | "failure";
  result: Record<string, unknown>;
  created_at: string;
}

export const RECOVERY_REPAIRS = [
  "repair_broken_references",
  "rebuild_search_index",
  "optimize_database",
  "vacuum_database",
  "clear_cache",
  "reset_configuration",
  "reset_theme",
  "disable_all_plugins",
] as const;
export type RecoveryRepairName = (typeof RECOVERY_REPAIRS)[number];

// ---------------------------------------------------------------------
// Compatibility, Migration & Long-Term Sustainability (Part 17)
// ---------------------------------------------------------------------

export interface VersionInfo {
  application_version: string;
  database_version: number;
  plugin_sdk_versions_supported: string[];
  export_format_version: string;
  configuration_version: string | null;
  migration_count: number;
}

export interface MigrationHistoryEntry {
  version: number;
  description: string;
  applied_at: string;
}

export interface PendingMigration {
  version: number;
  description: string;
}

export interface MigrationPreview {
  current_version: number;
  latest_available_version: number;
  up_to_date: boolean;
  pending_migrations: PendingMigration[];
  estimated_duration: string;
  backup_recommended: boolean;
}

export interface MigrationReport {
  version_from: number;
  version_to: number;
  actions_performed: MigrationHistoryEntry[];
  warnings: string[];
  errors: string[];
  recommendations: string[];
  duration_ms: number;
  backup_path: string | null;
}

export interface MigrationReportEntry {
  id: number;
  action_type: "migration";
  action_name: string;
  outcome: "success" | "failure";
  result: MigrationReport;
  created_at: string;
}

export interface RollbackExplanation {
  rollback_supported: boolean;
  reason: string;
  recommended_action: string;
}

export interface DeprecatedSettingInUse {
  key: string;
  reason: string;
}
