import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";

/**
 * Converts the mh3nj VS Code color themes into Dorwy theme definitions.
 *
 * VS Code exposes a large `colors` map. Dorwy only needs the sixteen
 * surface/text/accent tokens, so each one is picked from the most
 * specific VS Code key first and falls back to a broader one. Anything
 * missing falls back to Dorwy's built-in palette for that mode.
 */

const here = path.dirname(fileURLToPath(import.meta.url));
const root = path.resolve(here, "..");
const sourceDir = process.env.MH3NJ_THEMES_DIR || "D:/vsc/theme/mh3nj-themes";
const outFile = path.resolve(root, "src/themes/vscodeThemes.ts");

const DARK_FALLBACK = {
  accent: "#3b82f6",
  accentStrong: "#60a5fa",
  accentContrast: "#ffffff",
  bg: "#0f172a",
  bgSidebar: "#10192c",
  bgElevated: "#182339",
  bgHover: "#1c2942",
  border: "#1e293b",
  borderStrong: "#2a3b56",
  textPrimary: "#e2e8f0",
  textSecondary: "#94a3b8",
  textTertiary: "#64748b",
  success: "#22c55e",
  warning: "#f59e0b",
  danger: "#f87171",
  favorite: "#fb7185",
};

const LIGHT_FALLBACK = {
  accent: "#2563eb",
  accentStrong: "#1d4ed8",
  accentContrast: "#ffffff",
  bg: "#ffffff",
  bgSidebar: "#f8fafc",
  bgElevated: "#f1f5f9",
  bgHover: "#eef2f7",
  border: "#e5e7eb",
  borderStrong: "#d7dbe1",
  textPrimary: "#0f172a",
  textSecondary: "#64748b",
  textTertiary: "#94a3b8",
  success: "#16a34a",
  warning: "#d97706",
  danger: "#dc2626",
  favorite: "#e11d48",
};

const HEX = /^#(?:[0-9a-f]{6}|[0-9a-f]{8})$/i;

function pick(colors, keys, fallback) {
  for (const key of keys) {
    const value = colors[key];
    if (typeof value === "string" && HEX.test(value.trim())) return value.trim();
  }
  return fallback;
}

function solid(value) {
  // Accent colors are used on solid buttons; drop the alpha channel.
  return value.length === 9 ? value.slice(0, 7) : value;
}

function displayName(file) {
  return path
    .basename(file, ".json")
    .split(/[-_]/)
    .filter(Boolean)
    .map((part) => part.charAt(0).toUpperCase() + part.slice(1))
    .join(" ");
}

const files = fs
  .readdirSync(sourceDir)
  .filter((file) => /-(dark|light)\.json$/i.test(file))
  .sort();

if (files.length === 0) {
  console.error(`No theme JSON files found in ${sourceDir}`);
  process.exit(1);
}

const themes = files.map((file) => {
  const raw = JSON.parse(fs.readFileSync(path.join(sourceDir, file), "utf8"));
  const name = typeof raw.name === "string" && raw.name.trim() ? raw.name.trim() : displayName(file);
  const mode = raw.type === "light" ? "light" : "dark";
  const c = raw.colors ?? {};
  const fallback = mode === "dark" ? DARK_FALLBACK : LIGHT_FALLBACK;
  const slug = path.basename(file, ".json").toLowerCase();

  const accent = solid(pick(c, ["activityBarBadge.background", "button.background", "badge.background", "focusBorder"], fallback.accent));
  const accentStrong = solid(pick(c, ["button.hoverBackground", "activityBar.activeBorder", "focusBorder"], accent));

  return {
    id: `mh3nj-${slug}`,
    name,
    mode,
    colors: {
      accent,
      accentStrong,
      accentContrast: pick(c, ["activityBarBadge.foreground", "button.foreground"], fallback.accentContrast),
      bg: pick(c, ["editor.background", "window.background"], fallback.bg),
      bgSidebar: pick(c, ["sideBar.background", "activityBar.background", "editor.background"], fallback.bgSidebar),
      bgElevated: pick(
        c,
        ["editorWidget.background", "panel.background", "editorGroupHeader.tabsBackground", "breadcrumb.background"],
        fallback.bgElevated,
      ),
      bgHover: pick(
        c,
        ["list.hoverBackground", "button.secondaryHoverBackground", "editor.lineHighlightBackground", "menu.selectionBackground"],
        fallback.bgHover,
      ),
      border: pick(
        c,
        ["panel.border", "sideBar.border", "editorGroup.border", "input.border", "activityBar.border"],
        fallback.border,
      ),
      borderStrong: pick(c, ["focusBorder", "inputOption.activeBorder", "button.border", "contrastBorder"], fallback.borderStrong),
      textPrimary: pick(c, ["editor.foreground", "foreground", "sideBar.foreground"], fallback.textPrimary),
      textSecondary: pick(c, ["descriptionForeground", "sideBarSectionHeader.foreground", "tab.inactiveForeground"], fallback.textSecondary),
      textTertiary: pick(c, ["disabledForeground", "tab.inactiveForeground", "editorLineNumber.foreground"], fallback.textTertiary),
      success: pick(c, ["gitDecoration.addedResourceForeground", "charts.green", "testing.iconPassed"], fallback.success),
      warning: pick(c, ["list.warningForeground", "charts.yellow", "editorWarning.foreground"], fallback.warning),
      danger: pick(c, ["errorForeground", "charts.red", "editorError.foreground"], fallback.danger),
      favorite: pick(c, ["charts.pink", "charts.purple", "charts.red"], fallback.favorite),
    },
    fontFamily: '-apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, "Helvetica Neue", Arial, sans-serif',
    monoFamily: 'ui-monospace, "SF Mono", "Cascadia Code", "Roboto Mono", Consolas, monospace',
    radiusSm: 6,
    radiusMd: 8,
    radiusLg: 12,
    transitionFast: "120ms ease",
    transitionBase: "180ms ease",
  };
});

const header = `/**
 * Generated from the mh3nj VS Code theme pack by
 * scripts/build_vscode_themes.mjs. Do not edit by hand: re-run the
 * script after updating the source pack.
 */
import type { ThemeDefinition } from "@/state/themeModel";

export const VSCODE_THEMES: ThemeDefinition[] = `;

fs.writeFileSync(outFile, `${header}${JSON.stringify(themes, null, 2)};\n`, "utf8");
console.log(`Wrote ${themes.length} themes to ${outFile}`);
