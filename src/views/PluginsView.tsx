import { useCallback, useEffect, useState, type FormEvent } from "react";
import { Blocks, Package, Plus, RefreshCw, Trash2, X } from "lucide-react";
import { EmptyState } from "@/components/EmptyState";
import {
  clearPluginErrors,
  disablePlugin,
  enablePlugin,
  exportArchive,
  exportPackageToFile,
  grantPluginPermission,
  importPackage,
  importLetterboxd,
  installPlugin,
  listCollections,
  listPluginErrors,
  listPluginEventLog,
  listPlugins,
  listPortabilityImportRuns,
  previewImport,
  previewLetterboxdImport,
  reloadPlugin,
  removePlugin,
  revokePluginPermission,
  searchLibrary,
} from "@/lib/tauri";
import type {
  Collection,
  ImportMode,
  ImportSummary,
  LetterboxdImportSummary,
  Plugin,
  PluginError,
  PluginEventLogEntry,
  PortabilityImportRun,
  PortabilitySubEntityType,
  SearchResult,
} from "@/types/media";
import { useI18n } from "@/i18n";
import { formatDateTime } from "@/lib/format";

const SUB_ENTITY_LABELS: Record<PortabilitySubEntityType, string> = {
  notes: "Notes",
  journal_entries: "Journal entries",
  bookmarks: "Bookmarks",
  quotes: "Quotes",
  snapshots: "Snapshots",
  ratings: "Ratings",
  tags: "Tags",
  relationships: "Genres & people",
  attachments: "Attachments",
  metadata: "Metadata field states",
};

const EXAMPLE_MANIFEST = `{
  "id": "com.example.my-plugin",
  "name": "My Plugin",
  "version": "1.0.0",
  "sdk_version": "1.0",
  "capabilities": ["command_palette_command"],
  "permissions": ["register_commands"],
  "subscribes_to": ["media_imported"]
}`;

// ---------------------------------------------------------------------
// Plugins tab
// ---------------------------------------------------------------------

function InstallPluginForm({ onInstalled }: { onInstalled: () => void }) {
  const { t } = useI18n();
  const [open, setOpen] = useState(false);
  const [manifestText, setManifestText] = useState(EXAMPLE_MANIFEST);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    let manifest: Record<string, unknown>;
    try {
      manifest = JSON.parse(manifestText);
    } catch {
      setError(t("That's not valid JSON. Check for a stray comma or a missing quote."));
      return;
    }
    setBusy(true);
    setError(null);
    const result = await installPlugin(manifest as never);
    setBusy(false);
    if (!result) {
      setError(
        t(
          "Install failed. The manifest is probably missing a required field, or its id, version, or capabilities don't match what Dorwy recognizes.",
        ),
      );
      return;
    }
    setManifestText(EXAMPLE_MANIFEST);
    setOpen(false);
    onInstalled();
  }

  if (!open) {
    return (
      <button className="btn btn-primary" onClick={() => setOpen(true)}>
        <Plus size={14} /> {t("Install a plugin")}
      </button>
    );
  }

  return (
    <form className="stacked-form" onSubmit={handleSubmit}>
      <p className="muted">
        {t(
          "Paste the plugin's manifest, a plain JSON file the plugin's author provides. No plugin runtime executes code in this build yet. Installing registers what the manifest declares, so the rest of Dorwy, the Command Palette and notifications included, can already see it.",
        )}
      </p>
      <textarea
        className="input"
        rows={10}
        value={manifestText}
        onChange={(event) => setManifestText(event.target.value)}
        spellCheck={false}
      />
      {error && <p className="import-form-error">{error}</p>}
      <div className="stacked-form-inline">
        <button className="btn btn-primary" type="submit" disabled={busy}>
          {busy ? t("Installing...") : t("Install")}
        </button>
        <button className="btn-text" type="button" onClick={() => setOpen(false)}>
          {t("Cancel")}
        </button>
      </div>
    </form>
  );
}

function PluginErrorLog({ plugin, onChanged }: { plugin: Plugin; onChanged: () => void }) {
  const { t } = useI18n();
  const [errors, setErrors] = useState<PluginError[] | null>(null);

  useEffect(() => {
    listPluginErrors(plugin.id).then((result) => setErrors(result ?? []));
  }, [plugin.id, plugin.error_count]);

  if (!errors || errors.length === 0) return null;

  async function handleClear() {
    await clearPluginErrors(plugin.id);
    onChanged();
  }

  return (
    <div className="health-section">
      <div className="health-section-header">
        <span className="muted">
          {errors.length === 1 ? t("1 recorded error") : t("{count} recorded errors", { count: errors.length })}
        </span>
        <button className="btn-text" onClick={handleClear}>
          {t("Clear")}
        </button>
      </div>
      <ul className="health-run-list">
        {errors.slice(0, 5).map((err) => (
          <li key={err.id} className="health-run-row">
            <span className="health-run-path">{err.message}</span>
            <span className="muted">{formatDateTime(err.created_at)}</span>
          </li>
        ))}
      </ul>
    </div>
  );
}

function PluginEventLog({ pluginId }: { pluginId: string }) {
  const { t } = useI18n();
  const [events, setEvents] = useState<PluginEventLogEntry[] | null>(null);

  useEffect(() => {
    listPluginEventLog(pluginId, 12).then((result) => setEvents(result ?? []));
  }, [pluginId]);

  if (events === null) {
    return <p className="muted">{t("Loading…")}</p>;
  }
  if (events.length === 0) {
    return <p className="muted">{t("No plugin events recorded yet.")}</p>;
  }

  return (
    <div className="health-section">
      <div className="health-section-header">
        <span className="muted">{t("Recent events ({count})", { count: events.length })}</span>
      </div>
      <ul className="health-run-list">
        {events.map((ev) => (
          <li key={ev.id} className="health-run-row">
            <span className="health-run-path mono">{ev.event_name}</span>
            <span className="muted tabular-nums">{formatDateTime(ev.created_at)}</span>
          </li>
        ))}
      </ul>
    </div>
  );
}

function PluginCard({ plugin, onChanged }: { plugin: Plugin; onChanged: () => void }) {
  const { t } = useI18n();
  const [showErrors, setShowErrors] = useState(false);
  const [showEvents, setShowEvents] = useState(false);
  const missingPermissions = plugin.permissions_requested.filter(
    (permission) => !plugin.permissions_granted.includes(permission),
  );
  const canEnable = missingPermissions.length === 0;

  async function handleTogglePermission(permission: string, granted: boolean) {
    if (granted) await revokePluginPermission(plugin.id, permission as never);
    else await grantPluginPermission(plugin.id, permission as never);
    onChanged();
  }

  async function handleToggleEnabled() {
    if (plugin.state === "enabled") await disablePlugin(plugin.id);
    else if (canEnable) await enablePlugin(plugin.id);
    onChanged();
  }

  async function handleReload() {
    await reloadPlugin(plugin.id);
    onChanged();
  }

  async function handleRemove() {
    await removePlugin(plugin.id, true);
    onChanged();
  }

  return (
    <li className="automation-rule-card card">
      <div className="automation-rule-header">
        <label className="notification-settings-toggle">
          <input
            type="checkbox"
            checked={plugin.state === "enabled"}
            disabled={plugin.state !== "enabled" && !canEnable}
            onChange={handleToggleEnabled}
          />
          <strong>{plugin.name}</strong>
        </label>
        <span className="chip">v{plugin.version}</span>
        <span className="chip">{plugin.state}</span>
      </div>

      {plugin.description && <p className="muted">{plugin.description}</p>}
      {plugin.author && <p className="muted">{t("by {author}", { author: plugin.author })}</p>}
      {plugin.disabled_reason && <p className="import-form-error">{plugin.disabled_reason}</p>}

      {plugin.capabilities.length > 0 && (
        <p className="muted">{t("Capabilities: {list}", { list: plugin.capabilities.join(", ") })}</p>
      )}
      <p className="muted">
        {plugin.entry_point
          ? t("Runs its own code ({path}) through the plugin runtime.", { path: plugin.entry_point })
          : t("Declarative only, nothing to run. A theme, or capabilities that are config only.")}
      </p>

      {plugin.permissions_requested.length > 0 && (
        <div className="notification-settings-grid">
          {plugin.permissions_requested.map((permission) => {
            const granted = plugin.permissions_granted.includes(permission);
            return (
              <label key={permission} className="notification-settings-toggle">
                <input
                  type="checkbox"
                  checked={granted}
                  onChange={() => handleTogglePermission(permission, granted)}
                />
                {permission}
              </label>
            );
          })}
        </div>
      )}
      {!canEnable && plugin.state !== "enabled" && (
        <p className="muted">{t("Grant every requested permission above to enable this plugin.")}</p>
      )}

      <div className="automation-rule-actions">
        {plugin.state === "enabled" && (
          <button className="btn-text" onClick={handleReload}>
            <RefreshCw size={13} /> {t("Reload")}
          </button>
        )}
        {plugin.error_count > 0 && (
          <button className="btn-text" onClick={() => setShowErrors((v) => !v)}>
            {plugin.error_count === 1 ? t("1 error") : t("{count} errors", { count: plugin.error_count })}
          </button>
        )}
        <button className="btn-text" onClick={() => setShowEvents((v) => !v)}>
          {showEvents ? t("Hide events") : t("Event log")}
        </button>
        <button className="btn-text" onClick={handleRemove}>
          <Trash2 size={13} /> {t("Remove")}
        </button>
      </div>

      {showErrors && <PluginErrorLog plugin={plugin} onChanged={onChanged} />}
      {showEvents && <PluginEventLog pluginId={plugin.id} />}
    </li>
  );
}

function PluginsTab() {
  const { t } = useI18n();
  const [plugins, setPlugins] = useState<Plugin[]>([]);
  const [loading, setLoading] = useState(true);

  const refresh = useCallback(() => {
    listPlugins().then((result) => {
      setPlugins(result ?? []);
      setLoading(false);
    });
  }, []);

  useEffect(() => {
    refresh();
  }, [refresh]);

  if (loading) return null;

  return (
    <div className="automation-view">
      <div className="automation-view-header">
        <p className="view-subheading">
          {t(
            "Plugins are optional, and Dorwy works fully without any. Everything a plugin does here is visible and permissioned, so nothing runs until you grant it access.",
          )}
        </p>
        <InstallPluginForm onInstalled={refresh} />
      </div>

      {plugins.length === 0 ? (
        <EmptyState
          icon={Blocks}
          title={t("No plugins installed")}
          description={t(
            "Install a plugin's manifest to see it register commands, importers, or other capabilities here.",
          )}
        />
      ) : (
        <ul className="automation-rule-list">
          {plugins.map((plugin) => (
            <PluginCard key={plugin.id} plugin={plugin} onChanged={refresh} />
          ))}
        </ul>
      )}
    </div>
  );
}

// ---------------------------------------------------------------------
// Import & Export tab
// ---------------------------------------------------------------------

function SubEntityCheckboxes({
  selected,
  onChange,
}: {
  selected: PortabilitySubEntityType[];
  onChange: (next: PortabilitySubEntityType[]) => void;
}) {
  const { t } = useI18n();
  function toggle(key: PortabilitySubEntityType) {
    onChange(selected.includes(key) ? selected.filter((k) => k !== key) : [...selected, key]);
  }
  return (
    <div className="notification-settings-grid">
      {(Object.keys(SUB_ENTITY_LABELS) as PortabilitySubEntityType[]).map((key) => (
        <label key={key} className="notification-settings-toggle">
          <input type="checkbox" checked={selected.includes(key)} onChange={() => toggle(key)} />
          {t(SUB_ENTITY_LABELS[key])}
        </label>
      ))}
    </div>
  );
}

export interface ExportScopeValue {
  mediaIds: number[] | undefined;
  collectionIds: number[] | undefined;
}

/** Export scope selection. `undefined` in either field means
 * "everything", the same convention the backend's own
 * `media_ids=None`/`collection_ids=None` already use. */
function ExportScopePicker({ value, onChange }: { value: ExportScopeValue; onChange: (next: ExportScopeValue) => void }) {
  const { t } = useI18n();
  const [mode, setMode] = useState<"everything" | "selected">(value.mediaIds || value.collectionIds ? "selected" : "everything");
  const [selectedMedia, setSelectedMedia] = useState<{ id: number; title: string }[]>([]);
  const [selectedCollectionIds, setSelectedCollectionIds] = useState<number[]>(value.collectionIds ?? []);
  const [collections, setCollections] = useState<Collection[]>([]);
  const [searchQuery, setSearchQuery] = useState("");
  const [searchResults, setSearchResults] = useState<SearchResult[]>([]);

  useEffect(() => {
    listCollections().then((result) => setCollections(result ?? []));
  }, []);

  useEffect(() => {
    if (searchQuery.trim().length < 2) {
      setSearchResults([]);
      return;
    }
    let cancelled = false;
    searchLibrary(searchQuery).then((found) => {
      if (!cancelled) setSearchResults((found ?? []).slice(0, 8));
    });
    return () => {
      cancelled = true;
    };
  }, [searchQuery]);

  function emit(nextMode: "everything" | "selected", media: { id: number; title: string }[], collectionIds: number[]) {
    if (nextMode === "everything") {
      onChange({ mediaIds: undefined, collectionIds: undefined });
    } else {
      onChange({
        mediaIds: media.length > 0 ? media.map((m) => m.id) : [],
        collectionIds: collectionIds.length > 0 ? collectionIds : [],
      });
    }
  }

  function handleModeChange(nextMode: "everything" | "selected") {
    setMode(nextMode);
    emit(nextMode, selectedMedia, selectedCollectionIds);
  }

  function addMedia(result: SearchResult) {
    if (selectedMedia.some((m) => m.id === result.media_id)) return;
    const next = [...selectedMedia, { id: result.media_id, title: result.title }];
    setSelectedMedia(next);
    setSearchQuery("");
    setSearchResults([]);
    emit(mode, next, selectedCollectionIds);
  }

  function removeMedia(id: number) {
    const next = selectedMedia.filter((m) => m.id !== id);
    setSelectedMedia(next);
    emit(mode, next, selectedCollectionIds);
  }

  function toggleCollection(id: number) {
    const next = selectedCollectionIds.includes(id)
      ? selectedCollectionIds.filter((c) => c !== id)
      : [...selectedCollectionIds, id];
    setSelectedCollectionIds(next);
    emit(mode, selectedMedia, next);
  }

  return (
    <div>
      <div className="stacked-form-inline">
        <label className="notification-settings-toggle">
          <input
            type="radio"
            name="export-scope"
            checked={mode === "everything"}
            onChange={() => handleModeChange("everything")}
          />
          {t("Entire library")}
        </label>
        <label className="notification-settings-toggle">
          <input
            type="radio"
            name="export-scope"
            checked={mode === "selected"}
            onChange={() => handleModeChange("selected")}
          />
          {t("Choose specific media and collections")}
        </label>
      </div>

      {mode === "selected" && (
        <div className="stacked-form">
          <input
            className="input"
            type="text"
            placeholder={t("Search media to add...")}
            value={searchQuery}
            onChange={(event) => setSearchQuery(event.target.value)}
          />
          {searchResults.length > 0 && (
            <ul className="health-run-list">
              {searchResults.map((result) => (
                <li key={result.media_id} className="health-run-row">
                  <span className="health-run-path">{result.title}</span>
                  <button className="btn-text" type="button" onClick={() => addMedia(result)}>
                    <Plus size={12} /> {t("Add")}
                  </button>
                </li>
              ))}
            </ul>
          )}
          {selectedMedia.length > 0 && (
            <div className="chip-row">
              {selectedMedia.map((m) => (
                <span key={m.id} className="chip">
                  {m.title}
                  <button
                    type="button"
                    className="chip-remove"
                    aria-label={t("Remove {title}", { title: m.title })}
                    onClick={() => removeMedia(m.id)}
                  >
                    <X size={10} />
                  </button>
                </span>
              ))}
            </div>
          )}
          {selectedMedia.length === 0 && (
            <p className="muted">{t("No specific media selected yet. Add some above.")}</p>
          )}

          {collections.length > 0 && (
            <>
              <p className="muted">{t("Collections to include:")}</p>
              <div className="notification-settings-grid">
                {collections.map((collection) => (
                  <label key={collection.id} className="notification-settings-toggle">
                    <input
                      type="checkbox"
                      checked={selectedCollectionIds.includes(collection.id)}
                      onChange={() => toggleCollection(collection.id)}
                    />
                    {collection.name}
                  </label>
                ))}
              </div>
            </>
          )}
        </div>
      )}
    </div>
  );
}

function ExportSection() {
  const { t } = useI18n();
  const [destinationPath, setDestinationPath] = useState("");
  const [compressed, setCompressed] = useState(true);
  const [include, setInclude] = useState<PortabilitySubEntityType[]>(
    Object.keys(SUB_ENTITY_LABELS) as PortabilitySubEntityType[],
  );
  const [scope, setScope] = useState<ExportScopeValue>({ mediaIds: undefined, collectionIds: undefined });
  const [busy, setBusy] = useState(false);
  const [summary, setSummary] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  async function handleExport(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!destinationPath.trim()) return;
    setBusy(true);
    setError(null);
    setSummary(null);
    const result = await exportPackageToFile(destinationPath.trim(), {
      include,
      compressed,
      mediaIds: scope.mediaIds,
      collectionIds: scope.collectionIds,
    });
    setBusy(false);
    if (!result) {
      setError(t("Export failed. Check that the destination's parent folder exists and is writable."));
      return;
    }
    setSummary(
      result.asset_count !== undefined
        ? t("Exported {count} media items and {artwork} artwork files to {path}.", {
            count: result.media_count,
            artwork: result.asset_count,
            path: result.path,
          })
        : t("Exported {count} media items to {path}.", { count: result.media_count, path: result.path }),
    );
  }

  return (
    <form className="export-panel" onSubmit={handleExport}>
      <p className="muted">
        {t(
          "Exports your library, every non-trashed media item with its notes and ratings, plus your collections and automation rules, unless you narrow it down below.",
        )}
      </p>
      <ExportScopePicker value={scope} onChange={setScope} />
      <SubEntityCheckboxes selected={include} onChange={setInclude} />
      <label className="notification-settings-toggle">
        <input type="checkbox" checked={compressed} onChange={(e) => setCompressed(e.target.checked)} />
        {t("Bundle artwork into a single .zip (uncheck for a plain .json with no images)")}
      </label>
      <div className="import-form-row">
        <input
          className="input"
          type="text"
          placeholder={t(compressed ? "/absolute/path/to/export.zip" : "/absolute/path/to/export.json")}
          dir="ltr"
          value={destinationPath}
          onChange={(event) => setDestinationPath(event.target.value)}
        />
        <button className="btn btn-primary" type="submit" disabled={busy || !destinationPath.trim()}>
          {busy ? t("Exporting...") : t("Export")}
        </button>
      </div>
      {summary && <p className="import-form-summary">{summary}</p>}
      {error && <p className="import-form-error">{error}</p>}
    </form>
  );
}

function ArchiveSection() {
  const { t } = useI18n();
  const [destinationDir, setDestinationDir] = useState("");
  const [busy, setBusy] = useState(false);
  const [summary, setSummary] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  async function handleExport(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!destinationDir.trim()) return;
    setBusy(true);
    setError(null);
    setSummary(null);
    const result = await exportArchive(destinationDir.trim());
    setBusy(false);
    if (!result) {
      setError(t("Archive export failed. Check that the destination folder is writable."));
      return;
    }
    setSummary(
      t("Wrote a Markdown folder for {count} media items to {destination}.", {
        count: result.media_count,
        destination: result.destination,
      }),
    );
  }

  return (
    <form className="export-panel" onSubmit={handleExport}>
      <p className="muted">
        {t(
          "Archive Mode writes one plain folder per media item, each with a readable Markdown file and its artwork. Knowledge that stays useful even if Dorwy is never opened again.",
        )}
      </p>
      <div className="import-form-row">
        <input
          className="input"
          type="text"
          placeholder={t("/absolute/path/to/an/empty/folder")}
          dir="ltr"
          value={destinationDir}
          onChange={(event) => setDestinationDir(event.target.value)}
        />
        <button className="btn btn-primary" type="submit" disabled={busy || !destinationDir.trim()}>
          {busy ? t("Writing...") : t("Export as Archive")}
        </button>
      </div>
      {summary && <p className="import-form-summary">{summary}</p>}
      {error && <p className="import-form-error">{error}</p>}
    </form>
  );
}

const MODE_DESCRIPTIONS: Record<ImportMode, string> = {
  merge: "Fills in what's missing on matching items and adds anything new. Never overwrites a field you already set.",
  replace: "Overwrites matching items' details from the package. New sub-entities are still just added.",
  skip_existing: "Imports only items that don't already exist. Anything that matches is left untouched.",
};

function ImportSummaryView({ summary }: { summary: ImportSummary }) {
  const { t } = useI18n();
  return (
    <div className="health-section">
      <p className="import-form-summary">
        {summary.dry_run
          ? t("Dry run: would create {created} new items and match {matched} existing ones.", {
              created: summary.media_created,
              matched: summary.media_matched,
            })
          : t("Created {created} new items and matched {matched} existing ones.", {
              created: summary.media_created,
              matched: summary.media_matched,
            })}
        {summary.media_fields_filled > 0 && (
          <span> {t("{count} empty fields were filled.", { count: summary.media_fields_filled })}</span>
        )}{" "}
        {t("{added} sub-entities added, {skipped} skipped as duplicates.", {
          added: summary.sub_entities_created,
          skipped: summary.sub_entities_skipped,
        })}
        {summary.collections_created > 0 && (
          <span> {t("{count} new collections.", { count: summary.collections_created })}</span>
        )}
        {summary.automation_rules_imported > 0 && (
          <span>
            {" "}
            {t("{count} automation rules imported, disabled by default.", {
              count: summary.automation_rules_imported,
            })}
          </span>
        )}
      </p>
      {summary.media_items.length > 0 && (
        <ul className="health-run-list">
          {summary.media_items.slice(0, 20).map((item, index) => (
            <li key={index} className="health-run-row">
              <span className="health-run-path">{item.title}</span>
              <span className="muted">{item.action}</span>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}

function ImportSection({ onImported }: { onImported: () => void }) {
  const { t } = useI18n();
  const [packagePath, setPackagePath] = useState("");
  const [mode, setMode] = useState<ImportMode>("merge");
  const [busy, setBusy] = useState(false);
  const [summary, setSummary] = useState<ImportSummary | null>(null);
  const [error, setError] = useState<string | null>(null);

  async function handlePreview() {
    if (!packagePath.trim()) return;
    setBusy(true);
    setError(null);
    const result = await previewImport(packagePath.trim(), mode);
    setBusy(false);
    if (!result) {
      setError(t("Couldn't read that package. Check the path and make sure it's a Dorwy export."));
      return;
    }
    setSummary(result);
  }

  async function handleImport() {
    if (!packagePath.trim()) return;
    setBusy(true);
    setError(null);
    const result = await importPackage(packagePath.trim(), mode, false);
    setBusy(false);
    if (!result) {
      setError(t("Import failed. Check the path and make sure it's a Dorwy export."));
      return;
    }
    setSummary(result);
    onImported();
  }

  return (
    <div className="export-panel">
      <p className="muted">
        {t(
          "Import a package exported from this or another Dorwy library. Preview first to see exactly what would happen. Nothing is written until you choose Import.",
        )}
      </p>
      <div className="import-form-row">
        <input
          className="input"
          type="text"
          placeholder={t("/absolute/path/to/export.zip or .json")}
          dir="ltr"
          value={packagePath}
          onChange={(event) => setPackagePath(event.target.value)}
        />
        <select
          className="input import-form-select"
          value={mode}
          onChange={(event) => setMode(event.target.value as ImportMode)}
        >
          <option value="merge">{t("Merge")}</option>
          <option value="replace">{t("Replace")}</option>
          <option value="skip_existing">{t("Skip existing")}</option>
        </select>
      </div>
      <p className="muted">{t(MODE_DESCRIPTIONS[mode])}</p>
      <div className="stacked-form-inline">
        <button className="btn-text" type="button" disabled={busy || !packagePath.trim()} onClick={handlePreview}>
          {t("Preview")}
        </button>
        <button
          className="btn btn-primary"
          type="button"
          disabled={busy || !packagePath.trim()}
          onClick={handleImport}
        >
          {busy ? t("Working...") : t("Import")}
        </button>
      </div>
      {error && <p className="import-form-error">{error}</p>}
      {summary && <ImportSummaryView summary={summary} />}
    </div>
  );
}

function ImportHistory({ runs }: { runs: PortabilityImportRun[] }) {
  const { t } = useI18n();
  if (runs.length === 0) return null;
  return (
    <div className="automation-history">
      <h2 className="view-subheading">{t("Recent imports")}</h2>
      <ul className="note-list">
        {runs.map((run) => (
          <li key={run.id} className="automation-run-row">
            <span>
              <strong>{run.mode}</strong>{" "}
              <span className="muted">
                ·{" "}
                {t("{created} created, {matched} matched", {
                  created: run.summary.media_created,
                  matched: run.summary.media_matched,
                })}{" "}
                · {formatDateTime(run.created_at)}
              </span>
            </span>
            <span className="muted">{run.source_path}</span>
          </li>
        ))}
      </ul>
    </div>
  );
}

function LetterboxdSummaryView({ summary }: { summary: LetterboxdImportSummary }) {
  const { t } = useI18n();
  const counts = {
    ratings: summary.ratings_imported,
    sessions: summary.watch_sessions_imported,
    reviews: summary.reviews_imported,
    favorites: summary.favorites_imported,
    watchlist: summary.watchlist_added,
  };
  return (
    <div className="health-section">
      <p className="import-form-summary">
        {summary.dry_run
          ? t(
              "Dry run: would import {ratings} ratings, {sessions} watch sessions, {reviews} reviews, {favorites} favorites, and {watchlist} watchlist items.",
              counts,
            )
          : t(
              "Imported {ratings} ratings, {sessions} watch sessions, {reviews} reviews, {favorites} favorites, and {watchlist} watchlist items.",
              counts,
            )}
        {summary.media_created > 0 && (
          <span>
            {" "}
            {t("{count} new library items were created for films that weren't here yet.", {
              count: summary.media_created,
            })}
          </span>
        )}
        {summary.skipped > 0 && (
          <span>
            {" "}
            {t("{count} rows were skipped because a title or content was missing.", { count: summary.skipped })}
          </span>
        )}
      </p>
      {summary.created_media.length > 0 && (
        <ul className="health-run-list">
          {summary.created_media.slice(0, 20).map((item, index) => (
            <li key={index} className="health-run-row">
              <span className="health-run-path">{item.title}</span>
              <span className="muted">{item.year ?? t("unknown year")}</span>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}

function LetterboxdImportSection() {
  const { t } = useI18n();
  const [exportPath, setExportPath] = useState("");
  const [busy, setBusy] = useState(false);
  const [summary, setSummary] = useState<LetterboxdImportSummary | null>(null);
  const [error, setError] = useState<string | null>(null);

  async function handlePreview() {
    if (!exportPath.trim()) return;
    setBusy(true);
    setError(null);
    const result = await previewLetterboxdImport(exportPath.trim());
    setBusy(false);
    if (!result) {
      setError(t("Couldn't read that export. Check the path and make sure it's a Letterboxd .zip or folder."));
      return;
    }
    setSummary(result);
  }

  async function handleImport() {
    if (!exportPath.trim()) return;
    setBusy(true);
    setError(null);
    const result = await importLetterboxd(exportPath.trim());
    setBusy(false);
    if (!result) {
      setError(t("Import failed. Check the path and make sure it's a Letterboxd .zip or folder."));
      return;
    }
    setSummary(result);
  }

  return (
    <div className="export-panel">
      <h2 className="view-subheading">{t("Import from Letterboxd")}</h2>
      <p className="muted">
        {t(
          'Point this at a Letterboxd "Export Data" .zip, or the folder you already unzipped. Ratings, your watch diary, reviews, likes, and your watchlist all come in, whatever the export actually contains. Films that are not in your library yet are added without a file, just to hold your rating and history. Preview first, nothing is written until you choose Import.',
        )}
      </p>
      <div className="import-form-row">
        <input
          className="input"
          type="text"
          placeholder={t("/absolute/path/to/letterboxd-export.zip")}
          dir="ltr"
          value={exportPath}
          onChange={(event) => setExportPath(event.target.value)}
        />
      </div>
      <div className="stacked-form-inline">
        <button className="btn-text" type="button" disabled={busy || !exportPath.trim()} onClick={handlePreview}>
          {t("Preview")}
        </button>
        <button
          className="btn btn-primary"
          type="button"
          disabled={busy || !exportPath.trim()}
          onClick={handleImport}
        >
          {busy ? t("Working...") : t("Import")}
        </button>
      </div>
      {error && <p className="import-form-error">{error}</p>}
      {summary && <LetterboxdSummaryView summary={summary} />}
    </div>
  );
}

function PortabilityTab() {
  const [runs, setRuns] = useState<PortabilityImportRun[]>([]);

  const refresh = useCallback(() => {
    listPortabilityImportRuns().then((result) => setRuns(result ?? []));
  }, []);

  useEffect(() => {
    refresh();
  }, [refresh]);

  return (
    <div className="automation-view">
      <ExportSection />
      <ArchiveSection />
      <ImportSection onImported={refresh} />
      <ImportHistory runs={runs} />
      <LetterboxdImportSection />
    </div>
  );
}

// ---------------------------------------------------------------------

/** The plugin system and import/export together: both are ways data
 * crosses Dorwy's boundary, code declaring itself in and your own
 * knowledge moving out, so they share one view with two tabs. */
export function PluginsView() {
  const { t } = useI18n();
  const [tab, setTab] = useState<"plugins" | "portability">("plugins");

  return (
    <div>
      <div className="media-detail-tabs" role="tablist">
        <button
          role="tab"
          className="media-detail-tab"
          data-active={tab === "plugins"}
          onClick={() => setTab("plugins")}
        >
          <Blocks size={13} style={{ marginRight: 6, verticalAlign: -2 }} /> {t("Plugins")}
        </button>
        <button
          role="tab"
          className="media-detail-tab"
          data-active={tab === "portability"}
          onClick={() => setTab("portability")}
        >
          <Package size={13} style={{ marginRight: 6, verticalAlign: -2 }} /> {t("Import & Export")}
        </button>
      </div>
      <div className="media-detail-tab-content">{tab === "plugins" ? <PluginsTab /> : <PortabilityTab />}</div>
    </div>
  );
}
