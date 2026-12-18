import { Check, Download, Palette, Save, Trash2, Upload } from "lucide-react";
import { useEffect, useMemo, useState } from "react";
import { useTheme } from "@/state/ThemeContext";
import {
  applyThemeToDocument,
  BUILTIN_DARK,
  BUILTIN_LIGHT,
  COLOR_LABELS,
  isDorwyBuiltin,
  NEW_THEME_TEMPLATE,
  THEME_COLOR_KEYS,
  THEME_PACKS,
  themeToPlainObject,
  type ThemeDefinition,
} from "@/state/themeModel";
import { useI18n } from "@/i18n";

/**
 * The scale of one preview card, in px, the preview renders at this
 * fixed width regardless of the panel's own width so what you see is
 * what you'll get.
 */
const PREVIEW_WIDTH = 336;

/** Native `<input type="color">` strictly requires `#rrggbb` (no alpha channel). */
function toColorInputHex(value: string): string {
  const trimmed = value.trim();
  if (/^#[0-9a-f]{6}$/i.test(trimmed)) return trimmed.toLowerCase();
  if (/^#[0-9a-f]{8}$/i.test(trimmed)) return trimmed.slice(0, 7).toLowerCase();
  if (/^#[0-9a-f]{3,4}$/i.test(trimmed)) {
    const [, r, g, b] = trimmed;
    return `#${r}${r}${g}${g}${b}${b}`.toLowerCase();
  }
  return "#000000";
}

function PreviewCard({ colors }: { colors: ThemeDefinition["colors"] }) {
  const { t } = useI18n();
  return (
    <div
      className="theme-preview"
      style={
        {
          "--p-bg": colors.bg,
          "--p-sidebar": colors.bgSidebar,
          "--p-elevated": colors.bgElevated,
          "--p-hover": colors.bgHover,
          "--p-border": colors.border,
          "--p-text": colors.textPrimary,
          "--p-text-2": colors.textSecondary,
          "--p-accent": colors.accent,
          "--p-accent-strong": colors.accentStrong,
          "--p-on-accent": colors.accentContrast,
          "--p-favorite": colors.favorite,
          "--p-danger": colors.danger,
        } as React.CSSProperties
      }
    >
      <div className="theme-preview-sidebar">
        <span className="theme-preview-dot" />
        <span />
        <span />
        <span />
      </div>
      <div className="theme-preview-main">
        <div className="theme-preview-topbar">
          <span className="theme-preview-chip">{t("Search…")}</span>
          <span className="theme-preview-fab" />
        </div>
        <div className="theme-preview-grid">
          <div className="theme-preview-card">
            <div className="theme-preview-poster" />
            <span className="theme-preview-line" />
            <span className="theme-preview-line short" />
          </div>
          <div className="theme-preview-card">
            <div className="theme-preview-poster" />
            <span className="theme-preview-line" />
            <span className="theme-preview-line short" />
          </div>
          <div className="theme-preview-card">
            <div className="theme-preview-poster" />
            <span className="theme-preview-line" />
            <span className="theme-preview-line short" />
          </div>
          <div className="theme-preview-card">
            <div className="theme-preview-poster" />
            <span className="theme-preview-line" />
            <span className="theme-preview-line short" />
          </div>
        </div>
        <div className="theme-preview-buttons">
          <span className="theme-preview-btn primary">{t("Primary")}</span>
          <span className="theme-preview-btn">{t("Secondary")}</span>
          <span className="theme-preview-heart" aria-hidden="true">
            ♥
          </span>
        </div>
      </div>
    </div>
  );
}

/**
 * A full theme engine: pick a base, edit every color token with a live
 * preview that re-renders the app's own shapes (sidebar, grid, buttons)
 * in your palette, then save and apply, export to a `.json` file, or
 * import one back. The app re-themes instantly, no reload.
 */
export function ThemesView() {
  const { theme, savedThemes, applyTheme, saveTheme, deleteTheme, importTheme } = useTheme();
  const { t } = useI18n();

  // The editor draft, starts from the active theme, edited freely
  // without touching the app until "Save & apply" (or "Preview" below).
  const [draft, setDraft] = useState<ThemeDefinition>(theme);
  const [dirty, setDirty] = useState(false);
  const [message, setMessage] = useState<string | null>(null);
  const [importText, setImportText] = useState("");
  const [importOpen, setImportOpen] = useState(false);
  const [themeQuery, setThemeQuery] = useState("");
  const [modeFilter, setModeFilter] = useState<"all" | "light" | "dark">("all");

  useEffect(() => {
    if (!dirty) setDraft(theme);
  }, [theme, dirty]);

  function flash(text: string) {
    setMessage(text);
    window.setTimeout(() => setMessage((current) => (current === text ? null : current)), 2500);
  }

  function patchDraft(patch: Partial<ThemeDefinition>) {
    setDraft((current) => ({ ...current, ...patch }));
    setDirty(true);
  }

  function patchColor(key: keyof ThemeDefinition["colors"], value: string) {
    setDraft((current) => ({ ...current, colors: { ...current.colors, [key]: value } }));
    setDirty(true);
  }

  /** Apply the draft to the live app without saving it yet. */
  function previewLive() {
    applyThemeToDocument(draft);
    flash(t("Previewing, not saved yet"));
  }

  function saveAndApply() {
    const clean: ThemeDefinition = {
      ...draft,
      id: draft.id.trim() || `custom-${Date.now()}`,
      name: draft.name.trim() || t("My theme"),
    };
    saveTheme(clean);
    applyTheme(clean);
    setDraft(clean);
    setDirty(false);
    flash(t('Saved "{name}" and applied it', { name: clean.name }));
  }

  function exportTheme() {
    const text = JSON.stringify(themeToPlainObject(draft), null, 2);
    const blob = new Blob([text], { type: "application/json" });
    const url = URL.createObjectURL(blob);
    const anchor = document.createElement("a");
    anchor.href = url;
    anchor.download = `${(draft.name || "theme").replace(/[^a-z0-9_-]+/gi, "-").toLowerCase()}.json`;
    anchor.click();
    URL.revokeObjectURL(url);
    flash(t("Theme exported"));
  }

  function handleImport() {
    const error = importTheme(importText);
    if (error) {
      flash(t("Import failed: {error}", { error }));
      return;
    }
    setImportText("");
    setImportOpen(false);
    setDirty(false);
    flash(t("Theme imported and applied"));
  }

  const isPackTheme = THEME_PACKS.some((pack) => pack.themes.some((candidate) => candidate.id === draft.id));

  const gallery = useMemo(() => [BUILTIN_LIGHT, BUILTIN_DARK, ...savedThemes], [savedThemes]);

  return (
    <div>
      <div className="view-header">
        <div>
          <h1 className="view-heading">
            <Palette size={20} style={{ verticalAlign: "-3px", marginRight: 8 }} />
            {t("Themes")}
          </h1>
          <p className="view-subheading">
            {t("Make the app yours: every color, live preview, saved locally, shareable as JSON.")}
          </p>
        </div>
        <div style={{ display: "flex", gap: 8 }}>
          <button
            className="btn btn-secondary"
            onClick={() => {
              setDraft(NEW_THEME_TEMPLATE);
              setDirty(true);
            }}
          >
            {t("New theme")}
          </button>
          <button
            className="btn btn-secondary"
            onClick={() => setImportOpen((current) => !current)}
            title={t("Import a theme JSON file's contents")}
          >
            <Upload size={14} /> {t("Import")}
          </button>
        </div>
      </div>

      {message && <p className="theme-message">{message}</p>}

      {importOpen && (
        <div className="card theme-import-card">
          <label className="view-subheading" htmlFor="theme-import-text">
            {t("Paste a theme's JSON")}
          </label>
          <textarea
            id="theme-import-text"
            className="input theme-import-textarea"
            placeholder='{ "name": "Midnight", "mode": "dark", "colors": { ... } }'
            value={importText}
            onChange={(event) => setImportText(event.target.value)}
            rows={8}
          />
          <div style={{ display: "flex", gap: 8 }}>
            <button className="btn btn-primary" onClick={handleImport} disabled={!importText.trim()}>
              {t("Import & apply")}
            </button>
            <button className="btn btn-secondary" onClick={() => setImportOpen(false)}>
              {t("Cancel")}
            </button>
          </div>
        </div>
      )}

      <div className="card theme-editor-card theme-library-card">
        <div className="theme-library-header">
          <div>
            <span className="view-subheading">{t("Theme library")}</span>
            <p className="muted">{t("Pick any theme to apply it instantly. Everything is stored locally.")}</p>
          </div>
          <span className="theme-active-name">{theme.name}</span>
        </div>

        <div className="theme-filter-bar">
          <input
            className="input"
            type="text"
            placeholder={t("Filter themes by name…")}
            value={themeQuery}
            onChange={(event) => setThemeQuery(event.target.value)}
          />
          <div style={{ display: "flex", gap: 6 }}>
            {(["all", "light", "dark"] as const).map((mode) => (
              <button
                key={mode}
                className="timeline-filter-btn"
                data-active={modeFilter === mode}
                onClick={() => setModeFilter(mode)}
              >
                {mode === "all" ? t("All") : mode === "light" ? t("Light") : t("Dark")}
              </button>
            ))}
          </div>
          <span className="muted tabular-nums" style={{ marginInlineStart: "auto", fontSize: "var(--text-xs)" }}>
            {t("{count} themes", {
              count: THEME_PACKS.reduce(
                (acc, pack) =>
                  acc +
                  pack.themes.filter(
                    (c) =>
                      (modeFilter === "all" || c.mode === modeFilter) &&
                      (!themeQuery.trim() || c.name.toLowerCase().includes(themeQuery.trim().toLowerCase())),
                  ).length,
                0,
              ),
            })}
          </span>
        </div>

        {THEME_PACKS.map((pack) => {
          const filtered = pack.themes.filter(
            (candidate) =>
              (modeFilter === "all" || candidate.mode === modeFilter) &&
              (!themeQuery.trim() || candidate.name.toLowerCase().includes(themeQuery.trim().toLowerCase())),
          );
          if (filtered.length === 0) return null;
          return (
            <div key={pack.id} className="theme-pack">
              <p className="theme-pack-title">
                {t(pack.label)} ({filtered.length})
              </p>
              <div className="theme-pack-grid">
                {filtered.map((candidate) => {
                  const active = candidate.id === theme.id;
                  return (
                    <button
                      key={candidate.id}
                      className="theme-swatch-card"
                      data-active={active}
                      onClick={() => {
                        applyTheme(candidate);
                        setDraft(candidate);
                        setDirty(false);
                      }}
                      title={candidate.name}
                    >
                      <span className="theme-swatch-strips" aria-hidden="true">
                        <span style={{ background: candidate.colors.bg }} />
                        <span style={{ background: candidate.colors.bgSidebar }} />
                        <span style={{ background: candidate.colors.bgElevated }} />
                        <span style={{ background: candidate.colors.accent }} />
                        <span style={{ background: candidate.colors.favorite }} />
                      </span>
                      <span className="theme-swatch-name">{candidate.name}</span>
                      <span className="theme-swatch-mode">
                        {candidate.mode === "dark" ? t("Dark") : t("Light")}
                        {active && <Check size={12} aria-hidden="true" />}
                      </span>
                    </button>
                  );
                })}
              </div>
            </div>
          );
        })}
      </div>

      <div className="theme-editor-layout">
        {/* ---- Left: the editor ---- */}
        <div className="theme-editor-column">
          <div className="card theme-editor-card">
            <div className="theme-editor-row">
              <label className="view-subheading" htmlFor="theme-name">
                {t("Name")}
              </label>
              <input
                id="theme-name"
                className="input"
                value={draft.name}
                onChange={(event) => patchDraft({ name: event.target.value })}
              />
            </div>

            <div className="theme-editor-row">
              <label className="view-subheading" htmlFor="theme-mode">
                {t("Mode")}
              </label>
              <select
                id="theme-mode"
                className="input"
                value={draft.mode}
                onChange={(event) => patchDraft({ mode: event.target.value as ThemeDefinition["mode"] })}
              >
                <option value="light">{t("Light")}</option>
                <option value="dark">{t("Dark")}</option>
              </select>
            </div>

            <div className="theme-editor-row">
              <span className="view-subheading">{t("Colors")}</span>
              <div className="theme-color-grid">
                {THEME_COLOR_KEYS.map((key) => (
                  <label key={key} className="theme-color-row">
                    <input
                      type="color"
                      className="theme-color-swatch"
                      value={toColorInputHex(draft.colors[key])}
                      onChange={(event) => {
                        const raw = draft.colors[key].trim();
                        const alpha = /^#[0-9a-f]{8}$/i.test(raw) ? raw.slice(7) : "";
                        patchColor(key, `${event.target.value}${alpha}`);
                      }}
                      aria-label={t(COLOR_LABELS[key])}
                    />
                    <span className="theme-color-label">
                      {t(COLOR_LABELS[key])}
                      <input
                        type="text"
                        className="input theme-color-hex"
                        value={draft.colors[key]}
                        onChange={(event) => patchColor(key, event.target.value)}
                      />
                    </span>
                  </label>
                ))}
              </div>
            </div>

            <div className="theme-editor-row">
              <span className="view-subheading">{t("Corner radius")}</span>
              <div className="theme-radius-row">
                {(["radiusSm", "radiusMd", "radiusLg"] as const).map((key) => (
                  <label key={key} className="theme-radius-item">
                    <span>
                      {key === "radiusSm" ? t("Small") : key === "radiusMd" ? t("Medium") : t("Large")}
                    </span>
                    <input
                      type="range"
                      min={0}
                      max={24}
                      value={draft[key]}
                      onChange={(event) => patchDraft({ [key]: Number(event.target.value) } as Partial<ThemeDefinition>)}
                    />
                    <span className="theme-radius-value">{draft[key]}px</span>
                  </label>
                ))}
              </div>
            </div>

            <div className="theme-editor-actions">
              <button className="btn btn-secondary" onClick={previewLive} title={t("Apply without saving")}>
                {t("Preview live")}
              </button>
              <button className="btn btn-secondary" onClick={exportTheme} title={t("Download as a .json file")}>
                <Download size={14} /> {t("Export")}
              </button>
              <button className="btn btn-primary" onClick={saveAndApply}>
                <Save size={14} /> {t("Save & apply")}
              </button>
              {dirty && <span className="theme-dirty-note">{t("Unsaved changes")}</span>}
            </div>
          </div>

          {/* ---- Saved themes gallery ---- */}
          <div className="card theme-editor-card">
            <span className="view-subheading">{t("Saved themes")}</span>
            <div className="theme-gallery">
              {gallery.map((candidate) => (
                <div key={candidate.id} className="theme-gallery-item">
                  <PreviewCard colors={candidate.colors} />
                  <div className="theme-gallery-meta">
                    <span className="theme-gallery-name">
                      {candidate.name}
                      {isDorwyBuiltin(candidate.id) && (
                        <span className="chip">{t("built-in")}</span>
                      )}
                      {candidate.id === theme.id && <Check size={13} aria-label={t("active")} />}
                    </span>
                    <div className="theme-gallery-actions">
                      <button
                        className={candidate.id === theme.id ? "btn btn-secondary" : "btn btn-primary"}
                        onClick={() => {
                          applyTheme(candidate);
                          setDraft(candidate);
                          setDirty(false);
                        }}
                        disabled={candidate.id === theme.id}
                      >
                        {candidate.id === theme.id ? t("Active") : t("Apply")}
                      </button>
                      {!isDorwyBuiltin(candidate.id) && (
                        <button
                          className="icon-btn"
                          aria-label={t("Delete {name}", { name: candidate.name })}
                          onClick={() => {
                            if (window.confirm(t('Delete theme "{name}"?', { name: candidate.name }))) {
                              deleteTheme(candidate.id);
                            }
                          }}
                        >
                          <Trash2 size={14} />
                        </button>
                      )}
                    </div>
                  </div>
                </div>
              ))}
            </div>
          </div>
        </div>

        {/* ---- Right: the sticky live preview ---- */}
        <div className="theme-preview-column">
          <div className="card theme-editor-card">
            <span className="view-subheading">{t("Live preview")}</span>
            <div style={{ width: PREVIEW_WIDTH, maxWidth: "100%" }}>
              <PreviewCard colors={draft.colors} />
            </div>
            <p className="import-form-summary">
              {t(
                'The preview re-renders the app\'s own shapes in your palette. "Preview live" shows it on the real app.',
              )}
            </p>
            {isPackTheme && (
              <p className="import-form-summary">
                {t(
                  'You are editing a packaged theme. Use "Save & apply" to keep your version as a new theme, the original stays intact.',
                )}
              </p>
            )}
          </div>
        </div>
      </div>
    </div>
  );
}
