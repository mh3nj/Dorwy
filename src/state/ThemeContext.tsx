import { createContext, useCallback, useContext, useEffect, useMemo, useState, type ReactNode } from "react";
import { getSetting, setSetting } from "@/lib/tauri";
import {
  applyThemeToDocument,
  BUILTIN_DARK,
  BUILTIN_LIGHT,
  BUILTIN_THEMES,
  clearThemeOverrides,
  isDorwyBuiltin,
  parseThemeJson,
  themeToPlainObject,
  type ThemeDefinition,
  type ThemeMode,
} from "@/state/themeModel";

interface ThemeContextValue {
  /** The theme currently applied to the whole app. */
  theme: ThemeDefinition;
  /** Theme id, for callers that only care about the light/dark toggle. */
  themeId: string;
  mode: ThemeMode;
  /** Saved custom themes (excluding the two built-ins). */
  savedThemes: ThemeDefinition[];
  applyTheme: (theme: ThemeDefinition) => void;
  toggleTheme: () => void;
  /** Persist a custom theme (or update an existing one) and apply it. */
  saveTheme: (theme: ThemeDefinition) => void;
  deleteTheme: (themeId: string) => void;
  /** Parse + apply + persist pasted/imported JSON; returns an error message on failure. */
  importTheme: (jsonText: string) => string | null;
}

const ThemeContext = createContext<ThemeContextValue | null>(null);

/**
 * Theme storage lives in the same `settings` table everything else
 * uses: `theme` holds the active theme id, `saved_themes` holds every
 * custom theme as one JSON document (Part 3: SETTINGS survives
 * updates). Built-ins are constants, not settings.
 */
const SAVED_THEMES_KEY = "saved_themes";

function prefersDark(): ThemeMode {
  return window.matchMedia?.("(prefers-color-scheme: dark)").matches ? "dark" : "light";
}

function parseSavedThemes(raw: string | null): ThemeDefinition[] {
  if (!raw) return [];
  try {
    const parsed = JSON.parse(raw);
    if (!Array.isArray(parsed)) return [];
    const themes: ThemeDefinition[] = [];
    for (const entry of parsed) {
      const result = parseThemeJson(JSON.stringify(entry));
      if (result.ok) themes.push(result.theme);
    }
    return themes;
  } catch {
    return [];
  }
}

export function ThemeProvider({ children }: { children: ReactNode }) {
  const [theme, setTheme] = useState<ThemeDefinition>(() => (prefersDark() === "dark" ? BUILTIN_DARK : BUILTIN_LIGHT));
  const [savedThemes, setSavedThemes] = useState<ThemeDefinition[]>([]);
  const [loaded, setLoaded] = useState(false);

  // On mount, restore the active theme and every saved custom theme.
  useEffect(() => {
    let cancelled = false;
    (async () => {
      const [storedId, storedThemes] = await Promise.all([getSetting("theme"), getSetting(SAVED_THEMES_KEY)]);
      if (cancelled) return;
      const customs = parseSavedThemes(storedThemes ?? null);
      setSavedThemes(customs);
      const pool = [...BUILTIN_THEMES, ...customs];
      const found = pool.find((candidate) => candidate.id === storedId);
      if (found) setTheme(found);
      setLoaded(true);
    })();
    return () => {
      cancelled = true;
    };
  }, []);

  useEffect(() => {
    if (isDorwyBuiltin(theme.id)) {
      // Built-ins must render exactly what tokens.css defines, clear
      // any previous custom theme's inline overrides first.
      clearThemeOverrides();
      document.documentElement.setAttribute("data-theme", theme.mode);
    } else {
      applyThemeToDocument(theme);
    }
    if (loaded) {
      setSetting("theme", theme.id);
    }
  }, [theme, loaded]);

  const applyTheme = useCallback((next: ThemeDefinition) => {
    setTheme(next);
  }, []);

  const toggleTheme = useCallback(() => {
    setTheme((current) => (current.mode === "dark" ? BUILTIN_LIGHT : BUILTIN_DARK));
  }, []);

  const saveTheme = useCallback(
    (next: ThemeDefinition) => {
      setTheme(next);
      setSavedThemes((current) => {
        const withoutDuplicate = current.filter((candidate) => candidate.id !== next.id);
        const merged = [...withoutDuplicate, next].sort((a, b) => a.name.localeCompare(b.name));
        setSetting(SAVED_THEMES_KEY, JSON.stringify(merged.map(themeToPlainObject)));
        return merged;
      });
    },
    [],
  );

  const deleteTheme = useCallback(
    (themeId: string) => {
      setSavedThemes((current) => {
        const merged = current.filter((candidate) => candidate.id !== themeId);
        setSetting(SAVED_THEMES_KEY, JSON.stringify(merged.map(themeToPlainObject)));
        return merged;
      });
      // Deleting the active theme falls back to the mode's built-in.
      setTheme((current) =>
        current.id === themeId ? (current.mode === "dark" ? BUILTIN_DARK : BUILTIN_LIGHT) : current,
      );
    },
    [],
  );

  const importTheme = useCallback((jsonText: string): string | null => {
    const result = parseThemeJson(jsonText);
    if (!result.ok) return result.error;
    const imported = { ...result.theme, id: result.theme.id || `custom-${Date.now()}` };
    saveTheme(imported);
    return null;
  }, [saveTheme]);

  const value = useMemo<ThemeContextValue>(
    () => ({
      theme,
      themeId: theme.id,
      mode: theme.mode,
      savedThemes,
      applyTheme,
      toggleTheme,
      saveTheme,
      deleteTheme,
      importTheme,
    }),
    [theme, savedThemes, applyTheme, toggleTheme, saveTheme, deleteTheme, importTheme],
  );

  return <ThemeContext.Provider value={value}>{children}</ThemeContext.Provider>;
}

export function useTheme(): ThemeContextValue {
  const ctx = useContext(ThemeContext);
  if (!ctx) throw new Error("useTheme must be used within a ThemeProvider");
  return ctx;
}
