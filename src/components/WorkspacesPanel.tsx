import { Check, Pencil, Plus, Trash2 } from "lucide-react";
import { useCallback, useEffect, useState } from "react";
import {
  createWorkspace,
  deleteWorkspace,
  listWorkspaces,
  renameWorkspace,
  switchWorkspace,
} from "@/lib/tauri";
import { useI18n } from "@/i18n";
import type { Workspace } from "@/types/media";

const THUMBNAIL_SIZES = ["small", "medium", "large"];

const THUMBNAIL_LABEL: Record<string, string> = {
  small: "Small thumbnails",
  medium: "Medium thumbnails",
  large: "Large thumbnails",
};

/**
 * Part 10 (COMMAND PALETTE & PRODUCTIVITY, "Recent Workspaces",
 * "Switch Workspace"): a workspace is a named, saved layout. Scoped
 * deliberately narrow, see migration 0012's comment, to the two
 * settings that are genuinely layout state today: `sidebar_collapsed`
 * and `thumbnail_size`. "New workspace" saves whatever you pick in
 * this form as a layout to switch back to later; it doesn't capture
 * "how the app looks right now" automatically, since this panel has
 * no way to read the live sidebar state from here (it's a plain prop
 * in App.tsx, not read through `allSettings()` on a timer).
 */
export function WorkspacesPanel() {
  const { t } = useI18n();
  const [workspaces, setWorkspaces] = useState<Workspace[] | null>(null);
  const [newName, setNewName] = useState("");
  const [newSidebarCollapsed, setNewSidebarCollapsed] = useState<"true" | "false">("false");
  const [newThumbnailSize, setNewThumbnailSize] = useState("medium");
  const [creating, setCreating] = useState(false);
  const [editingId, setEditingId] = useState<number | null>(null);
  const [editingName, setEditingName] = useState("");
  const [switchedId, setSwitchedId] = useState<number | null>(null);

  const reload = useCallback(() => {
    listWorkspaces().then((result) => setWorkspaces(result ?? []));
  }, []);

  useEffect(() => {
    reload();
  }, [reload]);

  async function handleCreate() {
    if (!newName.trim()) return;
    setCreating(true);
    await createWorkspace(newName.trim(), newSidebarCollapsed, newThumbnailSize);
    setNewName("");
    setCreating(false);
    reload();
  }

  async function handleRename(workspaceId: number) {
    if (!editingName.trim()) return;
    await renameWorkspace(workspaceId, editingName.trim());
    setEditingId(null);
    reload();
  }

  async function handleSwitch(workspaceId: number) {
    await switchWorkspace(workspaceId);
    setSwitchedId(workspaceId);
    window.setTimeout(() => setSwitchedId((current) => (current === workspaceId ? null : current)), 1500);
  }

  async function handleDelete(workspaceId: number) {
    await deleteWorkspace(workspaceId);
    reload();
  }

  function thumbnailLabel(size: string): string {
    return t(THUMBNAIL_LABEL[size] ?? size);
  }

  return (
    <div className="card" style={{ maxWidth: 480, display: "flex", flexDirection: "column", gap: "var(--space-3)" }}>
      <div>
        <h2 className="view-subheading">{t("Workspaces")}</h2>
        <p className="import-form-summary" style={{ marginTop: 2 }}>
          {t("Saved layouts you can switch back to: sidebar state and thumbnail size.")}
        </p>
      </div>

      {workspaces && workspaces.length > 0 && (
        <div className="shortcuts-list">
          {workspaces.map((workspace) => (
            <div className="shortcuts-row" key={workspace.id}>
              {editingId === workspace.id ? (
                <input
                  className="input"
                  autoFocus
                  value={editingName}
                  onChange={(event) => setEditingName(event.target.value)}
                  onKeyDown={(event) => {
                    if (event.key === "Enter") handleRename(workspace.id);
                    if (event.key === "Escape") setEditingId(null);
                  }}
                  onBlur={() => handleRename(workspace.id)}
                />
              ) : (
                <span className="shortcuts-row-label">
                  {workspace.name}
                  <span className="muted" style={{ marginLeft: 8, fontSize: "var(--text-xs)" }}>
                    {workspace.sidebar_collapsed === "true"
                      ? t("{size}, sidebar collapsed", { size: thumbnailLabel(workspace.thumbnail_size) })
                      : t("{size}, sidebar open", { size: thumbnailLabel(workspace.thumbnail_size) })}
                  </span>
                </span>
              )}
              <div className="shortcuts-row-controls">
                <button className="btn btn-secondary" onClick={() => handleSwitch(workspace.id)}>
                  {switchedId === workspace.id ? (
                    <>
                      <Check size={13} /> {t("Switched")}
                    </>
                  ) : (
                    t("Switch")
                  )}
                </button>
                <button
                  className="icon-btn"
                  aria-label={t("Rename {name}", { name: workspace.name })}
                  onClick={() => {
                    setEditingId(workspace.id);
                    setEditingName(workspace.name);
                  }}
                >
                  <Pencil size={13} />
                </button>
                <button
                  className="icon-btn"
                  aria-label={t("Delete {name}", { name: workspace.name })}
                  onClick={() => handleDelete(workspace.id)}
                >
                  <Trash2 size={13} />
                </button>
              </div>
            </div>
          ))}
        </div>
      )}

      <details>
        <summary className="view-subheading" style={{ cursor: "pointer" }}>
          {t("New workspace")}
        </summary>
        <div style={{ display: "flex", flexDirection: "column", gap: "var(--space-2)", marginTop: "var(--space-2)" }}>
          <input
            className="input"
            placeholder={t("e.g. Reading, Focus, Browsing")}
            value={newName}
            onChange={(event) => setNewName(event.target.value)}
          />
          <div className="import-form-row">
            <select
              className="input"
              value={newSidebarCollapsed}
              onChange={(event) => setNewSidebarCollapsed(event.target.value as "true" | "false")}
            >
              <option value="false">{t("Sidebar open")}</option>
              <option value="true">{t("Sidebar collapsed")}</option>
            </select>
            <select className="input" value={newThumbnailSize} onChange={(event) => setNewThumbnailSize(event.target.value)}>
              {THUMBNAIL_SIZES.map((size) => (
                <option key={size} value={size}>
                  {thumbnailLabel(size)}
                </option>
              ))}
            </select>
          </div>
          <button className="btn btn-primary" disabled={creating || !newName.trim()} onClick={handleCreate}>
            <Plus size={14} /> {t("Save workspace")}
          </button>
        </div>
      </details>
    </div>
  );
}
