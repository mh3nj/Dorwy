import { lazy, Suspense, useCallback, useEffect, useState } from "react";
import { AppShell } from "@/layout/AppShell";
import { HomeView } from "@/views/HomeView";
import { LibraryView } from "@/views/LibraryView";
import { CommandPalette } from "@/components/CommandPalette";
import { LanguageProvider, useI18n } from "@/i18n";
import { ThemeProvider, useTheme } from "@/state/ThemeContext";
import { getSetting, initLibrary, setSetting } from "@/lib/tauri";
import type { MediaType } from "@/types/media";

const MediaDetailView = lazy(() =>
  import("@/views/MediaDetailView").then((m) => ({ default: m.MediaDetailView })),
);
const CollectionsView = lazy(() =>
  import("@/views/CollectionsView").then((m) => ({ default: m.CollectionsView })),
);
const TagsView = lazy(() => import("@/views/TagsView").then((m) => ({ default: m.TagsView })));
const BookmarksView = lazy(() => import("@/views/BookmarksView").then((m) => ({ default: m.BookmarksView })));
const HistoryView = lazy(() => import("@/views/HistoryView").then((m) => ({ default: m.HistoryView })));
const StatisticsView = lazy(() => import("@/views/StatisticsView").then((m) => ({ default: m.StatisticsView })));
const SettingsView = lazy(() => import("@/views/SettingsView").then((m) => ({ default: m.SettingsView })));
const AutomationView = lazy(() => import("@/views/AutomationView").then((m) => ({ default: m.AutomationView })));
const HealthView = lazy(() => import("@/views/HealthView").then((m) => ({ default: m.HealthView })));
const JobsView = lazy(() => import("@/views/JobsView").then((m) => ({ default: m.JobsView })));
const DiagnosticsView = lazy(() => import("@/views/DiagnosticsView").then((m) => ({ default: m.DiagnosticsView })));
const PluginsView = lazy(() => import("@/views/PluginsView").then((m) => ({ default: m.PluginsView })));
const RankingsView = lazy(() => import("@/views/RankingsView").then((m) => ({ default: m.RankingsView })));
const ThemesView = lazy(() => import("@/views/ThemesView").then((m) => ({ default: m.ThemesView })));
const TrashView = lazy(() => import("@/views/TrashView").then((m) => ({ default: m.TrashView })));
const GraphView = lazy(() => import("@/views/GraphView").then((m) => ({ default: m.GraphView })));
const AboutView = lazy(() => import("@/views/AboutView").then((m) => ({ default: m.AboutView })));

interface SectionConfig {
  title: string;
  mediaType?: MediaType;
  favoriteOnly?: boolean;
  pinnedOnly?: boolean;
}

/** Sidebar keys that map straight onto a filtered `LibraryView` (Part 4: LEFT SIDEBAR). */
const SECTIONS: Record<string, SectionConfig> = {
  movies: { title: "Movies", mediaType: "movie" },
  series: { title: "Series", mediaType: "tv_series" },
  anime: { title: "Anime", mediaType: "anime" },
  animation: { title: "Animation", mediaType: "animation" },
  documentaries: { title: "Documentaries", mediaType: "documentary" },
  courses: { title: "Courses", mediaType: "course" },
  music: { title: "Music", mediaType: "music" },
  audiobooks: { title: "Audiobooks", mediaType: "audiobook" },
  podcasts: { title: "Podcasts", mediaType: "podcast" },
  pinned: { title: "Pinned", pinnedOnly: true },
  favorites: { title: "Favorites", favoriteOnly: true },
};

/** Sidebar keys that render their own dedicated view component (not a filtered LibraryView). */
const FIXED_VIEW_TITLES: Record<string, string> = {
  collections: "Collections",
  tags: "Tags",
  bookmarks: "Bookmarks",
  trash: "Trash",
  history: "History",
  statistics: "Statistics",
  settings: "Settings",
  automation: "Automation",
  jobs: "Jobs",
  health: "Health",
  plugins: "Plugins",
  diagnostics: "Diagnostics",
  themes: "Themes",
  rankings: "Rankings",
  graph: "Knowledge Graph",
  about: "About Dorwy",
};

function ViewFallback() {
  return (
    <div className="view-suspense-fallback" aria-busy="true">
      <div className="skeleton-line skeleton-line-lg" />
      <div className="skeleton-line skeleton-line-md" />
    </div>
  );
}

function AppContent() {
  const { toggleTheme } = useTheme();
  const { t } = useI18n();
  const [activeKey, setActiveKey] = useState("home");
  const [selectedMediaId, setSelectedMediaId] = useState<number | null>(null);
  const [selectedCollectionId, setSelectedCollectionId] = useState<number | null>(null);
  const [selectedTagName, setSelectedTagName] = useState<string | null>(null);
  const [rankingInit, setRankingInit] = useState<{
    section?: string;
    favoriteOnly?: boolean;
    pinnedOnly?: boolean;
  } | null>(null);
  const [sidebarCollapsed, setSidebarCollapsed] = useState(false);
  const [backendError, setBackendError] = useState<string | null>(null);

  useEffect(() => {
    initLibrary().then((result) => {
      if (!result) {
        setBackendError("Couldn't reach the Dorwy backend (see the README for setup).");
      } else {
        setBackendError(null);
      }
    });
    getSetting("sidebar_collapsed").then((value) => {
      if (value === "true") setSidebarCollapsed(true);
    });
    function onWorkspaceSwitched() {
      getSetting("sidebar_collapsed").then((value) => {
        setSidebarCollapsed(value === "true");
      });
    }
    window.addEventListener("dorwy:workspace-switched", onWorkspaceSwitched);

    // Pre-warm common heavy view chunks quietly during idle time so route changes feel instant.
    const idleTimer = window.setTimeout(() => {
      void import("@/views/MediaDetailView");
      void import("@/views/GraphView");
      void import("@/views/SettingsView");
      void import("@/views/ThemesView");
    }, 900);

    return () => {
      window.removeEventListener("dorwy:workspace-switched", onWorkspaceSwitched);
      window.clearTimeout(idleTimer);
    };
  }, []);

  const handleNavigate = useCallback((key: string) => {
    setActiveKey(key);
    setSelectedMediaId(null);
    setSelectedCollectionId(null);
    setSelectedTagName(null);
  }, []);

  const handleSelectMedia = useCallback((mediaId: number) => {
    setSelectedMediaId(mediaId);
  }, []);

  const handleToggleSidebar = useCallback(() => {
    setSidebarCollapsed((current) => {
      const next = !current;
      setSetting("sidebar_collapsed", String(next));
      return next;
    });
  }, []);

  const section = SECTIONS[activeKey];
  const title = selectedMediaId !== null
    ? "Media"
    : section?.title ?? FIXED_VIEW_TITLES[activeKey] ?? "Home";
  const translatedTitle = t(title);

  let content;
  if (selectedMediaId !== null) {
    content = (
      <MediaDetailView
        mediaId={selectedMediaId}
        onBack={() => setSelectedMediaId(null)}
        onSelectMedia={handleSelectMedia}
      />
    );
  } else if (activeKey === "home") {
    content = <HomeView onSelectMedia={handleSelectMedia} onNavigate={handleNavigate} />;
  } else if (activeKey === "collections") {
    content = (
      <CollectionsView
        selectedCollectionId={selectedCollectionId}
        onSelectCollection={setSelectedCollectionId}
        onSelectMedia={handleSelectMedia}
      />
    );
  } else if (activeKey === "tags") {
    content = (
      <TagsView selectedTagName={selectedTagName} onSelectTag={setSelectedTagName} onSelectMedia={handleSelectMedia} />
    );
  } else if (activeKey === "bookmarks") {
    content = <BookmarksView onSelectMedia={handleSelectMedia} />;
  } else if (activeKey === "trash") {
    content = <TrashView />;
  } else if (activeKey === "history") {
    content = <HistoryView onSelectMedia={handleSelectMedia} />;
  } else if (activeKey === "statistics") {
    content = <StatisticsView />;
  } else if (activeKey === "settings") {
    content = <SettingsView />;
  } else if (activeKey === "automation") {
    content = <AutomationView />;
  } else if (activeKey === "jobs") {
    content = <JobsView />;
  } else if (activeKey === "health") {
    content = <HealthView />;
  } else if (activeKey === "plugins") {
    content = <PluginsView />;
  } else if (activeKey === "diagnostics") {
    content = <DiagnosticsView />;
  } else if (activeKey === "themes") {
    content = <ThemesView />;
  } else if (activeKey === "graph") {
    content = <GraphView onSelectMedia={handleSelectMedia} />;
  } else if (activeKey === "about") {
    content = <AboutView onNavigate={handleNavigate} />;
  } else if (activeKey === "rankings") {
    content = (
      <RankingsView
        key={JSON.stringify(rankingInit ?? {})}
        initialSection={rankingInit?.section}
        initialFavoriteOnly={rankingInit?.favoriteOnly}
        initialPinnedOnly={rankingInit?.pinnedOnly}
        onSelectMedia={handleSelectMedia}
      />
    );
  } else if (section) {
    content = (
      <LibraryView
        title={t(section.title)}
        mediaType={section.mediaType}
        favoriteOnly={section.favoriteOnly}
        pinnedOnly={section.pinnedOnly}
        onOpenRanking={() => {
          setRankingInit({
            section: section.mediaType,
            favoriteOnly: section.favoriteOnly,
            pinnedOnly: section.pinnedOnly,
          });
          handleNavigate("rankings");
        }}
        onSelectMedia={handleSelectMedia}
      />
    );
  } else {
    content = (
      <div className="empty-state">
        <p className="empty-state-title">{t("Coming soon")}</p>
        <p className="empty-state-description">
          {t("This section doesn't have a view wired up yet.")}
        </p>
      </div>
    );
  }

  return (
    <>
      <AppShell
        activeKey={activeKey}
        title={translatedTitle}
        sidebarCollapsed={sidebarCollapsed}
        statusText={backendError ? t(backendError) : ""}
        onNavigate={handleNavigate}
        onToggleSidebar={handleToggleSidebar}
        onSelectMedia={handleSelectMedia}
      >
        <Suspense fallback={<ViewFallback />}>{content}</Suspense>
      </AppShell>
      <CommandPalette
        onNavigate={handleNavigate}
        onSelectMedia={handleSelectMedia}
        currentMediaId={selectedMediaId}
        toggleTheme={toggleTheme}
      />
    </>
  );
}

export function App() {
  return (
    <LanguageProvider>
      <ThemeProvider>
        <AppContent />
      </ThemeProvider>
    </LanguageProvider>
  );
}
