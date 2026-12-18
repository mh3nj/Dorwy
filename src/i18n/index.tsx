import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useMemo,
  useState,
  type ReactNode,
} from "react";
import { getSetting, setSetting } from "@/lib/tauri";
import { AR } from "./ar";
import { DE } from "./de";
import { FA } from "./fa";
import { JA } from "./ja";
import { KO } from "./ko";
import { ZH } from "./zh";

export type Language = "en" | "fa" | "de" | "ko" | "zh" | "ja" | "ar";
export type Direction = "ltr" | "rtl";

export interface I18nValue {
  language: Language;
  dir: Direction;
  setLanguage: (language: Language) => void;
  /**
   * Looks up `key` in the active language. Keys are English source
   * text, so an untranslated string still renders correctly. `{name}`
   * placeholders are replaced from `vars`.
   */
  t: (key: string, vars?: Record<string, string | number>) => string;
}

export const LANGUAGE_LABELS: Record<Language, string> = {
  en: "English",
  fa: "فارسی",
  de: "Deutsch",
  ko: "한국어",
  zh: "简体中文",
  ja: "日本語",
  ar: "العربية",
};

const RTL_LANGUAGES = new Set<Language>(["fa", "ar"]);

const LOCALE_BY_LANGUAGE: Record<Language, string> = {
  en: "en-US",
  fa: "fa-IR",
  de: "de-DE",
  ko: "ko-KR",
  zh: "zh-CN",
  ja: "ja-JP",
  ar: "ar-SA",
};

const DICTIONARIES: Partial<Record<Language, Record<string, string>>> = {
  fa: FA,
  de: DE,
  ko: KO,
  zh: ZH,
  ja: JA,
  ar: AR,
};

function isValidLanguage(value: string | null | undefined): value is Language {
  return (
    value === "en" ||
    value === "fa" ||
    value === "de" ||
    value === "ko" ||
    value === "zh" ||
    value === "ja" ||
    value === "ar"
  );
}

const I18nContext = createContext<I18nValue | null>(null);

let currentLanguage: Language = "en";

/** For plain modules (formatters, command tables) that cannot use hooks. */
export function setCurrentLanguage(language: Language): void {
  currentLanguage = language;
}

export function tr(key: string, vars?: Record<string, string | number>): string {
  return translate(currentLanguage, key, vars);
}

/** BCP 47 locale for dates and numbers rendered outside React hooks. */
export function currentLocale(): string {
  return LOCALE_BY_LANGUAGE[currentLanguage] ?? "en-US";
}

function interpolate(text: string, vars?: Record<string, string | number>): string {
  if (!vars) return text;
  return text.replace(/\{(\w+)\}/g, (match, name: string) =>
    Object.prototype.hasOwnProperty.call(vars, name) ? String(vars[name]) : match,
  );
}

export function translate(language: Language, key: string, vars?: Record<string, string | number>): string {
  const dict = DICTIONARIES[language];
  const text = dict ? dict[key] ?? key : key;
  return interpolate(text, vars);
}

export function LanguageProvider({ children }: { children: ReactNode }) {
  const [language, setLanguageState] = useState<Language>("en");

  useEffect(() => {
    let cancelled = false;
    getSetting("language").then((stored) => {
      if (cancelled) return;
      if (isValidLanguage(stored)) setLanguageState(stored);
    });
    return () => {
      cancelled = true;
    };
  }, []);

  const dir: Direction = RTL_LANGUAGES.has(language) ? "rtl" : "ltr";
  // Update module-level locale synchronously so formatters (formatNumber, mediaTypeLabel, formatDate)
  // match the active React render immediately when language switches.
  setCurrentLanguage(language);

  useEffect(() => {
    const root = document.documentElement;
    root.lang = language;
    root.dir = dir;
    root.setAttribute("data-language", language);
  }, [language, dir]);

  const setLanguage = useCallback((next: Language) => {
    setCurrentLanguage(next);
    setLanguageState(next);
    void setSetting("language", next);
  }, []);

  const t = useCallback(
    (key: string, vars?: Record<string, string | number>) => translate(language, key, vars),
    [language],
  );

  const value = useMemo<I18nValue>(
    () => ({ language, dir, setLanguage, t }),
    [language, dir, setLanguage, t],
  );

  return <I18nContext.Provider value={value}>{children}</I18nContext.Provider>;
}

export function useI18n(): I18nValue {
  const ctx = useContext(I18nContext);
  if (!ctx) throw new Error("useI18n must be used within a LanguageProvider");
  return ctx;
}
