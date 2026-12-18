"""Entry point invoked by the Tauri (Rust) shell.

Dorwy's architecture (Part 2) calls for "Tauri Commands whenever
practical", with Python doing the actual work. This module is the
bridge: Rust spawns ``python3 -m dorwy.cli``, writes one JSON object to
its stdin, and reads exactly one JSON object back from its stdout.

Request shape (stdin):
    {"command": "list_media", "args": {"media_type": "movie"}, "db_path": "/path/to/library.db"}

Response shape (stdout), always exactly one of:
    {"ok": true,  "data": <result>}
    {"ok": false, "error": "message", "error_type": "ValueError"}

Every command below maps directly onto a single service-layer function —
this file does no business logic of its own, only dispatch. The
registry is grouped to match `src-tauri/src/commands.rs` 1:1; if you add
a Tauri command, add its Python counterpart here with the same name.
"""

from __future__ import annotations

import json
import sys
from typing import Any, Callable

from pathlib import Path

from dorwy.artwork import service as artwork_service
from dorwy.attachments import service as attachments_service
from dorwy.automation import service as automation_service
from dorwy.bookmarks import service as bookmarks_service
from dorwy.bulk import service as bulk_service
from dorwy.collections import service as collections_service
from dorwy.command_palette import service as command_palette_service
from dorwy.db.connection import ensure_library
from dorwy.diagnostics import service as diagnostics_service
from dorwy.export import service as export_service
from dorwy.favorite_scenes import service as favorite_scenes_service
from dorwy.franchises import service as franchises_service
from dorwy.history import service as history_service
from dorwy.identity import service as identity_service
from dorwy.importers import letterboxd as letterboxd_service
from dorwy.health import service as health_service
from dorwy.insights import service as insights_service
from dorwy.jobs import resources as resources_service
from dorwy.jobs import runners as job_runners
from dorwy.jobs import service as jobs_service
from dorwy.journal import service as journal_service
from dorwy.library import roots as library_roots_service
from dorwy.library import scanner as library_scanner
from dorwy.library import service as library_service
from dorwy.library import watcher as watcher_service
from dorwy.logs import service as logs_service
from dorwy.lyrics import service as lyrics_service
from dorwy.metadata import duplicates as duplicates_service
from dorwy.metadata import enrichment as enrichment_service
from dorwy.metadata import import_log as import_log_service
from dorwy.metadata import integrity as integrity_service
from dorwy.metadata import service as metadata_service
from dorwy.migration import service as migration_service
from dorwy.notes import service as notes_service
from dorwy.notifications import digest as digest_service
from dorwy.playback import service as playback_service
from dorwy.notifications import service as notifications_service
from dorwy.plugins import runtime as plugins_runtime
from dorwy.plugins import service as plugins_service
from dorwy.portability import crypto as crypto_service
from dorwy.portability import service as portability_service
from dorwy.quotes import service as quotes_service
from dorwy.ratings import service as ratings_service
from dorwy.relationships import service as relationships_service
from dorwy.search import semantic as semantic_service
from dorwy.search import service as search_service
from dorwy.settings import service as settings_service
from dorwy.shortcuts import service as shortcuts_service
from dorwy.snapshots import service as snapshots_service
from dorwy.stats import service as stats_service
from dorwy.tags import service as tags_service
from dorwy.timeline import service as timeline_service
from dorwy.undo import service as undo_service
from dorwy.watch_history import service as watch_history_service
from dorwy.workspaces import service as workspaces_service


def _cmd_init_library(conn) -> dict:
    rows = conn.execute(
        "SELECT version, description, applied_at FROM schema_migrations ORDER BY version"
    ).fetchall()
    return {"applied_migrations": [dict(row) for row in rows]}


def _cmd_scan_folder(conn, **kwargs) -> dict:
    return library_scanner.scan_folder(conn, **kwargs).as_dict()


# A jump of two points or more (on the 0-10 `overall` scale) is treated as
# a milestone worth freezing (Part 8: SNAPSHOT TYPES lists "Major Rating
# Change" as an automatic trigger). No previous rating (first time rating
# something) is not itself a "change", so it never triggers this.
MAJOR_RATING_CHANGE_THRESHOLD = 2.0


def _cmd_add_rating(conn, **kwargs) -> dict:
    media_id = kwargs.get("media_id")
    previous = ratings_service.get_latest_rating(conn, media_id) if media_id is not None else None
    result = ratings_service.add_rating(conn, **kwargs)
    new_overall = kwargs.get("overall")
    if (
        media_id is not None
        and previous is not None
        and previous.get("overall") is not None
        and new_overall is not None
        and abs(new_overall - previous["overall"]) >= MAJOR_RATING_CHANGE_THRESHOLD
    ):
        snapshots_service.maybe_create_automatic_snapshot(conn, media_id, "major_rating_change")
    if media_id is not None:
        _dispatch_event(conn, "rating_changed", media_id)
    return result


# ---------------------------------------------------------------------
# Automation event dispatch (Part 9: EVENT DRIVEN ARCHITECTURE).
#
# These wrappers call the real service function first, then dispatch
# the matching event — always at depth=0, since these are the actual
# top-level, user-caused actions. automation/service.py's own
# _execute_action calls the underlying service functions directly
# (never through cli.py), so an automation-triggered tag/collection/etc.
# change is never double-dispatched here. See
# docs/ARCHITECTURE.md ("Why event dispatch lives in cli.py") for why
# this can't live inside the service functions themselves.
#
# Every one of these events also reaches Part 15's plugin event bus
# (`plugins_service.dispatch_plugin_event`) via the same `_dispatch_event`
# helper — one call site, two listeners, exactly the "Plugins
# communicate through the Event System" integration Part 15 describes.
#
# As of `plugins/runtime.py`, a third thing happens here too: for
# every plugin `dispatch_plugin_event` actually logged (i.e.
# subscribed AND enabled), its own code — if it declared an
# `entry_point` — is run right here, synchronously, before this
# command returns. `_PLUGINS_DIR` is a module-level value rather than
# a threaded parameter deliberately: `main()` is the only place
# `plugins_dir` is ever known (derived from `db_path`, same as
# `assets_dir`/`cache_dir`), and `_dispatch_event` is called from over
# a dozen `_cmd_*` wrappers scattered through this file — threading a
# new parameter through all of them would be a large, mechanical
# change for what's ultimately one value, set once, at the start of
# this always-fresh-per-invocation process (see this module's own
# docstring on why that's safe here and wouldn't be in a long-lived
# server). Known, accepted limitation, not an oversight: this makes
# plugin execution synchronous with the command that triggered it — a
# slow or many-plugin-subscribed event adds real latency to whatever
# command dispatched it. A background job queue for plugin execution
# is future work, not attempted this pass.
# ---------------------------------------------------------------------

_PLUGINS_DIR: object = None


def _dispatch_event(conn, event: str, media_id: int) -> None:
    automation_service.dispatch_event(conn, event, media_id)
    logged = plugins_service.dispatch_plugin_event(conn, event, {"media_id": media_id})
    if _PLUGINS_DIR is not None:
        for entry in logged:
            plugins_runtime.run_plugin(conn, _PLUGINS_DIR, entry["plugin_id"], event, {"media_id": media_id})


def _cmd_scan_folder(conn, **kwargs) -> dict:
    result = library_scanner.scan_folder(conn, **kwargs).as_dict()
    for media_id in result.get("added_media_ids", []):
        _dispatch_event(conn, "media_imported", media_id)
    return result


def _cmd_set_completed(conn, **kwargs) -> dict:
    result = library_service.set_completed(conn, **kwargs)
    if kwargs.get("completed") and kwargs.get("media_id") is not None:
        _dispatch_event(conn, "media_completed", kwargs["media_id"])
    return result


def _record_toggle_undo(conn, media_id: int, field: str, title: str, previous_value: bool, new_value: bool) -> None:
    verb = field.capitalize() if new_value else f"Un{field}"
    undo_service.record_undoable_action(
        conn,
        "media_field_toggle",
        f"{verb} '{title}'",
        {"media_id": media_id, "field": field, "previous_value": previous_value, "new_value": new_value},
    )


def _cmd_toggle_favorite(conn, **kwargs) -> dict:
    media_id = kwargs.get("media_id")
    before = library_service.get_media(conn, media_id) if media_id is not None else None
    result = library_service.toggle_favorite(conn, **kwargs)
    if media_id is not None:
        new_value = bool(result.get("favorite"))
        _dispatch_event(conn, "favorited" if new_value else "unfavorited", media_id)
        _record_toggle_undo(conn, media_id, "favorite", result.get("title", "item"), not new_value, new_value)
    return result


def _cmd_toggle_pinned(conn, **kwargs) -> dict:
    media_id = kwargs.get("media_id")
    result = library_service.toggle_pinned(conn, **kwargs)
    if media_id is not None:
        new_value = bool(result.get("pinned"))
        _dispatch_event(conn, "pinned" if new_value else "unpinned", media_id)
        _record_toggle_undo(conn, media_id, "pinned", result.get("title", "item"), not new_value, new_value)
    return result


def _cmd_set_favorite(conn, **kwargs) -> dict:
    media_id = kwargs.get("media_id")
    before = library_service.get_media(conn, media_id) if media_id is not None else None
    result = library_service.set_favorite(conn, **kwargs)
    if media_id is not None and before is not None and bool(before.get("favorite")) != bool(result.get("favorite")):
        new_value = bool(result.get("favorite"))
        _dispatch_event(conn, "favorited" if new_value else "unfavorited", media_id)
        _record_toggle_undo(conn, media_id, "favorite", result.get("title", "item"), not new_value, new_value)
    return result


def _cmd_set_pinned(conn, **kwargs) -> dict:
    media_id = kwargs.get("media_id")
    before = library_service.get_media(conn, media_id) if media_id is not None else None
    result = library_service.set_pinned(conn, **kwargs)
    if media_id is not None and before is not None and bool(before.get("pinned")) != bool(result.get("pinned")):
        new_value = bool(result.get("pinned"))
        _dispatch_event(conn, "pinned" if new_value else "unpinned", media_id)
        _record_toggle_undo(conn, media_id, "pinned", result.get("title", "item"), not new_value, new_value)
    return result


def _cmd_set_archived(conn, **kwargs) -> dict:
    media_id = kwargs.get("media_id")
    before = library_service.get_media(conn, media_id) if media_id is not None else None
    result = library_service.set_archived(conn, **kwargs)
    if media_id is not None and before is not None and bool(before.get("archived")) != bool(result.get("archived")):
        new_value = bool(result.get("archived"))
        _record_toggle_undo(conn, media_id, "archived", result.get("title", "item"), not new_value, new_value)
    return result


def _cmd_set_hidden(conn, **kwargs) -> dict:
    media_id = kwargs.get("media_id")
    before = library_service.get_media(conn, media_id) if media_id is not None else None
    result = library_service.set_hidden(conn, **kwargs)
    if media_id is not None and before is not None and bool(before.get("hidden")) != bool(result.get("hidden")):
        new_value = bool(result.get("hidden"))
        _record_toggle_undo(conn, media_id, "hidden", result.get("title", "item"), not new_value, new_value)
    return result


def _cmd_add_bookmark(conn, **kwargs) -> dict:
    result = bookmarks_service.add_bookmark(conn, **kwargs)
    if kwargs.get("media_id") is not None:
        _dispatch_event(conn, "bookmark_created", kwargs["media_id"])
    return result


def _cmd_tag_media(conn, **kwargs) -> dict:
    result = tags_service.tag_media(conn, **kwargs)
    media_id = kwargs.get("media_id")
    if media_id is not None:
        _dispatch_event(conn, "tag_added", media_id)
        undo_service.record_undoable_action(
            conn,
            "media_tag",
            f"Tagged #{media_id} with '{kwargs.get('tag_name')}'",
            {"media_id": media_id, "tag_name": kwargs.get("tag_name"), "operation": "add"},
        )
    return result


def _cmd_untag_media(conn, **kwargs) -> None:
    result = tags_service.untag_media(conn, **kwargs)
    media_id = kwargs.get("media_id")
    if media_id is not None:
        undo_service.record_undoable_action(
            conn,
            "media_tag",
            f"Removed tag '{kwargs.get('tag_name')}' from #{media_id}",
            {"media_id": media_id, "tag_name": kwargs.get("tag_name"), "operation": "remove"},
        )
    return result


def _cmd_add_journal_entry(conn, **kwargs) -> dict:
    result = journal_service.add_journal_entry(conn, **kwargs)
    identity_service.sync_references_from_text(conn, "journal_entry", result["id"], kwargs.get("content", ""))
    if kwargs.get("media_id") is not None:
        _dispatch_event(conn, "journal_entry_created", kwargs["media_id"])
    return result


def _cmd_edit_journal_entry(conn, **kwargs) -> dict:
    result = journal_service.edit_journal_entry(conn, **kwargs)
    identity_service.sync_references_from_text(conn, "journal_entry", result["id"], kwargs.get("content", ""))
    return result


def _cmd_add_quote(conn, **kwargs) -> dict:
    result = quotes_service.add_quote(conn, **kwargs)
    identity_service.sync_references_from_text(conn, "quote", result["id"], kwargs.get("quote_text", ""))
    return result


def _cmd_edit_quote(conn, **kwargs) -> dict:
    result = quotes_service.edit_quote(conn, **kwargs)
    identity_service.sync_references_from_text(conn, "quote", result["id"], kwargs.get("quote_text", ""))
    return result


def _cmd_add_note(conn, **kwargs) -> dict:
    result = notes_service.add_note(conn, **kwargs)
    identity_service.sync_references_from_text(conn, "note", result["id"], kwargs.get("markdown_content", ""))
    if kwargs.get("media_id") is not None:
        event = "reply_added" if kwargs.get("parent_note_id") is not None else "note_created"
        _dispatch_event(conn, event, kwargs["media_id"])
    return result


def _cmd_edit_note(conn, **kwargs) -> dict:
    result = notes_service.edit_note(conn, **kwargs)
    identity_service.sync_references_from_text(conn, "note", result["id"], kwargs.get("markdown_content", ""))
    return result


def _cmd_create_snapshot(conn, **kwargs) -> dict:
    result = snapshots_service.create_snapshot(conn, **kwargs)
    if kwargs.get("media_id") is not None:
        _dispatch_event(conn, "snapshot_created", kwargs["media_id"])
    return result


def _cmd_add_media_to_collection(conn, **kwargs) -> None:
    result = collections_service.add_media_to_collection(conn, **kwargs)
    media_id = kwargs.get("media_id")
    if media_id is not None:
        _dispatch_event(conn, "collection_changed", media_id)
        undo_service.record_undoable_action(
            conn,
            "media_collection",
            f"Added #{media_id} to collection #{kwargs.get('collection_id')}",
            {"media_id": media_id, "collection_id": kwargs.get("collection_id"), "operation": "add"},
        )
    return result


def _cmd_remove_media_from_collection(conn, **kwargs) -> None:
    result = collections_service.remove_media_from_collection(conn, **kwargs)
    media_id = kwargs.get("media_id")
    if media_id is not None:
        _dispatch_event(conn, "collection_changed", media_id)
        undo_service.record_undoable_action(
            conn,
            "media_collection",
            f"Removed #{media_id} from collection #{kwargs.get('collection_id')}",
            {"media_id": media_id, "collection_id": kwargs.get("collection_id"), "operation": "remove"},
        )
    return result


COMMANDS: dict[str, Callable[..., Any]] = {
    # -- Library (Part 5) ------------------------------------------------
    "init_library": _cmd_init_library,
    "scan_folder": _cmd_scan_folder,
    "list_media": library_service.list_media,
    "count_media": library_service.count_media,
    "get_media": library_service.get_media,
    # -- Playback hand-off: open a file with the OS default app (no player of Dorwy's own) --
    "get_media_files": playback_service.get_media_files,
    "open_file_in_default_app": playback_service.open_file_in_default_app,
    "toggle_favorite": _cmd_toggle_favorite,
    "toggle_pinned": _cmd_toggle_pinned,
    "set_completed": _cmd_set_completed,
    "set_favorite": _cmd_set_favorite,
    "set_pinned": _cmd_set_pinned,
    "set_archived": _cmd_set_archived,
    "set_hidden": _cmd_set_hidden,
    "rename_media": library_service.rename_media,
    # Imported-root management: list every folder ever imported,
    # preview what removing it would trash, and actually remove it
    # (soft-delete only — files on disk are never touched).
    "list_imported_roots": library_roots_service.list_imported_roots,
    "preview_remove_imported_root": library_roots_service.preview_remove_imported_root,
    "remove_imported_root": library_roots_service.remove_imported_root,
    "removed_root_info": library_roots_service.removed_root_info,
    "list_removed_roots": library_roots_service.list_removed_roots,
    "bulk_restore_media": library_service.bulk_restore_media,
    "trash_media": library_service.trash_media,
    "restore_media": library_service.restore_media,
    "list_trash": library_service.list_trash,
    "purge_trashed_media": library_service.purge_trashed_media,
    "purge_all_trashed_media": library_service.purge_all_trashed_media,
    # -- Notes (Part 3 & 4) -----------------------------------------------
    "add_note": _cmd_add_note,
    "list_notes": notes_service.list_notes,
    "edit_note": _cmd_edit_note,
    "get_note_revisions": notes_service.get_note_revisions,
    "restore_note_revision": notes_service.restore_note_revision,
    "toggle_note_pinned": notes_service.toggle_note_pinned,
    "toggle_note_favorite": notes_service.toggle_note_favorite,
    # -- Ratings (Part 3) --------------------------------------------------
    "add_rating": _cmd_add_rating,
    "get_rating_history": ratings_service.get_rating_history,
    "get_latest_rating": ratings_service.get_latest_rating,
    # -- Search (Part 2 & 4) -----------------------------------------------
    "search": search_service.search,
    "count_search": search_service.count_search,
    # -- Settings (Part 3) -------------------------------------------------
    "get_setting": settings_service.get_setting,
    "set_setting": settings_service.set_setting,
    "all_settings": settings_service.all_settings,
    # -- Collections (Part 3, 4 & 5) ----------------------------------------
    "create_collection": collections_service.create_collection,
    "get_collection": collections_service.get_collection,
    "list_collections": collections_service.list_collections,
    "add_media_to_collection": _cmd_add_media_to_collection,
    "remove_media_from_collection": _cmd_remove_media_from_collection,
    "list_collection_media": collections_service.list_collection_media,
    "count_collection_media": collections_service.count_collection_media,
    "list_collections_for_media": collections_service.list_collections_for_media,
    "merge_collections": collections_service.merge_collections,
    # -- Tags (Part 3 & 4) ---------------------------------------------------
    "tag_media": _cmd_tag_media,
    "untag_media": _cmd_untag_media,
    "list_tags_for_media": tags_service.list_tags_for_media,
    "list_all_tags": tags_service.list_all_tags,
    "list_media_by_tag": tags_service.list_media_by_tag,
    "count_media_by_tag": tags_service.count_media_by_tag,
    "merge_tags": tags_service.merge_tags,
    # -- Bookmarks (Part 3 & 4) -----------------------------------------------
    "add_bookmark": _cmd_add_bookmark,
    "list_bookmarks": bookmarks_service.list_bookmarks,
    "touch_bookmark": bookmarks_service.touch_bookmark,
    "list_continue_bookmarks": bookmarks_service.list_continue_bookmarks,
    "list_all_bookmarks": bookmarks_service.list_all_bookmarks,
    # -- Timeline (Part 4 & 7) -----------------------------------------------------
    "list_timeline": timeline_service.list_timeline,
    # -- Relationships: people & genres (Part 3) --------------------------------
    "add_person": relationships_service.add_person,
    "remove_person": relationships_service.remove_person,
    "list_people_for_media": relationships_service.list_people_for_media,
    "list_media_by_person": relationships_service.list_media_by_person,
    "merge_people": relationships_service.merge_people,
    "add_genre": relationships_service.add_genre,
    "remove_genre": relationships_service.remove_genre,
    "list_genres_for_media": relationships_service.list_genres_for_media,
    "list_media_by_genre": relationships_service.list_media_by_genre,
    # -- Watch history (Part 3) ---------------------------------------------------
    "record_watch_session": watch_history_service.record_watch_session,
    "get_watch_history": watch_history_service.get_watch_history,
    "list_recently_watched": watch_history_service.list_recently_watched,
    # -- History audit feed (Part 3) -----------------------------------------------
    "list_recent_history": history_service.list_recent_history,
    "list_history_for_media": history_service.list_history_for_media,
    # -- Attachments (Part 3) ---------------------------------------------------------
    "add_attachment": attachments_service.add_attachment,
    "list_attachments": attachments_service.list_attachments,
    "remove_attachment": attachments_service.remove_attachment,
    # -- Lyrics (Part 3) -----------------------------------------------------------------
    "add_lyrics": lyrics_service.add_lyrics,
    "list_lyrics": lyrics_service.list_lyrics,
    "get_latest_lyrics": lyrics_service.get_latest_lyrics,
    # -- Franchises (Part 3) -------------------------------------------------------------
    "create_franchise": franchises_service.create_franchise,
    "get_franchise": franchises_service.get_franchise,
    "list_franchises": franchises_service.list_franchises,
    "set_media_franchise": franchises_service.set_media_franchise,
    "list_media_by_franchise": franchises_service.list_media_by_franchise,
    # -- Statistics (Part 4) --------------------------------------------------------------
    "get_library_stats": stats_service.get_library_stats,
    # -- Metadata Engine: field confidence, ownership & locking (Part 6) ------------------
    "get_field_states": metadata_service.get_field_states,
    "set_field_from_user": metadata_service.set_field_from_user,
    "lock_field": metadata_service.lock_field,
    "unlock_field": metadata_service.unlock_field,
    "get_field_history": metadata_service.get_field_history,
    # -- Metadata Engine: duplicates, integrity & import log (Part 6) ---------------------
    "find_possible_duplicates": duplicates_service.find_possible_duplicates,
    "verify_media_files": integrity_service.verify_media_files,
    "list_missing_media": integrity_service.list_missing_media,
    "list_import_runs": import_log_service.list_import_runs,
    # -- Artwork: poster/backdrop/gallery/thumbnails (Part 6) -----------------------------
    # add_artwork, add_gallery_image, generate_thumbnail and
    # generate_thumbnails_batch are registered dynamically in main() —
    # they need assets_dir/cache_dir, which are derived from db_path
    # per-request rather than fixed at import time.
    "list_artwork": artwork_service.list_artwork,
    "set_favorite_artwork": artwork_service.set_favorite_artwork,
    "remove_artwork": artwork_service.remove_artwork,
    "list_gallery": artwork_service.list_gallery,
    "remove_gallery_image": artwork_service.remove_gallery_image,
    "toggle_gallery_favorite": artwork_service.toggle_gallery_favorite,
    # -- Journal & Memories (Part 7) -------------------------------------------------------
    "add_journal_entry": _cmd_add_journal_entry,
    "get_journal_entry": journal_service.get_journal_entry,
    "list_journal_entries": journal_service.list_journal_entries,
    "edit_journal_entry": _cmd_edit_journal_entry,
    "get_journal_entry_revisions": journal_service.get_journal_entry_revisions,
    "tag_journal_entry": journal_service.tag_journal_entry,
    "list_tags_for_journal_entry": journal_service.list_tags_for_journal_entry,
    # -- Quotes (Part 7) --------------------------------------------------------------------
    "add_quote": _cmd_add_quote,
    "get_quote": quotes_service.get_quote,
    "list_quotes": quotes_service.list_quotes,
    "edit_quote": _cmd_edit_quote,
    "get_quote_revisions": quotes_service.get_quote_revisions,
    "toggle_quote_favorite": quotes_service.toggle_quote_favorite,
    # -- Favorite scenes (Part 7) -------------------------------------------------------------
    "add_favorite_scene": favorite_scenes_service.add_favorite_scene,
    "get_favorite_scene": favorite_scenes_service.get_favorite_scene,
    "list_favorite_scenes": favorite_scenes_service.list_favorite_scenes,
    "remove_favorite_scene": favorite_scenes_service.remove_favorite_scene,
    # -- Export (Part 7) ----------------------------------------------------------------------
    "export_media_knowledge": export_service.export_media_knowledge,
    "export_media_knowledge_to_file": export_service.export_media_knowledge_to_file,
    # -- Snapshots (Part 8) -------------------------------------------------------------------
    "create_snapshot": _cmd_create_snapshot,
    "get_snapshot": snapshots_service.get_snapshot,
    "list_snapshots": snapshots_service.list_snapshots,
    "compare_snapshots": snapshots_service.compare_snapshots,
    # -- Notifications (Part 8) --------------------------------------------------------------
    "list_notifications": notifications_service.list_notifications,
    "count_unread_notifications": notifications_service.count_unread,
    "mark_notification_read": notifications_service.mark_read,
    "mark_all_notifications_read": notifications_service.mark_all_read,
    "get_notification_preferences": notifications_service.get_preferences,
    "set_notification_preference": notifications_service.set_preference,
    "get_quiet_mode": notifications_service.get_quiet_mode,
    "set_quiet_mode": notifications_service.set_quiet_mode,
    "list_anniversaries": notifications_service.list_anniversaries,
    "list_journal_memories": notifications_service.list_journal_memories,
    "run_daily_digest": digest_service.run_daily_digest,
    # -- Automation Engine (Part 9) -----------------------------------------------------------
    "create_automation_rule": automation_service.create_rule,
    "get_automation_rule": automation_service.get_rule,
    "list_automation_rules": automation_service.list_rules,
    "update_automation_rule": automation_service.update_rule,
    "enable_automation_rule": automation_service.enable_rule,
    "disable_automation_rule": automation_service.disable_rule,
    "delete_automation_rule": automation_service.delete_rule,
    "duplicate_automation_rule": automation_service.duplicate_rule,
    "export_automation_rule": automation_service.export_rule,
    "import_automation_rule": automation_service.import_rule,
    "test_automation_rule": automation_service.test_rule,
    "list_automation_rule_runs": automation_service.list_rule_runs,
    "clear_automation_rule_runs": automation_service.clear_rule_runs,
    "run_due_scheduled_rules": automation_service.run_due_scheduled_rules,
    # -- Command Palette: aliases, favorites, usage, recent items (Part 10) ------------------
    "add_command_alias": command_palette_service.add_command_alias,
    "remove_command_alias": command_palette_service.remove_command_alias,
    "list_command_aliases": command_palette_service.list_command_aliases,
    "resolve_command_alias": command_palette_service.resolve_command_alias,
    "favorite_command": command_palette_service.favorite_command,
    "unfavorite_command": command_palette_service.unfavorite_command,
    "list_favorite_commands": command_palette_service.list_favorite_commands,
    "record_command_execution": command_palette_service.record_command_execution,
    "list_recent_commands": command_palette_service.list_recent_commands,
    "list_frequent_commands": command_palette_service.list_frequent_commands,
    "record_recent_item": command_palette_service.record_recent_item,
    "list_recent_items": command_palette_service.list_recent_items,
    # -- Shortcuts (Part 10) -------------------------------------------------------------------
    "get_shortcuts": shortcuts_service.get_shortcuts,
    "set_shortcut": shortcuts_service.set_shortcut,
    "reset_shortcut": shortcuts_service.reset_shortcut,
    "reset_all_shortcuts": shortcuts_service.reset_all_shortcuts,
    "detect_shortcut_conflicts": shortcuts_service.detect_shortcut_conflicts,
    "export_shortcuts": shortcuts_service.export_shortcuts,
    "import_shortcuts": shortcuts_service.import_shortcuts,
    # -- Workspace Layouts (Part 10) -------------------------------------------------------------
    "create_workspace": workspaces_service.create_workspace,
    "get_workspace": workspaces_service.get_workspace,
    "list_workspaces": workspaces_service.list_workspaces,
    "rename_workspace": workspaces_service.rename_workspace,
    "update_workspace": workspaces_service.update_workspace,
    "delete_workspace": workspaces_service.delete_workspace,
    "switch_workspace": workspaces_service.switch_workspace,
    # -- Bulk actions over a multi-selection (Part 10) ------------------------------------------
    "bulk_add_tag": bulk_service.bulk_add_tag,
    "bulk_remove_tag": bulk_service.bulk_remove_tag,
    "bulk_set_favorite": bulk_service.bulk_set_favorite,
    "bulk_set_pinned": bulk_service.bulk_set_pinned,
    "bulk_set_archived": bulk_service.bulk_set_archived,
    "bulk_add_to_collection": bulk_service.bulk_add_to_collection,
    "bulk_create_snapshot": bulk_service.bulk_create_snapshot,
    "bulk_verify_metadata": bulk_service.bulk_verify_metadata,
    # -- Undo / redo (Part 10) -----------------------------------------------------------------
    "undo": undo_service.undo,
    "redo": undo_service.redo,
    "get_undo_state": undo_service.get_undo_state,
    # -- Identity, links & knowledge graph (Part 11) --------------------------------------------
    "get_or_create_uuid": identity_service.get_or_create_uuid,
    "resolve_uuid": identity_service.resolve_uuid,
    "add_alias": identity_service.add_alias,
    "remove_alias": identity_service.remove_alias,
    "list_aliases": identity_service.list_aliases,
    "resolve_link": identity_service.resolve_link,
    "add_relationship": identity_service.add_relationship,
    "remove_relationship": identity_service.remove_relationship,
    "list_relationships": identity_service.list_relationships,
    "list_backlinks": identity_service.list_backlinks,
    "validate_references": identity_service.validate_references,
    "repair_broken_references": identity_service.repair_broken_references,
    # -- Insights Engine: profiles, trends, importance score, analytics (Part 12) --------------
    "get_media_profile": insights_service.get_media_profile,
    "get_rating_trend": insights_service.get_rating_trend,
    "get_personal_importance_score": insights_service.get_personal_importance_score,
    "set_personal_importance_enabled": insights_service.set_personal_importance_enabled,
    "get_activity_timeline": insights_service.get_activity_timeline,
    "get_learning_insights": insights_service.get_learning_insights,
    "get_music_insights": insights_service.get_music_insights,
    "get_movie_insights": insights_service.get_movie_insights,
    "get_library_insights": insights_service.get_library_insights,
    "get_collection_insights": insights_service.get_collection_insights,
    "get_tag_insights": insights_service.get_tag_insights,
    "export_insights_report": insights_service.export_insights_report,
    "export_insights_report_to_file": insights_service.export_insights_report_to_file,
    # -- Job Queue (Part 13) ---------------------------------------------------------------------
    "create_job": jobs_service.create_job,
    "get_job": jobs_service.get_job,
    "list_jobs": jobs_service.list_jobs,
    "pause_job": jobs_service.pause_job,
    "resume_job": jobs_service.resume_job,
    "cancel_job": jobs_service.cancel_job,
    "retry_job": jobs_service.retry_job,
    "duplicate_job": jobs_service.duplicate_job,
    "set_job_priority": jobs_service.set_job_priority,
    "delete_job": jobs_service.delete_job,
    "clear_finished_jobs": jobs_service.clear_finished_jobs,
    "list_job_logs": jobs_service.list_job_logs,
    "export_job_log": jobs_service.export_job_log,
    "delete_job_log": jobs_service.delete_job_log,
    # -- Resource Manager: limits + direct (untracked) maintenance actions (Part 13) -------------
    "get_resource_limits": resources_service.get_resource_limits,
    "set_resource_limit": resources_service.set_resource_limit,
    "run_integrity_check": resources_service.run_integrity_check,
    "optimize_database": resources_service.optimize_database,
    "vacuum_database": resources_service.vacuum_database,
    # -- Health Center (Part 14) ------------------------------------------------------------------
    "list_health_history": health_service.list_health_history,
    "get_health_history_entry": health_service.get_health_history_entry,
    "log_health_repair": health_service.log_health_repair,
    "get_maintenance_profile": health_service.get_maintenance_profile,
    "set_maintenance_profile": health_service.set_maintenance_profile,
    "set_health_check_schedule": health_service.set_health_check_schedule,
    # -- Plugin SDK & Extension System (Part 15) ---------------------------------------------------
    "install_plugin": plugins_service.install_plugin,
    "get_plugin": plugins_service.get_plugin,
    "list_plugins": plugins_service.list_plugins,
    "enable_plugin": plugins_service.enable_plugin,
    "disable_plugin": plugins_service.disable_plugin,
    "update_plugin": plugins_service.update_plugin,
    "reload_plugin": plugins_service.reload_plugin,
    "remove_plugin": plugins_service.remove_plugin,
    "grant_plugin_permission": plugins_service.grant_permission,
    "revoke_plugin_permission": plugins_service.revoke_permission,
    "list_plugin_permissions": plugins_service.list_permissions,
    "set_plugin_data": plugins_service.set_plugin_data,
    "get_plugin_data": plugins_service.get_plugin_data,
    "list_plugin_data": plugins_service.list_plugin_data,
    "register_plugin_capability": plugins_service.register_capability,
    "unregister_plugin_capability": plugins_service.unregister_capability,
    "list_plugin_capabilities": plugins_service.list_capabilities,
    "list_plugin_commands": plugins_service.list_plugin_commands,
    "subscribe_plugin_event": plugins_service.subscribe_event,
    "unsubscribe_plugin_event": plugins_service.unsubscribe_event,
    "list_plugin_event_subscriptions": plugins_service.list_event_subscriptions,
    "list_plugin_event_log": plugins_service.list_plugin_event_log,
    "log_plugin_error": plugins_service.log_plugin_error,
    "list_plugin_errors": plugins_service.list_plugin_errors,
    "clear_plugin_errors": plugins_service.clear_plugin_errors,
    # -- Portability: Import / Export / Archive (Part 15) -------------------------------------------
    # build_export_package/export_package_to_file/import_package/export_archive
    # all need assets_dir (for poster/backdrop bundling) and are bound in
    # main() alongside the other assets_dir-dependent commands below.
    # Named "portability_import_runs" (not "list_import_runs") — that
    # name already belongs to Part 6's metadata scan log
    # (`import_log_service.list_import_runs`, a few hundred lines up).
    # Two entirely different histories — a filesystem library scan vs. a
    # portability package import — deserve two different commands, not
    # a silent dict-key collision that would have shadowed one of them.
    "preview_import": portability_service.preview_import,
    "list_portability_import_runs": portability_service.list_import_runs,
    # -- Migrating from other tools (Part 17) --------------------------------------------------------
    # Unlike the portability commands above, these don't bundle any
    # asset files (a Letterboxd export has no posters/backdrops of its
    # own to copy in), so — unlike export_package_to_file/import_package
    # below — no assets_dir binding is needed; these stay plain entries.
    "preview_letterboxd_import": letterboxd_service.preview_letterboxd_import,
    "import_letterboxd": letterboxd_service.import_letterboxd,
    # -- Log Viewer (Part 16) ------------------------------------------------------------------------
    "list_logs": logs_service.list_logs,
    "list_log_components": logs_service.list_components,
    "clear_logs": logs_service.clear_logs,
    "export_logs": logs_service.export_logs,
    # -- Safe Mode & configuration recovery (Part 16) ------------------------------------------------
    "get_safe_mode_status": settings_service.is_safe_mode_active,
    "enable_safe_mode": settings_service.enable_safe_mode,
    "disable_safe_mode": settings_service.disable_safe_mode,
    "reset_configuration": settings_service.reset_configuration,
    "reset_theme": settings_service.reset_theme,
    # -- Diagnostics & Recovery Center (Part 16) -----------------------------------------------------
    # run_diagnostics, validate_health, generate_diagnostic_snapshot,
    # run_benchmarks, benchmark_thumbnail, and run_repair's "clear_cache"
    # option all need assets_dir/cache_dir/backups_dir and are bound in
    # main() alongside the other resource-dependent commands.
    "validate_database": diagnostics_service.validate_database,
    "validate_search_index": diagnostics_service.validate_search_index,
    "validate_plugins": diagnostics_service.validate_plugins,
    "validate_themes": lambda conn, **kw: diagnostics_service.validate_themes(**kw),
    "validate_workspaces": diagnostics_service.validate_workspaces,
    "validate_automation": diagnostics_service.validate_automation,
    "simulate_import": portability_service.preview_import,
    "simulate_automation_rule": diagnostics_service.simulate_automation_rule,
    "preview_repair_broken_references": diagnostics_service.preview_repair_broken_references,
    "list_recovery_history": diagnostics_service.list_recovery_history,
    "benchmark_search": diagnostics_service.benchmark_search,
    "benchmark_database": diagnostics_service.benchmark_database,
    "benchmark_metadata": lambda conn, **kw: diagnostics_service.benchmark_metadata(**kw),
    "export_diagnostic_snapshot": lambda conn, **kw: diagnostics_service.export_diagnostic_snapshot(**kw),
    # -- Compatibility, Migration & Long-Term Sustainability (Part 17) -------------------------------
    # run_migration_with_backup needs db_path/backups_dir and is bound
    # in main() alongside the other resource-dependent commands.
    "get_version_info": migration_service.get_version_info,
    "list_migration_history": migration_service.list_migration_history,
    "preview_migration": migration_service.preview_migration,
    "list_migration_reports": migration_service.list_migration_reports,
    "explain_rollback": lambda conn, **kw: migration_service.explain_rollback(),
    "check_plugin_compatibility": lambda conn, **kw: migration_service.check_plugin_compatibility(**kw),
    "list_deprecated_settings_in_use": migration_service.list_deprecated_settings_in_use,
    "list_known_media_types": migration_service.list_known_media_types,
    # -- Semantic search, Folder Watcher, Metadata Enrichment & Encrypted Snapshots ------------------
    "semantic_search": semantic_service.semantic_search,
    "find_related_media": semantic_service.find_related_media,
    "get_watch_config": watcher_service.get_watch_config,
    "set_watch_config": watcher_service.set_watch_config,
    "enrich_media_metadata": enrichment_service.enrich_media_metadata,
}


def _emit(payload: dict) -> None:
    sys.stdout.write(json.dumps(payload, default=str))
    sys.stdout.write("\n")
    sys.stdout.flush()


def _build_commands(db_path: str) -> tuple[dict[str, Callable[..., Any]], Path]:
    # Every library keeps its own artwork and thumbnail cache alongside its
    # database file (Part 5: MULTIPLE LIBRARIES — "each with own... artwork"),
    # so both are simply derived from db_path rather than passed separately.
    library_dir = Path(db_path).parent
    assets_dir = library_dir / "assets"
    cache_dir = library_dir / "cache"
    backups_dir = library_dir / "backups"
    plugins_dir = library_dir / "plugins"

    global _PLUGINS_DIR
    _PLUGINS_DIR = plugins_dir

    commands = dict(COMMANDS)
    commands["add_artwork"] = lambda conn, **kw: artwork_service.add_artwork(conn, assets_dir, **kw)
    commands["add_gallery_image"] = lambda conn, **kw: artwork_service.add_gallery_image(conn, assets_dir, **kw)
    commands["generate_thumbnail"] = lambda conn, **kw: artwork_service.generate_thumbnail(cache_dir, **kw)
    commands["generate_thumbnails_batch"] = (
        lambda conn, **kw: artwork_service.generate_thumbnails_batch(cache_dir, **kw)
    )
    # scan_folder picks up sidecar artwork (poster.jpg / cover.jpg /
    # same-named images) and embedded audio cover art — both need
    # assets_dir, which COMMANDS' static binding can't supply. Route
    # through _cmd_scan_folder (not the scanner directly) so the
    # media_imported plugin events keep firing per added item.
    commands["scan_folder"] = lambda conn, **kw: _cmd_scan_folder(conn, assets_dir=assets_dir, **kw)

    # The one command that can genuinely take a while — see jobs/runners.py.
    commands["run_job"] = (
        lambda conn, **kw: job_runners.run_job(conn, db_path=db_path, cache_dir=cache_dir, backups_dir=backups_dir, **kw)
    )
    commands["get_resource_usage"] = (
        lambda conn, **kw: resources_service.get_resource_usage(conn, db_path, cache_dir, assets_dir, **kw)
    )
    commands["get_cache_breakdown"] = lambda conn, **kw: resources_service.get_cache_breakdown(cache_dir, **kw)
    commands["clear_cache"] = lambda conn, **kw: resources_service.clear_cache(cache_dir, **kw)
    commands["create_backup"] = lambda conn, **kw: resources_service.create_backup(db_path, backups_dir, **kw)
    commands["list_backups"] = lambda conn, **kw: resources_service.list_backups(backups_dir, **kw)

    def _cmd_restore_backup(conn, **kw):
        # Must not hold this database file open while overwriting it — see
        # resources.py::restore_backup's docstring for why this is the one
        # command allowed to close the connection main() handed it.
        conn.close()
        return resources_service.restore_backup(db_path=db_path, **kw)

    commands["restore_backup"] = _cmd_restore_backup

    commands["run_health_check"] = (
        lambda conn, **kw: health_service.run_health_check(conn, db_path, assets_dir, cache_dir, backups_dir, **kw)
    )
    commands["get_health_score"] = (
        lambda conn, **kw: health_service.get_health_score(conn, db_path, assets_dir, cache_dir, backups_dir, **kw)
    )
    commands["validate_backup"] = lambda conn, **kw: health_service.validate_backup(db_path=db_path, **kw)

    def _cmd_export_health_report(conn, format="markdown"):
        report = health_service.run_health_check(conn, db_path, assets_dir, cache_dir, backups_dir)
        return health_service.export_health_report(report, format=format)

    commands["export_health_report"] = _cmd_export_health_report

    commands["build_export_package"] = (
        lambda conn, **kw: portability_service.build_export_package(conn, assets_dir=assets_dir, **kw)
    )
    commands["export_package_to_file"] = (
        lambda conn, **kw: portability_service.export_package_to_file(conn, assets_dir, **kw)
    )
    commands["import_package"] = (
        lambda conn, **kw: portability_service.import_package(conn, assets_dir, **kw)
    )
    commands["export_archive"] = (
        lambda conn, **kw: portability_service.export_archive(conn, assets_dir, **kw)
    )

    commands["run_plugin_command"] = (
        lambda conn, **kw: plugins_runtime.run_plugin(
            conn, plugins_dir, kw["plugin_id"], f"command:{kw['capability_key']}", kw.get("payload"),
        )
    )

    commands["run_diagnostics"] = (
        lambda conn, **kw: diagnostics_service.run_diagnostics(conn, db_path, assets_dir, cache_dir, backups_dir, **kw)
    )
    commands["validate_health"] = (
        lambda conn, **kw: diagnostics_service.validate_health(conn, db_path, assets_dir, cache_dir, backups_dir, **kw)
    )
    commands["simulate_export"] = (
        lambda conn, **kw: diagnostics_service.simulate_export(conn, assets_dir, **kw)
    )
    commands["generate_diagnostic_snapshot"] = (
        lambda conn, **kw: diagnostics_service.generate_diagnostic_snapshot(
            conn, db_path, assets_dir, cache_dir, backups_dir, **kw
        )
    )
    commands["benchmark_thumbnail"] = lambda conn, **kw: diagnostics_service.benchmark_thumbnail(cache_dir, **kw)
    commands["run_benchmarks"] = lambda conn, **kw: diagnostics_service.run_benchmarks(conn, cache_dir, **kw)

    def _cmd_run_repair(conn, repair_name, **kw):
        kw.setdefault("cache_dir", cache_dir)
        return diagnostics_service.run_repair(conn, repair_name, **kw)

    commands["run_repair"] = _cmd_run_repair

    commands["run_migration_with_backup"] = (
        lambda conn, **kw: migration_service.run_migration_with_backup(conn, db_path, backups_dir, **kw)
    )
    commands["sync_watched_folders"] = (
        lambda conn, **kw: watcher_service.sync_watched_folders(conn, assets_dir=assets_dir, **kw)
    )

    def _cmd_export_encrypted_snapshot(conn, passphrase, target_path=None):
        from datetime import datetime
        if not target_path:
            stamp = datetime.now().strftime("%Y%m%d_%H%M%S_%f")
            target_path = str(backups_dir / f"{Path(db_path).stem}_{stamp}.dorwyenc")
        return crypto_service.export_encrypted_snapshot(db_path=db_path, target_path=target_path, passphrase=passphrase)

    def _cmd_list_encrypted_snapshots(conn):
        from datetime import datetime
        if not backups_dir.exists():
            return []
        entries = [
            {
                "path": str(path),
                "name": path.name,
                "size_bytes": path.stat().st_size,
                "created_at": datetime.fromtimestamp(path.stat().st_mtime).isoformat(),
            }
            for path in backups_dir.glob("*.dorwyenc")
        ]
        return sorted(entries, key=lambda entry: entry["created_at"], reverse=True)

    def _cmd_restore_encrypted_snapshot(conn, source_path, passphrase):
        conn.close()
        return crypto_service.restore_encrypted_snapshot(db_path=db_path, source_path=source_path, passphrase=passphrase)

    def _cmd_get_home_snapshot(conn, limit: int = 12):
        safe_limit = max(1, min(int(limit), 48))
        stats = stats_service.get_library_stats(conn)
        health = health_service.get_health_score(conn, db_path, assets_dir, cache_dir, backups_dir)
        continue_bookmarks = bookmarks_service.list_continue_bookmarks(conn)
        pinned = library_service.list_media(conn, pinned_only=True, limit=safe_limit)
        recently_added = library_service.list_media(conn, order_by="imported_at", limit=safe_limit)
        favorites = library_service.list_media(conn, favorite_only=True, limit=safe_limit)
        anniversaries = notifications_service.list_anniversaries(conn)
        breakdown_rows = conn.execute(
            """
            SELECT media_type, COUNT(*) AS count
            FROM media
            WHERE trashed_at IS NULL AND archived = 0 AND hidden = 0
            GROUP BY media_type
            ORDER BY count DESC, media_type ASC
            """
        ).fetchall()
        type_breakdown = [{"media_type": row["media_type"], "count": int(row["count"])} for row in breakdown_rows]
        return {
            "stats": stats,
            "health": health,
            "continue_bookmarks": continue_bookmarks,
            "pinned": pinned,
            "recently_added": recently_added,
            "favorites": favorites,
            "anniversaries": anniversaries,
            "type_breakdown": type_breakdown,
        }

    commands["get_home_snapshot"] = _cmd_get_home_snapshot
    commands["export_encrypted_snapshot"] = _cmd_export_encrypted_snapshot
    commands["list_encrypted_snapshots"] = _cmd_list_encrypted_snapshots
    commands["restore_encrypted_snapshot"] = _cmd_restore_encrypted_snapshot
    return commands, plugins_dir


def _dispatch_request(
    payload: dict,
    conn: Any = None,
    cached_commands: dict[str, Callable[..., Any]] | None = None,
) -> tuple[dict, int, Any]:
    """Execute one request dict. Returns (response_dict, exit_code, active_conn)."""
    db_path = payload.get("db_path")
    command = payload.get("command")
    args = payload.get("args") or {}
    req_id = payload.get("id")

    def with_id(resp: dict) -> dict:
        if req_id is not None:
            resp["id"] = req_id
        return resp

    if not db_path:
        return with_id({"ok": False, "error": "Missing required field: db_path", "error_type": "ValueError"}), 1, conn

    if cached_commands is not None:
        commands = cached_commands
    else:
        commands, _plugins_dir = _build_commands(db_path)

    if command not in commands:
        return (
            with_id({
                "ok": False,
                "error": f"Unknown command: {command!r}. Known commands: {sorted(commands)}",
                "error_type": "ValueError",
            }),
            1,
            conn,
        )

    owns_conn = conn is None
    active_conn = conn
    try:
        if active_conn is None:
            active_conn = ensure_library(db_path)
        data = commands[command](active_conn, **args)
        if command in ("restore_backup", "restore_encrypted_snapshot"):
            # Backup/snapshot restores close the SQLite handle before overwriting db_path.
            active_conn = None
        return with_id({"ok": True, "data": data}), 0, active_conn
    except Exception as exc:  # noqa: BLE001 - this boundary must always answer, never crash silently
        if active_conn is not None:
            try:
                logs_service.log(active_conn, "error", f"cli:{command}", str(exc), context={"args": args})
            except Exception:  # noqa: BLE001 - logging the error must never mask the real one
                pass
        if owns_conn and active_conn is not None:
            active_conn.close()
            active_conn = None
        return with_id({"ok": False, "error": str(exc), "error_type": type(exc).__name__}), 1, active_conn


def _worker_loop() -> int:
    """Persistent NDJSON RPC loop: keeps Python, SQLite, and command registry warm across calls."""
    cached_db_path: str | None = None
    cached_conn: Any = None
    cached_commands: dict[str, Callable[..., Any]] | None = None

    try:
        for raw_line in sys.stdin:
            line = raw_line.strip()
            if not line:
                continue
            try:
                payload = json.loads(line)
            except json.JSONDecodeError as exc:
                _emit({"ok": False, "error": f"Invalid JSON input: {exc}", "error_type": "JSONDecodeError"})
                continue

            req_id = payload.get("id")
            db_path = payload.get("db_path")

            if not db_path:
                resp = {"ok": False, "error": "Missing required field: db_path", "error_type": "ValueError"}
                if req_id is not None:
                    resp["id"] = req_id
                _emit(resp)
                continue

            resolved_db = str(Path(db_path).resolve())
            if cached_conn is not None and cached_db_path != resolved_db:
                try:
                    cached_conn.close()
                except Exception:  # noqa: BLE001
                    pass
                cached_conn = None
                cached_db_path = None
                cached_commands = None

            if cached_conn is None:
                try:
                    cached_conn = ensure_library(db_path)
                    cached_db_path = resolved_db
                    cached_commands, _ = _build_commands(db_path)
                except Exception as exc:  # noqa: BLE001
                    resp = {"ok": False, "error": str(exc), "error_type": type(exc).__name__}
                    if req_id is not None:
                        resp["id"] = req_id
                    _emit(resp)
                    continue
            elif cached_commands is None:
                cached_commands, _ = _build_commands(db_path)

            response, _code, next_conn = _dispatch_request(payload, conn=cached_conn, cached_commands=cached_commands)
            if next_conn is None:
                cached_conn = None
                cached_db_path = None
                cached_commands = None
            else:
                cached_conn = next_conn
            _emit(response)
    finally:
        if cached_conn is not None:
            try:
                cached_conn.close()
            except Exception:  # noqa: BLE001
                pass
    return 0


def main() -> int:
    if "--worker" in sys.argv[1:]:
        return _worker_loop()

    raw = sys.stdin.read()
    try:
        payload = json.loads(raw)
    except json.JSONDecodeError as exc:
        _emit({"ok": False, "error": f"Invalid JSON input: {exc}", "error_type": "JSONDecodeError"})
        return 1

    response, code, active_conn = _dispatch_request(payload, conn=None)
    if active_conn is not None:
        active_conn.close()
    _emit(response)
    return code


if __name__ == "__main__":
    sys.exit(main())
