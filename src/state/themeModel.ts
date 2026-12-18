/**
 * The custom theme engine's data model (Part 3: THEMES, extended).
 *
 * A theme is plain JSON: colors, fonts, radius, shadows, motion, * everything `tokens.css` exposes as CSS custom properties. Dorwy's
 * two built-in themes are expressed in exactly the same shape as a
 * user-created one, so "apply a theme" never has two code paths.
 */

import { VSCODE_THEMES } from "@/themes/vscodeThemes";

export type ThemeMode = "light" | "dark";

export interface ThemeColors {
  accent: string;
  accentStrong: string;
  accentContrast: string;
  bg: string;
  bgSidebar: string;
  bgElevated: string;
  bgHover: string;
  border: string;
  borderStrong: string;
  textPrimary: string;
  textSecondary: string;
  textTertiary: string;
  success: string;
  warning: string;
  danger: string;
  favorite: string;
}

export interface ThemeDefinition {
  id: string;
  name: string;
  mode: ThemeMode;
  colors: ThemeColors;
  fontFamily: string;
  monoFamily: string;
  radiusSm: number;
  radiusMd: number;
  radiusLg: number;
  transitionFast: string;
  transitionBase: string;
}

const COLOR_KEYS: (keyof ThemeColors)[] = [
  "accent",
  "accentStrong",
  "accentContrast",
  "bg",
  "bgSidebar",
  "bgElevated",
  "bgHover",
  "border",
  "borderStrong",
  "textPrimary",
  "textSecondary",
  "textTertiary",
  "success",
  "warning",
  "danger",
  "favorite",
];

export function themeToPlainObject(theme: ThemeDefinition): Record<string, unknown> {
  return {
    id: theme.id,
    name: theme.name,
    mode: theme.mode,
    colors: { ...theme.colors },
    fontFamily: theme.fontFamily,
    monoFamily: theme.monoFamily,
    radiusSm: theme.radiusSm,
    radiusMd: theme.radiusMd,
    radiusLg: theme.radiusLg,
    transitionFast: theme.transitionFast,
    transitionBase: theme.transitionBase,
  };
}

/** Parse arbitrary JSON text into a ThemeDefinition, or fail with a readable reason. */
export function parseThemeJson(text: string): { ok: true; theme: ThemeDefinition } | { ok: false; error: string } {
  let raw: unknown;
  try {
    raw = JSON.parse(text);
  } catch (exc) {
    return { ok: false, error: `Not valid JSON: ${(exc as Error).message}` };
  }
  if (typeof raw !== "object" || raw === null) return { ok: false, error: "Theme must be a JSON object." };
  const obj = raw as Record<string, unknown>;

  const name = typeof obj.name === "string" && obj.name.trim() ? obj.name.trim() : "Imported theme";
  const mode = obj.mode === "dark" ? "dark" : "light";
  const colorsRaw = (typeof obj.colors === "object" && obj.colors !== null ? obj.colors : {}) as Record<
    string,
    unknown
  >;    const colors = {} as ThemeColors;
    for (const key of COLOR_KEYS) {
      const value = colorsRaw[key];
      if (typeof value === "string" && value.trim()) colors[key] = value.trim();
      else {
        // Any color the file omitted falls back to the mode's palette.
        colors[key] = FALLBACKS[mode].colors[key];
      }
    }

  const num = (value: unknown, fallback: number) =>
    typeof value === "number" && Number.isFinite(value) && value >= 0 ? value : fallback;

  const theme: ThemeDefinition = {
    id: typeof obj.id === "string" && obj.id.trim() ? obj.id.trim() : `custom-${Date.now()}`,
    name,
    mode,
    colors,
    fontFamily:
      typeof obj.fontFamily === "string" && obj.fontFamily.trim()
        ? obj.fontFamily
        : FALLBACKS[mode].fontFamily,
    monoFamily:
      typeof obj.monoFamily === "string" && obj.monoFamily.trim() ? obj.monoFamily : FALLBACKS[mode].monoFamily,
    radiusSm: num(obj.radiusSm, 6),
    radiusMd: num(obj.radiusMd, 8),
    radiusLg: num(obj.radiusLg, 12),
    transitionFast: typeof obj.transitionFast === "string" ? obj.transitionFast : "120ms ease",
    transitionBase: typeof obj.transitionBase === "string" ? obj.transitionBase : "180ms ease",
  };

  // Any color the file omitted falls back to the mode's built-in
  // palette, so a partial theme still renders a coherent UI.
  return { ok: true, theme };
}

/** Every color key, for the editor's swatch rows. */
export const THEME_COLOR_KEYS = COLOR_KEYS;

export const COLOR_LABELS: Record<keyof ThemeColors, string> = {
  accent: "Accent",
  accentStrong: "Accent (strong)",
  accentContrast: "On accent",
  bg: "Background",
  bgSidebar: "Sidebar background",
  bgElevated: "Elevated surface",
  bgHover: "Hover surface",
  border: "Border",
  borderStrong: "Border (strong)",
  textPrimary: "Text (primary)",
  textSecondary: "Text (secondary)",
  textTertiary: "Text (tertiary)",
  success: "Success",
  warning: "Warning",
  danger: "Danger",
  favorite: "Favorite",
};

export const BUILTIN_LIGHT: ThemeDefinition = {
  id: "dorwy-light",
  name: "Dorwy Light",
  mode: "light",
  colors: {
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
  },
  fontFamily:
    '"Plus Jakarta Sans", -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, "Helvetica Neue", Arial, sans-serif',
  monoFamily: '"JetBrains Mono", ui-monospace, "SF Mono", "Cascadia Code", "Roboto Mono", Consolas, monospace',
  radiusSm: 6,
  radiusMd: 8,
  radiusLg: 12,
  transitionFast: "120ms ease",
  transitionBase: "180ms ease",
};

export const BUILTIN_DARK: ThemeDefinition = {
  id: "dorwy-dark",
  name: "Dorwy Dark",
  mode: "dark",
  colors: {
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
  },
  fontFamily: BUILTIN_LIGHT.fontFamily,
  monoFamily: BUILTIN_LIGHT.monoFamily,
  radiusSm: 6,
  radiusMd: 8,
  radiusLg: 12,
  transitionFast: "120ms ease",
  transitionBase: "180ms ease",
};

const FALLBACKS: Record<ThemeMode, ThemeDefinition> = {
  light: BUILTIN_LIGHT,
  dark: BUILTIN_DARK,
};

/** Themes shipped with the app: the two Dorwy marks plus the mh3nj pack. */
export const THEME_PACKS: { id: string; label: string; themes: ThemeDefinition[] }[] = [
  { id: "dorwy", label: "Dorwy", themes: [BUILTIN_LIGHT, BUILTIN_DARK] },
  { id: "mh3nj", label: "Mh3nj Themes", themes: VSCODE_THEMES },
];

export const BUILTIN_THEMES: ThemeDefinition[] = THEME_PACKS.flatMap((pack) => pack.themes);

/** Dorwy's own two themes render from tokens.css; everything else applies inline. */
export function isDorwyBuiltin(themeId: string): boolean {
  return themeId === BUILTIN_LIGHT.id || themeId === BUILTIN_DARK.id;
}


/** A starter palette for "New theme", a neutral slate + green accent. */
export const NEW_THEME_TEMPLATE: ThemeDefinition = {
  ...BUILTIN_LIGHT,
  id: `custom-${Date.now()}`,
  name: "My theme",
  colors: {
    ...BUILTIN_LIGHT.colors,
    accent: "#10b981",
    accentStrong: "#059669",
  },
};

function parseHexRgb(color: string): [number, number, number] | null {
  const clean = color.trim();
  const match = /^#([0-9a-f]{3}|[0-9a-f]{6})$/i.exec(clean);
  if (!match) return null;
  let hex = match[1];
  if (hex.length === 3) {
    hex = hex
      .split("")
      .map((ch) => ch + ch)
      .join("");
  }
  return [parseInt(hex.slice(0, 2), 16), parseInt(hex.slice(2, 4), 16), parseInt(hex.slice(4, 6), 16)];
}

function relativeLuminance(rgb: [number, number, number]): number {
  const linear = rgb.map((v) => {
    const s = v / 255;
    return s <= 0.03928 ? s / 12.92 : Math.pow((s + 0.055) / 1.055, 2.4);
  });
  return 0.2126 * linear[0] + 0.7152 * linear[1] + 0.0722 * linear[2];
}

function contrastRatio(a: [number, number, number], b: [number, number, number]): number {
  const la = relativeLuminance(a);
  const lb = relativeLuminance(b);
  const lighter = Math.max(la, lb);
  const darker = Math.min(la, lb);
  return (lighter + 0.05) / (darker + 0.05);
}

function pickReadableOnAccent(accent: string, preferred: string): string {
  const bg = parseHexRgb(accent);
  if (!bg) return preferred || "#ffffff";
  const pref = parseHexRgb(preferred);
  if (pref && contrastRatio(bg, pref) >= 4.5) return preferred;
  const dark: [number, number, number] = [15, 23, 42];
  const light: [number, number, number] = [255, 255, 255];
  return contrastRatio(bg, dark) >= contrastRatio(bg, light) ? "#0f172a" : "#ffffff";
}

/** Apply a ThemeDefinition to the document: sets data-theme mode and every token variable. */
export function applyThemeToDocument(theme: ThemeDefinition): void {
  const root = document.documentElement;
  root.setAttribute("data-theme", theme.mode);
  const style = root.style;
  const onAccent = pickReadableOnAccent(theme.colors.accent, theme.colors.accentContrast);
  style.setProperty("--color-accent", theme.colors.accent);
  style.setProperty("--color-accent-strong", theme.colors.accentStrong);
  style.setProperty(
    "--color-accent-soft",
    `color-mix(in srgb, ${theme.colors.accent} ${theme.mode === "dark" ? "18%" : "12%"}, transparent)`,
  );
  style.setProperty("--color-accent-contrast", onAccent);
  style.setProperty("--color-text-on-accent", onAccent);
  style.setProperty("--color-bg", theme.colors.bg);
  style.setProperty("--color-bg-sidebar", theme.colors.bgSidebar);
  style.setProperty("--color-bg-elevated", theme.colors.bgElevated);
  style.setProperty("--color-bg-hover", theme.colors.bgHover);
  style.setProperty("--color-border", theme.colors.border);
  style.setProperty("--color-border-strong", theme.colors.borderStrong);
  style.setProperty("--color-text-primary", theme.colors.textPrimary);
  style.setProperty("--color-text-secondary", theme.colors.textSecondary);
  style.setProperty("--color-text-tertiary", theme.colors.textTertiary);
  style.setProperty("--color-success", theme.colors.success);
  style.setProperty("--color-warning", theme.colors.warning);
  style.setProperty("--color-danger", theme.colors.danger);
  style.setProperty("--color-favorite", theme.colors.favorite);
  style.setProperty("--font-ui", theme.fontFamily);
  style.setProperty("--font-mono", theme.monoFamily);
  style.setProperty("--radius-sm", `${theme.radiusSm}px`);
  style.setProperty("--radius-md", `${theme.radiusMd}px`);
  style.setProperty("--radius-lg", `${theme.radiusLg}px`);
  if (theme.transitionFast !== "120ms ease") {
    style.setProperty("--transition-fast", theme.transitionFast);
  } else {
    style.removeProperty("--transition-fast");
  }
  if (theme.transitionBase !== "180ms ease") {
    style.setProperty("--transition-base", theme.transitionBase);
  } else {
    style.removeProperty("--transition-base");
  }
}

/** Clear every inline override, back to whatever tokens.css defines for the mode. */
export function clearThemeOverrides(): void {
  const keys = [
    "--color-accent",
    "--color-accent-strong",
    "--color-accent-soft",
    "--color-accent-contrast",
    "--color-text-on-accent",
    "--color-bg",
    "--color-bg-sidebar",
    "--color-bg-elevated",
    "--color-bg-hover",
    "--color-border",
    "--color-border-strong",
    "--color-text-primary",
    "--color-text-secondary",
    "--color-text-tertiary",
    "--color-success",
    "--color-warning",
    "--color-danger",
    "--color-favorite",
    "--font-ui",
    "--font-mono",
    "--radius-sm",
    "--radius-md",
    "--radius-lg",
    "--transition-fast",
    "--transition-base",
  ];
  const style = document.documentElement.style;
  for (const key of keys) style.removeProperty(key);
}
