/**
 * The Command Palette's built-in command list (Part 10: COMMAND TYPES).
 *
 * This is deliberately static, plain data, every entry just composes
 * an existing `src/lib/tauri.ts` call or a navigation callback, so a
 * new command never needs a database migration to become searchable
 * (Part 10: FUTURE EXPANSION, "Every new feature should automatically
 * become searchable through the Command Palette", for *built-ins*,
 * adding a row here is that). Anything that needs to remember state
 * (aliases, favorites, usage, recent items) lives in the backend
 * instead, see `dorwy/command_palette/service.py`.
 */

import { redo, toggleFavorite, togglePinned, undo } from "@/lib/tauri";

export interface CommandContext {
  navigate: (key: string) => void;
  currentMediaId: number | null;
  toggleTheme: () => void;
}

export interface CommandDefinition {
  id: string;
  label: string;
  category: string;
  /** action_id into the shortcuts map, purely to display a hint, not used for matching. */
  shortcutActionId?: string;
  isAvailable?: (ctx: CommandContext) => boolean;
  run: (ctx: CommandContext) => void | Promise<void>;
}

const NAV_COMMANDS: CommandDefinition[] = [
  { id: "open_home", label: "Open Home", category: "Navigate" },
  { id: "open_movies", label: "Open Movies", category: "Navigate" },
  { id: "open_series", label: "Open Series", category: "Navigate" },
  { id: "open_anime", label: "Open Anime", category: "Navigate" },
  { id: "open_animation", label: "Open Animation", category: "Navigate" },
  { id: "open_documentaries", label: "Open Documentaries", category: "Navigate" },
  { id: "open_courses", label: "Open Courses", category: "Navigate" },
  { id: "open_music", label: "Open Music", category: "Navigate" },
  { id: "open_audiobooks", label: "Open Audiobooks", category: "Navigate" },
  { id: "open_podcasts", label: "Open Podcasts", category: "Navigate" },
  { id: "open_collections", label: "Open Collections", category: "Navigate", shortcutActionId: "open_collections" },
  { id: "open_tags", label: "Open Tags", category: "Navigate" },
  { id: "open_bookmarks", label: "Open Bookmarks", category: "Navigate" },
  { id: "open_graph", label: "Open Knowledge Graph", category: "Navigate" },
  { id: "open_pinned", label: "Open Pinned", category: "Navigate" },
  { id: "open_favorites", label: "Open Favorites", category: "Navigate" },
  { id: "open_history", label: "Open History", category: "Navigate", shortcutActionId: "open_history" },
  { id: "open_statistics", label: "Open Statistics", category: "Navigate" },
  { id: "open_automation", label: "Open Automation Rules", category: "Navigate" },
  { id: "open_themes", label: "Open Themes", category: "Navigate" },
  { id: "open_settings", label: "Open Settings", category: "Navigate", shortcutActionId: "open_settings" },
  { id: "open_about", label: "Open About Dorwy", category: "Navigate" },
].map((entry) => ({
  ...entry,
  // Every nav command's id is "open_<sidebar-key>" by construction, so
  // the sidebar key is just the id with the "open_" prefix removed.
  run: (ctx: CommandContext) => ctx.navigate(entry.id.replace(/^open_/, "")),
}));

const PRODUCTIVITY_COMMANDS: CommandDefinition[] = [
  {
    id: "favorite_current_media",
    label: "Favorite Current Media",
    category: "Current Media",
    shortcutActionId: "toggle_favorite",
    isAvailable: (ctx) => ctx.currentMediaId !== null,
    run: (ctx) => {
      if (ctx.currentMediaId !== null) toggleFavorite(ctx.currentMediaId);
    },
  },
  {
    id: "pin_current_media",
    label: "Pin Current Media",
    category: "Current Media",
    shortcutActionId: "toggle_pin",
    isAvailable: (ctx) => ctx.currentMediaId !== null,
    run: (ctx) => {
      if (ctx.currentMediaId !== null) togglePinned(ctx.currentMediaId);
    },
  },
  {
    id: "switch_theme",
    label: "Switch Theme",
    category: "Appearance",
    shortcutActionId: "switch_theme",
    run: (ctx) => ctx.toggleTheme(),
  },
  { id: "undo", label: "Undo", category: "Edit", shortcutActionId: "undo", run: () => undo() },
  { id: "redo", label: "Redo", category: "Edit", shortcutActionId: "redo", run: () => redo() },
];

export const BUILTIN_COMMANDS: CommandDefinition[] = [...NAV_COMMANDS, ...PRODUCTIVITY_COMMANDS];

/** Cheap, dependency-free fuzzy-ish match: every query word must appear
 * somewhere in the label or category, in any order. Good enough for a
 * few dozen built-ins; dynamic media/note/etc. results go through the
 * real FTS5 search instead (see CommandPalette.tsx). */
export function matchesQuery(command: CommandDefinition, query: string): boolean {
  const haystack = `${command.label} ${command.category}`.toLowerCase();
  return query
    .toLowerCase()
    .split(/\s+/)
    .filter(Boolean)
    .every((word) => haystack.includes(word));
}
