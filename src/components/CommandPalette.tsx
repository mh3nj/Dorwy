import { Command as CommandIcon, CornerDownLeft, Star } from "lucide-react";
import { useEffect, useMemo, useRef, useState } from "react";
import { BUILTIN_COMMANDS, matchesQuery, type CommandDefinition } from "@/lib/commands";
import { matchesAnyCombo, matchesCombo } from "@/lib/shortcuts";
import { useI18n } from "@/i18n";
import {
  getShortcuts,
  listFavoriteCommands,
  listFrequentCommands,
  listPluginCommands,
  listRecentCommands,
  recordCommandExecution,
  recordRecentItem,
  redo,
  resolveCommandAlias,
  runPluginCommand,
  searchLibrary,
  toggleFavorite,
  togglePinned,
  undo,
} from "@/lib/tauri";
import type { PluginCapabilityEntry, SearchResult, ShortcutMap } from "@/types/media";

interface CommandPaletteProps {
  onNavigate: (key: string) => void;
  onSelectMedia: (mediaId: number) => void;
  currentMediaId: number | null;
  toggleTheme: () => void;
}

type PaletteEntry =
  | { kind: "command"; command: CommandDefinition }
  | { kind: "media"; result: SearchResult };

const PLUGIN_CATEGORY_PREFIX = "Plugin · ";

/** Plugin commands carry a composed "<prefix> <plugin name>" category,
 * so only the prefix is looked up, the plugin's own name stays as-is. */
function translateCategory(
  category: string,
  t: (key: string, vars?: Record<string, string | number>) => string,
): string {
  if (category.startsWith(PLUGIN_CATEGORY_PREFIX)) {
    return t("Plugin · {name}", { name: category.slice(PLUGIN_CATEGORY_PREFIX.length) });
  }
  return t(category);
}

function pluginCommandToDefinition(entry: PluginCapabilityEntry): CommandDefinition {
  const label = typeof entry.config.label === "string" ? entry.config.label : entry.capability_key;
  return {
    id: `plugin:${entry.plugin_id}:${entry.capability_key}`,
    label,
    category: `Plugin · ${entry.plugin_name}`,
    // Part 15: PLUGIN RUNTIME, runs the plugin's own code. A plugin
    // whose action gets rejected (missing permission, crash, timeout,
    // ...) never throws here; runPluginCommand always resolves to a
    // PluginRunResult, and a plugin's own misbehavior should be just
    // as calm and non-disruptive from the palette as it is everywhere
    // else in Part 15 ("Plugin failures should never crash Dorwy").
    // Errors are visible in the Plugins view's own error count, not a
    // dialog here.
    run: () => {
      void runPluginCommand(entry.plugin_id, entry.capability_key);
    },
  };
}

/**
 * The Universal Command Palette (Part 10). Mounted once near the root
 * (see App.tsx), it manages its own open/closed state and keyboard
 * handling internally rather than being driven by a parent, since
 * "The Command Palette opens instantly" from literally anywhere in the
 * app has to mean a single always-listening keydown handler, not a
 * shortcut wired into every individual view.
 *
 * This same handler also dispatches the small set of global shortcuts
 * that make sense to fire from anywhere regardless of which view is
 * focused (Undo, Redo, and the current-media toggles), see the
 * `else if` chain below. Everything else in `get_shortcuts()` is a
 * *display* concern (Settings shows the current bindings) rather than
 * a global hotkey yet; wiring every one of them to fire from anywhere
 * is future work, noted in docs/ARCHITECTURE.md.
 */
export function CommandPalette({ onNavigate, onSelectMedia, currentMediaId, toggleTheme }: CommandPaletteProps) {
  const { t } = useI18n();
  const [open, setOpen] = useState(false);
  const [query, setQuery] = useState("");
  const [mediaResults, setMediaResults] = useState<SearchResult[]>([]);
  const [recentIds, setRecentIds] = useState<string[]>([]);
  const [frequentIds, setFrequentIds] = useState<string[]>([]);
  const [favoriteIds, setFavoriteIds] = useState<string[]>([]);
  const [shortcuts, setShortcuts] = useState<ShortcutMap>({});
  const [pluginCommands, setPluginCommands] = useState<CommandDefinition[]>([]);
  const [highlighted, setHighlighted] = useState(0);
  const inputRef = useRef<HTMLInputElement>(null);

  const ctx = useMemo(
    () => ({ navigate: onNavigate, currentMediaId, toggleTheme }),
    [onNavigate, currentMediaId, toggleTheme],
  );

  // Shortcuts only need to be (re)loaded when the palette is about to
  // be used, not on every keystroke elsewhere in the app.
  useEffect(() => {
    getShortcuts().then((map) => setShortcuts(map ?? {}));
  }, []);

  const openPalette = () => {
    setQuery("");
    setHighlighted(0);
    setOpen(true);
    Promise.all([listRecentCommands(6), listFrequentCommands(6), listFavoriteCommands()]).then(
      ([recent, frequent, favorites]) => {
        setRecentIds((recent ?? []).map((row) => row.command_id));
        setFrequentIds((frequent ?? []).map((row) => row.command_id));
        setFavoriteIds(favorites ?? []);
      },
    );
    // Part 15/16: plugin-registered commands, converted into real
    // CommandDefinitions (not a separate palette-entry kind) so they
    // get favorite/recent/frequent treatment, search matching, and
    // keyboard nav for free, and are genuinely indistinguishable from
    // built-ins (Part 15: "Users should not distinguish between
    // built-in and plugin commands"). As of plugins/runtime.py,
    // selecting one actually runs the plugin's own code, see
    // pluginCommandToDefinition's own comment.
    listPluginCommands().then((entries) => {
      setPluginCommands((entries ?? []).map(pluginCommandToDefinition));
    });
  };

  // A visible affordance (TopBar's palette button) dispatches this
  // instead of being passed an imperative ref/prop, keeps this
  // component fully self-contained about its own open state.
  useEffect(() => {
    window.addEventListener("dorwy:open-command-palette", openPalette);
    return () => window.removeEventListener("dorwy:open-command-palette", openPalette);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  // The single global listener: opens the palette, drives it while
  // open, and, while closed, dispatches every configured global shortcut
  // while leaving normal typing inside text inputs untouched.
  useEffect(() => {
    function isEditableTarget(target: EventTarget | null): boolean {
      if (!(target instanceof HTMLElement)) return false;
      const tag = target.tagName;
      return tag === "INPUT" || tag === "TEXTAREA" || tag === "SELECT" || target.isContentEditable;
    }

    function handleKeyDown(event: KeyboardEvent) {
      if (matchesAnyCombo(event, [shortcuts.open_command_palette, shortcuts.open_command_palette_alt])) {
        event.preventDefault();
        openPalette();
        return;
      }
      if (!open) {
        if (isEditableTarget(event.target)) {
          return;
        }
        if (matchesCombo(event, shortcuts.search ?? "Ctrl+F")) {
          event.preventDefault();
          window.dispatchEvent(new Event("dorwy:focus-search"));
        } else if (matchesCombo(event, shortcuts.undo ?? "Ctrl+Z")) {
          event.preventDefault();
          void undo();
        } else if (matchesCombo(event, shortcuts.redo ?? "Ctrl+Shift+Z")) {
          event.preventDefault();
          void redo();
        } else if (matchesCombo(event, shortcuts.open_history ?? "Ctrl+H")) {
          event.preventDefault();
          onNavigate("history");
        } else if (matchesCombo(event, shortcuts.open_collections ?? "Ctrl+E")) {
          event.preventDefault();
          onNavigate("collections");
        } else if (matchesCombo(event, shortcuts.open_settings ?? "Ctrl+,")) {
          event.preventDefault();
          onNavigate("settings");
        } else if (matchesCombo(event, shortcuts.switch_theme ?? "Ctrl+Alt+T")) {
          event.preventDefault();
          toggleTheme();
        } else if (matchesCombo(event, shortcuts.switch_workspace ?? "Ctrl+Alt+W")) {
          event.preventDefault();
          window.dispatchEvent(new Event("dorwy:toggle-workspaces"));
        } else if (matchesCombo(event, shortcuts.import_folder ?? "Ctrl+I")) {
          event.preventDefault();
          onNavigate("home");
        } else if (currentMediaId !== null && matchesCombo(event, shortcuts.toggle_favorite ?? "Ctrl+D")) {
          event.preventDefault();
          void toggleFavorite(currentMediaId);
        } else if (currentMediaId !== null && matchesCombo(event, shortcuts.toggle_pin ?? "Ctrl+P")) {
          event.preventDefault();
          void togglePinned(currentMediaId);
        } else if (currentMediaId !== null && matchesCombo(event, shortcuts.create_note ?? "Ctrl+N")) {
          event.preventDefault();
          window.dispatchEvent(new CustomEvent("dorwy:media-action", { detail: { action: "notes" } }));
        } else if (currentMediaId !== null && matchesCombo(event, shortcuts.create_bookmark ?? "Ctrl+B")) {
          event.preventDefault();
          window.dispatchEvent(new CustomEvent("dorwy:media-action", { detail: { action: "bookmarks" } }));
        } else if (currentMediaId !== null && matchesCombo(event, shortcuts.open_timeline ?? "Ctrl+T")) {
          event.preventDefault();
          window.dispatchEvent(new CustomEvent("dorwy:media-action", { detail: { action: "timeline" } }));
        } else if (currentMediaId !== null && matchesCombo(event, shortcuts.open_journal ?? "Ctrl+J")) {
          event.preventDefault();
          window.dispatchEvent(new CustomEvent("dorwy:media-action", { detail: { action: "journal" } }));
        }
        return;
      }
      if (event.key === "Escape") {
        setOpen(false);
      }
    }
    window.addEventListener("keydown", handleKeyDown);
    return () => window.removeEventListener("keydown", handleKeyDown);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [open, shortcuts, currentMediaId, onNavigate, toggleTheme]);

  useEffect(() => {
    if (open) inputRef.current?.focus();
  }, [open]);

  // Dynamic media/notes/etc. search, reuses the same Global Search
  // FTS5 endpoint as the top bar (Part 10: "Search should include:
  // Commands, Media, Collections, Notes... Everything.").
  useEffect(() => {
    if (query.trim().length < 2) {
      setMediaResults([]);
      return;
    }
    let cancelled = false;
    searchLibrary(query).then((found) => {
      if (!cancelled) setMediaResults((found ?? []).slice(0, 6));
    });
    return () => {
      cancelled = true;
    };
  }, [query]);

  const [aliasTarget, setAliasTarget] = useState<string | null>(null);
  useEffect(() => {
    const trimmed = query.trim();
    if (!trimmed) {
      setAliasTarget(null);
      return;
    }
    let cancelled = false;
    resolveCommandAlias(trimmed).then((commandId) => {
      if (!cancelled) setAliasTarget(commandId);
    });
    return () => {
      cancelled = true;
    };
  }, [query]);

  const entries: PaletteEntry[] = useMemo(() => {
    const builtinAvailable = BUILTIN_COMMANDS.filter((cmd) => !cmd.isAvailable || cmd.isAvailable(ctx));
    const available = [...builtinAvailable, ...pluginCommands];
    let commandList: CommandDefinition[];

    if (!query.trim()) {
      // Smart default ordering (Part 10: SMART COMMANDS): favorites,
      // then recently used, then frequently used, then everything else.
      const byId = new Map(available.map((cmd) => [cmd.id, cmd]));
      const ordered: CommandDefinition[] = [];
      const seen = new Set<string>();
      for (const id of [...favoriteIds, ...recentIds, ...frequentIds]) {
        const cmd = byId.get(id);
        if (cmd && !seen.has(id)) {
          ordered.push(cmd);
          seen.add(id);
        }
      }
      for (const cmd of available) {
        if (!seen.has(cmd.id)) {
          ordered.push(cmd);
          seen.add(cmd.id);
        }
      }
      commandList = ordered.slice(0, 12);
    } else if (aliasTarget) {
      const aliased = available.find((cmd) => cmd.id === aliasTarget);
      const rest = available.filter((cmd) => matchesQuery(cmd, query) && cmd.id !== aliasTarget);
      commandList = aliased ? [aliased, ...rest] : rest;
    } else {
      commandList = available.filter((cmd) => matchesQuery(cmd, query));
    }

    const commandEntries: PaletteEntry[] = commandList.map((command) => ({ kind: "command", command }));
    const mediaEntries: PaletteEntry[] = query.trim() ? mediaResults.map((result) => ({ kind: "media", result })) : [];
    return [...commandEntries, ...mediaEntries];
  }, [query, ctx, favoriteIds, recentIds, frequentIds, mediaResults, aliasTarget, pluginCommands]);

  function runEntry(entry: PaletteEntry | undefined) {
    if (!entry) return;
    if (entry.kind === "command") {
      recordCommandExecution(entry.command.id);
      entry.command.run(ctx);
    } else {
      recordRecentItem("media", String(entry.result.media_id), entry.result.title);
      onSelectMedia(entry.result.media_id);
    }
    setOpen(false);
  }

  if (!open) return null;

  return (
    <div className="command-palette-backdrop" onClick={() => setOpen(false)}>
      <div className="command-palette" onClick={(event) => event.stopPropagation()} role="dialog" aria-label={t("Command Palette")}>
        <div className="command-palette-input-row">
          <CommandIcon size={16} className="command-palette-input-icon" />
          <input
            ref={inputRef}
            className="command-palette-input"
            placeholder={t("Type a command, or search your library...")}
            value={query}
            onChange={(event) => {
              setQuery(event.target.value);
              setHighlighted(0);
            }}
            onKeyDown={(event) => {
              if (event.key === "ArrowDown") {
                event.preventDefault();
                setHighlighted((current) => Math.min(current + 1, entries.length - 1));
              } else if (event.key === "ArrowUp") {
                event.preventDefault();
                setHighlighted((current) => Math.max(current - 1, 0));
              } else if (event.key === "Enter") {
                event.preventDefault();
                runEntry(entries[highlighted]);
              }
            }}
          />
          <kbd className="command-palette-esc">Esc</kbd>
        </div>

        <ul className="command-palette-list" role="listbox">
          {entries.length === 0 && <li className="command-palette-empty">{t("No matching commands or items.")}</li>}
          {entries.map((entry, index) => {
            const key = entry.kind === "command" ? `cmd-${entry.command.id}` : `media-${entry.result.media_id}`;
            const label = entry.kind === "command" ? t(entry.command.label) : entry.result.title;
            const category =
              entry.kind === "command"
                ? translateCategory(entry.command.category, t)
                : t("Media · {source}", { source: entry.result.matched_on });
            const isFavorite = entry.kind === "command" && favoriteIds.includes(entry.command.id);
            const combo = entry.kind === "command" && entry.command.shortcutActionId
              ? shortcuts[entry.command.shortcutActionId]
              : undefined;
            return (
              <li key={key}>
                <button
                  className={index === highlighted ? "command-palette-item is-active" : "command-palette-item"}
                  onMouseEnter={() => setHighlighted(index)}
                  onClick={() => runEntry(entry)}
                >
                  <span className="command-palette-item-label">
                    {isFavorite && <Star size={12} className="command-palette-favorite-icon" />}
                    {label}
                  </span>
                  <span className="command-palette-item-meta">
                    {combo && <kbd>{combo}</kbd>}
                    <span className="command-palette-category">{category}</span>
                  </span>
                </button>
              </li>
            );
          })}
        </ul>

        <div className="command-palette-footer">
          <span>
            <CornerDownLeft size={12} /> {t("to select")}
          </span>
          <span>{t("↑↓ to navigate")}</span>
        </div>
      </div>
    </div>
  );
}
