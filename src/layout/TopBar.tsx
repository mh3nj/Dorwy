import { Check, ChevronDown, Command, Globe, LayoutGrid, Moon, Search, Sparkles, Sun, X } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { NotificationCenter } from "@/components/NotificationCenter";
import { LANGUAGE_LABELS, useI18n, type Language } from "@/i18n";
import { countSearch, listWorkspaces, searchLibrary, semanticSearch, switchWorkspace } from "@/lib/tauri";
import { useTheme } from "@/state/ThemeContext";
import type { SearchResult, Workspace } from "@/types/media";

const SEARCH_PAGE = 25;

interface TopBarResult extends SearchResult {
  semantic_score?: number;
}

interface TopBarProps {
  title: string;
  onSelectMedia: (mediaId: number) => void;
}

/**
 * LIVE search (Part 4: SEARCH): supports instant FTS5 exact/prefix matching
 * and offline Semantic Search (fuzzy trigrams, TF-IDF cosine, cross-field tokens).
 * Also houses quick switchers for Workspaces, Languages, Command Palette,
 * Notifications, and Theme.
 */
export function TopBar({ title, onSelectMedia }: TopBarProps) {
  const { theme, toggleTheme } = useTheme();
  const { language, setLanguage, t } = useI18n();
  const [query, setQuery] = useState("");
  const [searchMode, setSearchMode] = useState<"fts" | "semantic">("fts");
  const [results, setResults] = useState<TopBarResult[]>([]);
  const [totalCount, setTotalCount] = useState(0);
  const [open, setOpen] = useState(false);
  const [searching, setSearching] = useState(false);
  const [langMenuOpen, setLangMenuOpen] = useState(false);
  const [wsMenuOpen, setWsMenuOpen] = useState(false);
  const [workspaces, setWorkspaces] = useState<Workspace[]>([]);
  const [activeResultIndex, setActiveResultIndex] = useState(-1);
  const requestSeq = useRef(0);
  const inputRef = useRef<HTMLInputElement>(null);
  const containerRef = useRef<HTMLDivElement>(null);
  const langMenuRef = useRef<HTMLDivElement>(null);
  const wsMenuRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    const seq = ++requestSeq.current;
    const trimmed = query.trim();

    if (!trimmed) {
      setResults([]);
      setTotalCount(0);
      setSearching(false);
      setActiveResultIndex(-1);
      return;
    }

    setSearching(true);
    (async () => {
      if (searchMode === "semantic") {
        const found = await semanticSearch(trimmed, SEARCH_PAGE, 0);
        if (seq !== requestSeq.current) return;
        const list = found ?? [];
        setResults(list);
        setTotalCount(list.length);
        setActiveResultIndex(list.length > 0 ? 0 : -1);
        setSearching(false);
      } else {
        const [found, total] = await Promise.all([searchLibrary(trimmed, SEARCH_PAGE, 0), countSearch(trimmed)]);
        if (seq !== requestSeq.current) return;
        const list = found ?? [];
        setResults(list);
        setTotalCount(total ?? 0);
        setActiveResultIndex(list.length > 0 ? 0 : -1);
        setSearching(false);
      }
    })();
  }, [query, searchMode]);

  useEffect(() => {
    function handleClickOutside(event: MouseEvent) {
      const target = event.target as Node;
      if (containerRef.current && !containerRef.current.contains(target)) {
        setOpen(false);
      }
      if (langMenuRef.current && !langMenuRef.current.contains(target)) {
        setLangMenuOpen(false);
      }
      if (wsMenuRef.current && !wsMenuRef.current.contains(target)) {
        setWsMenuOpen(false);
      }
    }
    document.addEventListener("mousedown", handleClickOutside);
    return () => document.removeEventListener("mousedown", handleClickOutside);
  }, []);

  useEffect(() => {
    function handleFocusSearch() {
      inputRef.current?.focus();
      inputRef.current?.select();
      setOpen(true);
    }
    function handleToggleWorkspaces() {
      setWsMenuOpen((prev) => {
        const next = !prev;
        if (next) {
          void listWorkspaces().then((list) => setWorkspaces(list ?? []));
        }
        return next;
      });
      setLangMenuOpen(false);
    }
    function handleKeyDown(event: KeyboardEvent) {
      if (event.key === "Escape") {
        setLangMenuOpen(false);
        setWsMenuOpen(false);
        setOpen(false);
      }
    }
    window.addEventListener("dorwy:focus-search", handleFocusSearch);
    window.addEventListener("dorwy:toggle-workspaces", handleToggleWorkspaces);
    window.addEventListener("keydown", handleKeyDown);
    return () => {
      window.removeEventListener("dorwy:focus-search", handleFocusSearch);
      window.removeEventListener("dorwy:toggle-workspaces", handleToggleWorkspaces);
      window.removeEventListener("keydown", handleKeyDown);
    };
  }, []);

  async function showMore() {
    const trimmed = query.trim();
    if (!trimmed) return;
    const found =
      searchMode === "semantic"
        ? await semanticSearch(trimmed, SEARCH_PAGE, results.length)
        : await searchLibrary(trimmed, SEARCH_PAGE, results.length);
    if (found && found.length > 0) {
      setResults((current) => [...current, ...found]);
    }
  }

  async function toggleWorkspaceMenu() {
    const next = !wsMenuOpen;
    setWsMenuOpen(next);
    setLangMenuOpen(false);
    if (next) {
      const list = await listWorkspaces();
      setWorkspaces(list ?? []);
    }
  }

  async function handleSwitchWorkspace(workspaceId: number) {
    await switchWorkspace(workspaceId);
    setWsMenuOpen(false);
    window.dispatchEvent(new Event("dorwy:workspace-switched"));
  }

  const hasMore = totalCount > results.length;

  return (
    <header className="topbar">
      <h1 className="topbar-title">{title}</h1>

      <div className="topbar-search-wrap" ref={containerRef}>
        <div className="topbar-search">
          <Search size={15} className="topbar-search-icon" />
          <input
            ref={inputRef}
            className="topbar-search-input"
            type="text"
            placeholder={
              searchMode === "semantic"
                ? t("Semantic search by concept, mood, or typo…")
                : t("Search everything, live as you type…")
            }
            value={query}
            onChange={(event) => {
              setQuery(event.target.value);
              setOpen(true);
            }}
            onFocus={() => setOpen(true)}
            onKeyDown={(event) => {
              if (!open || results.length === 0) return;
              if (event.key === "ArrowDown") {
                event.preventDefault();
                setActiveResultIndex((idx) => Math.min(results.length - 1, idx + 1));
              } else if (event.key === "ArrowUp") {
                event.preventDefault();
                setActiveResultIndex((idx) => Math.max(0, idx - 1));
              } else if (event.key === "Enter" && activeResultIndex >= 0 && results[activeResultIndex]) {
                event.preventDefault();
                onSelectMedia(results[activeResultIndex].media_id);
                setOpen(false);
              }
            }}
          />
          {query && (
            <button
              className="icon-btn topbar-search-clear"
              aria-label={t("Clear search")}
              onClick={() => {
                setQuery("");
                setResults([]);
                setTotalCount(0);
                setActiveResultIndex(-1);
                inputRef.current?.focus();
              }}
            >
              <X size={14} />
            </button>
          )}

          {open && query.trim() && (
            <ul className="topbar-search-results" role="listbox">
              {results.length === 0 && !searching && (
                <li className="topbar-search-empty">
                  <span>{t("No matches for “{query}”", { query: query.trim() })}</span>
                  <span className="topbar-search-empty-hint">
                    {t("Titles, notes, quotes, people, tags, anything in your library.")}
                  </span>
                </li>
              )}
              {results.map((result, idx) => (
                <li key={`${result.media_id}-${result.matched_on}-${result.rank}`}>
                  <button
                    className={idx === activeResultIndex ? "is-active" : undefined}
                    onMouseEnter={() => setActiveResultIndex(idx)}
                    onClick={() => {
                      onSelectMedia(result.media_id);
                      setOpen(false);
                    }}
                  >
                    <span className="topbar-search-result-title">{result.title}</span>
                    <span className="topbar-search-result-meta">
                      {typeof result.semantic_score === "number" && (
                        <span className="topbar-search-score">
                          {Math.round(Math.min(1, Math.max(0, result.semantic_score)) * 100)}%
                        </span>
                      )}
                      <span className="topbar-search-result-match">{result.matched_on}</span>
                    </span>
                  </button>
                </li>
              ))}
              {results.length > 0 && (hasMore || totalCount > results.length) && (
                <li className="topbar-search-more">
                  <button onClick={showMore}>
                    <ChevronDown size={13} />{" "}
                    {t("Show more ({remaining} remaining)", { remaining: totalCount - results.length })}
                  </button>
                </li>
              )}
              {results.length > 0 && !hasMore && totalCount > SEARCH_PAGE - 1 && (
                <li className="topbar-search-more">
                  <span className="topbar-search-empty-hint">
                    {t("That's every match ({count})", { count: totalCount })}
                  </span>
                </li>
              )}
            </ul>
          )}
        </div>

        <div className="topbar-search-mode-toggle" role="group" aria-label={t("Search mode")}>
          <button
            type="button"
            className="topbar-search-mode-btn"
            data-active={searchMode === "fts"}
            onClick={() => setSearchMode("fts")}
            title={t("Fast exact & prefix index search")}
          >
            {t("FTS5")}
          </button>
          <button
            type="button"
            className="topbar-search-mode-btn"
            data-active={searchMode === "semantic"}
            onClick={() => setSearchMode("semantic")}
            title={t("Fuzzy & concept similarity search on-device")}
          >
            <Sparkles size={12} />
            {t("Semantic")}
          </button>
        </div>
      </div>

      <div className="topbar-actions">
        <button
          className="icon-btn"
          aria-label={t("Open command palette")}
          title={t("Command palette (Ctrl+K)")}
          onClick={() => window.dispatchEvent(new Event("dorwy:open-command-palette"))}
        >
          <Command size={16} />
        </button>

        <div className="topbar-menu" ref={wsMenuRef}>
          <button
            className="icon-btn"
            aria-label={t("Workspaces")}
            title={t("Switch workspace")}
            aria-expanded={wsMenuOpen}
            onClick={toggleWorkspaceMenu}
          >
            <LayoutGrid size={16} />
          </button>
          {wsMenuOpen && (
            <div className="topbar-menu-panel" role="menu">
              {workspaces.length === 0 ? (
                <div className="topbar-search-empty-hint" style={{ padding: "8px 10px" }}>
                  {t("No saved workspaces yet.")}
                </div>
              ) : (
                workspaces.map((ws) => (
                  <button
                    key={ws.id}
                    className="topbar-menu-item"
                    role="menuitem"
                    onClick={() => handleSwitchWorkspace(ws.id)}
                  >
                    <span>{ws.name}</span>
                    <span className="muted" style={{ fontSize: "var(--text-xs)" }}>
                      {ws.thumbnail_size}
                    </span>
                  </button>
                ))
              )}
            </div>
          )}
        </div>

        <div className="topbar-menu" ref={langMenuRef}>
          <button
            className="topbar-menu-trigger"
            aria-label={t("Language")}
            title={t("Switch language")}
            aria-expanded={langMenuOpen}
            onClick={() => {
              setLangMenuOpen((v) => !v);
              setWsMenuOpen(false);
            }}
          >
            <Globe size={15} />
            <span className="mono">{language.toUpperCase()}</span>
          </button>
          {langMenuOpen && (
            <div className="topbar-menu-panel" role="menu">
              {(Object.keys(LANGUAGE_LABELS) as Language[]).map((code) => (
                <button
                  key={code}
                  className="topbar-menu-item"
                  data-active={language === code}
                  role="menuitemradio"
                  aria-checked={language === code}
                  onClick={() => {
                    setLanguage(code);
                    setLangMenuOpen(false);
                  }}
                >
                  <span>{LANGUAGE_LABELS[code]}</span>
                  {language === code && <Check size={13} />}
                </button>
              ))}
            </div>
          )}
        </div>

        <NotificationCenter onSelectMedia={onSelectMedia} />
        <button
          className="icon-btn"
          aria-label={theme.mode === "dark" ? t("Switch to light theme") : t("Switch to dark theme")}
          onClick={toggleTheme}
        >
          {theme.mode === "dark" ? <Sun size={17} /> : <Moon size={17} />}
        </button>
      </div>
    </header>
  );
}
