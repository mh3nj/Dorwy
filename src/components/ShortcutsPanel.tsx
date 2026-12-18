import { AlertTriangle, RotateCcw } from "lucide-react";
import { useCallback, useEffect, useState } from "react";
import {
  detectShortcutConflicts,
  exportShortcuts,
  getShortcuts,
  importShortcuts,
  resetAllShortcuts,
  resetShortcut,
  setShortcut,
} from "@/lib/tauri";
import { useI18n } from "@/i18n";
import type { ShortcutConflict, ShortcutMap } from "@/types/media";

const ACTION_LABELS: Record<string, string> = {
  open_command_palette: "Open Command Palette",
  open_command_palette_alt: "Open Command Palette (alt)",
  search: "Focus Search",
  create_note: "Create Note",
  create_bookmark: "Create Bookmark",
  toggle_pin: "Toggle Pin",
  toggle_favorite: "Toggle Favorite",
  open_timeline: "Open Timeline",
  open_journal: "Open Journal",
  open_history: "Open History",
  open_collections: "Open Collections",
  open_settings: "Open Settings",
  switch_workspace: "Switch Workspace",
  switch_theme: "Switch Theme",
  switch_library: "Switch Library",
  import_folder: "Import Folder",
  export: "Export",
  undo: "Undo",
  redo: "Redo",
};

function describeKeyEvent(event: KeyboardEvent): string | null {
  // A bare modifier press isn't a complete combo yet, wait for the real key.
  if (["Control", "Shift", "Alt", "Meta"].includes(event.key)) return null;
  const parts: string[] = [];
  if (event.ctrlKey || event.metaKey) parts.push("Ctrl");
  if (event.shiftKey) parts.push("Shift");
  if (event.altKey) parts.push("Alt");
  const key = event.key.length === 1 ? event.key.toUpperCase() : event.key;
  parts.push(key);
  return parts.join("+");
}

/**
 * Part 10 (SHORTCUT MANAGER): "Users should: View / Search / Edit /
 * Reset shortcuts... Detect conflicts automatically." `getShortcuts()`
 * already merges built-in defaults with the user's overrides, so this
 * panel never has to know which is which, it just shows the
 * effective binding for every action.
 */
export function ShortcutsPanel() {
  const { t } = useI18n();
  const [shortcuts, setShortcuts] = useState<ShortcutMap>({});
  const [conflicts, setConflicts] = useState<ShortcutConflict[]>([]);
  const [editingAction, setEditingAction] = useState<string | null>(null);
  const [importText, setImportText] = useState("");
  const [importMessage, setImportMessage] = useState<string | null>(null);

  const reload = useCallback(() => {
    getShortcuts().then((map) => setShortcuts(map ?? {}));
    detectShortcutConflicts().then((found) => setConflicts(found ?? []));
  }, []);

  useEffect(() => {
    reload();
  }, [reload]);

  useEffect(() => {
    if (!editingAction) return;
    function handleKeyDown(event: KeyboardEvent) {
      event.preventDefault();
      const combo = describeKeyEvent(event);
      if (!combo) return;
      if (event.key === "Escape") {
        setEditingAction(null);
        return;
      }
      setShortcut(editingAction!, combo).then(() => {
        setEditingAction(null);
        reload();
      });
    }
    window.addEventListener("keydown", handleKeyDown, true);
    return () => window.removeEventListener("keydown", handleKeyDown, true);
  }, [editingAction, reload]);

  const conflictedActions = new Set(conflicts.flatMap((conflict) => conflict.action_ids));

  return (
    <div className="card" style={{ maxWidth: 640, display: "flex", flexDirection: "column", gap: "var(--space-3)" }}>
      <div className="view-header" style={{ marginBottom: 0 }}>
        <div>
          <label className="view-subheading">{t("Keyboard shortcuts")}</label>
          <p className="import-form-summary" style={{ marginTop: 2 }}>
            {t("Click a shortcut, then press the new key combination. Esc cancels.")}
          </p>
        </div>
        <button className="btn-text" onClick={() => resetAllShortcuts().then(reload)}>
          <RotateCcw size={13} /> {t("Reset all")}
        </button>
      </div>

      {conflicts.length > 0 && (
        <p className="import-form-summary" style={{ color: "var(--color-warning)", display: "flex", alignItems: "center", gap: 6 }}>
          <AlertTriangle size={14} />{" "}
          {conflicts.length === 1
            ? t("One shortcut shares a key combination with another action.")
            : t("{count} shortcuts share a key combination with another action.", {
                count: conflicts.length,
              })}
        </p>
      )}

      <div className="shortcuts-list">
        {Object.entries(shortcuts)
          .filter(([actionId]) => ACTION_LABELS[actionId])
          .map(([actionId, combo]) => (
            <div className="shortcuts-row" key={actionId}>
              <span className="shortcuts-row-label">{t(ACTION_LABELS[actionId])}</span>
              <div className="shortcuts-row-controls">
                <button
                  className={conflictedActions.has(actionId) ? "btn btn-secondary has-conflict" : "btn btn-secondary"}
                  onClick={() => setEditingAction(actionId)}
                >
                  {editingAction === actionId ? t("Press a key...") : combo}
                </button>
                <button
                  className="icon-btn"
                  aria-label={t("Reset {action}", { action: t(ACTION_LABELS[actionId]) })}
                  onClick={() => resetShortcut(actionId).then(reload)}
                >
                  <RotateCcw size={13} />
                </button>
              </div>
            </div>
          ))}
      </div>

      <details>
        <summary className="view-subheading" style={{ cursor: "pointer" }}>
          {t("Export / import shortcut profile")}
        </summary>
        <div style={{ display: "flex", flexDirection: "column", gap: "var(--space-2)", marginTop: "var(--space-2)" }}>
          <button
            className="btn btn-secondary"
            onClick={async () => {
              const json = await exportShortcuts();
              setImportText(json ?? "{}");
              setImportMessage(
                t("Your current shortcuts are in the box below. Copy them out if you want to keep them."),
              );
            }}
          >
            {t("Export current overrides")}
          </button>
          <textarea
            className="input"
            rows={3}
            value={importText}
            onChange={(event) => setImportText(event.target.value)}
            placeholder='{"undo": "Ctrl+Alt+Z"}'
          />
          <button
            className="btn btn-secondary"
            onClick={async () => {
              try {
                await importShortcuts(importText);
                setImportMessage(t("Imported."));
                reload();
              } catch {
                setImportMessage(t("That isn't a valid shortcut profile."));
              }
            }}
          >
            {t("Import")}
          </button>
          {importMessage && <p className="import-form-summary">{importMessage}</p>}
        </div>
      </details>
    </div>
  );
}
