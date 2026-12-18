import {
  Aperture,
  BarChart2,
  Blocks,
  Bookmark,
  Clapperboard,
  Film,
  GraduationCap,
  Headphones,
  Heart,
  HeartPulse,
  History as HistoryIcon,
  Home,
  Info,
  Layers,
  ListChecks,
  Mic,
  Music,
  Network,
  Palette,
  PanelLeftClose,
  PanelLeftOpen,
  Pin,
  Settings as SettingsIcon,
  Sparkles,
  Stethoscope,
  Tag,
  Trash2,
  Trophy,
  Tv,
  Zap,
} from "lucide-react";
import { useRef, useState } from "react";
import type { ComponentType, MouseEvent as ReactMouseEvent } from "react";
import { DorwyMark } from "@/components/DorwyBrand";
import { useI18n } from "@/i18n";
import type { SidebarSection } from "@/types/media";

/**
 * Section list straight from Part 4 (LEFT SIDEBAR), grouped for
 * scanability. Grouping is a presentation choice, the underlying
 * list of sections matches the spec exactly.
 */
const LIBRARY_SECTIONS: SidebarSection[] = [
  { key: "movies", label: "Movies", mediaType: "movie" },
  { key: "series", label: "Series", mediaType: "tv_series" },
  { key: "anime", label: "Anime", mediaType: "anime" },
  { key: "animation", label: "Animation", mediaType: "animation" },
  { key: "documentaries", label: "Documentaries", mediaType: "documentary" },
  { key: "courses", label: "Courses", mediaType: "course" },
  { key: "music", label: "Music", mediaType: "music" },
  { key: "audiobooks", label: "Audiobooks", mediaType: "audiobook" },
  { key: "podcasts", label: "Podcasts", mediaType: "podcast" },
];

const ORGANIZE_SECTIONS: SidebarSection[] = [
  { key: "collections", label: "Collections" },
  { key: "tags", label: "Tags" },
  { key: "bookmarks", label: "Bookmarks" },
  { key: "graph", label: "Knowledge Graph" },
  { key: "rankings", label: "Rankings" },
  { key: "trash", label: "Trash" },
];

const QUICK_SECTIONS: SidebarSection[] = [
  { key: "pinned", label: "Pinned" },
  { key: "favorites", label: "Favorites" },
  { key: "history", label: "History" },
];

const ICONS: Record<string, ComponentType<{ size?: number | string; strokeWidth?: number | string }>> = {
  home: Home,
  movies: Clapperboard,
  series: Tv,
  anime: Sparkles,
  animation: Film,
  documentaries: Aperture,
  courses: GraduationCap,
  music: Music,
  audiobooks: Headphones,
  podcasts: Mic,
  collections: Layers,
  tags: Tag,
  bookmarks: Bookmark,
  graph: Network,
  trash: Trash2,
  pinned: Pin,
  favorites: Heart,
  history: HistoryIcon,
  statistics: BarChart2,
  automation: Zap,
  jobs: ListChecks,
  health: HeartPulse,
  plugins: Blocks,
  diagnostics: Stethoscope,
  themes: Palette,
  rankings: Trophy,
  settings: SettingsIcon,
  about: Info,
};

/**
 * The app's vector brand mark from Parsegan Studio's SVG identity.
 */
function BrandMark() {
  return <DorwyMark size={24} className="sidebar-brand-mark" brandColor="signature" />;
}

interface SidebarProps {
  activeKey: string;
  collapsed: boolean;
  onNavigate: (key: string) => void;
  onToggleCollapsed: () => void;
}

function NavItem({
  section,
  active,
  collapsed,
  onNavigate,
}: {
  section: SidebarSection;
  active: boolean;
  collapsed: boolean;
  onNavigate: (key: string) => void;
}) {
  const Icon = ICONS[section.key] ?? Home;
  const { t } = useI18n();
  const label = t(section.label);
  return (
    <li>
      <button
        className="sidebar-item"
        data-active={active}
        onClick={() => onNavigate(section.key)}
        title={collapsed ? label : undefined}
        aria-current={active ? "page" : undefined}
      >
        <Icon size={17} strokeWidth={1.75} />
        {!collapsed && <span>{label}</span>}
      </button>
    </li>
  );
}

function SectionGroup({
  title,
  sections,
  activeKey,
  collapsed,
  onNavigate,
}: {
  title?: string;
  sections: SidebarSection[];
  activeKey: string;
  collapsed: boolean;
  onNavigate: (key: string) => void;
}) {
  const { t } = useI18n();
  return (
    <div className="sidebar-group">
      {title && !collapsed && <p className="sidebar-group-title">{t(title)}</p>}
      <ul>
        {sections.map((section) => (
          <NavItem
            key={section.key}
            section={section}
            active={activeKey === section.key}
            collapsed={collapsed}
            onNavigate={onNavigate}
          />
        ))}
      </ul>
    </div>
  );
}

export function Sidebar({ activeKey, collapsed, onNavigate, onToggleCollapsed }: SidebarProps) {
  const { t } = useI18n();
  const [width, setWidth] = useState<number | null>(null);
  const dragRef = useRef<{ startX: number; startWidth: number } | null>(null);

  function startDrag(event: ReactMouseEvent<HTMLDivElement>) {
    event.preventDefault();
    dragRef.current = { startX: event.clientX, startWidth: width ?? 248 };
    const onMove = (event: MouseEvent) => {
      if (!dragRef.current) return;
      const next = Math.min(320, Math.max(96, dragRef.current.startWidth + (event.clientX - dragRef.current.startX)));
      setWidth(next);
    };
    const onUp = () => {
      dragRef.current = null;
      window.removeEventListener("mousemove", onMove);
      window.removeEventListener("mouseup", onUp);
    };
    window.addEventListener("mousemove", onMove);
    window.addEventListener("mouseup", onUp);
  }

  return (
    <aside
      className="sidebar"
      data-collapsed={collapsed}
      style={width !== null ? { width } : undefined}
    >
      <div className="sidebar-library-switcher">
        <BrandMark />
        {!collapsed && (
          <div>
            <p className="sidebar-library-name">{t("Default Library")}</p>
            <p className="sidebar-library-meta">{t("Movies · Series · Music")}</p>
          </div>
        )}
        <button
          className="icon-btn"
          onClick={onToggleCollapsed}
          aria-label={collapsed ? t("Expand sidebar") : t("Collapse sidebar")}
        >
          {collapsed ? <PanelLeftOpen size={17} /> : <PanelLeftClose size={17} />}
        </button>
      </div>

      <nav className="sidebar-nav">
        <SectionGroup
          sections={[{ key: "home", label: "Home" }]}
          activeKey={activeKey}
          collapsed={collapsed}
          onNavigate={onNavigate}
        />
        <SectionGroup
          title="Library"
          sections={LIBRARY_SECTIONS}
          activeKey={activeKey}
          collapsed={collapsed}
          onNavigate={onNavigate}
        />
        <SectionGroup
          title="Organize"
          sections={ORGANIZE_SECTIONS}
          activeKey={activeKey}
          collapsed={collapsed}
          onNavigate={onNavigate}
        />
        <SectionGroup
          title="Quick access"
          sections={QUICK_SECTIONS}
          activeKey={activeKey}
          collapsed={collapsed}
          onNavigate={onNavigate}
        />
      </nav>

      <div className="sidebar-footer">
        <SectionGroup
          sections={[
            { key: "statistics", label: "Statistics" },
            { key: "automation", label: "Automation" },
            { key: "jobs", label: "Jobs" },
            { key: "health", label: "Health" },
            { key: "plugins", label: "Plugins" },
            { key: "diagnostics", label: "Diagnostics" },
            { key: "themes", label: "Themes" },
            { key: "settings", label: "Settings" },
            { key: "about", label: "About" },
          ]}
          activeKey={activeKey}
          collapsed={collapsed}
          onNavigate={onNavigate}
        />
      </div>
      {!collapsed && (
        <div
          className="sidebar-drag-handle"
          onMouseDown={startDrag}
          aria-hidden="true"
          title={t("Drag sidebar edge to resize")}
        />
      )}
    </aside>
  );
}
