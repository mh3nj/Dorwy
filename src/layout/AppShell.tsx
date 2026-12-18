import type { ReactNode } from "react";
import { Sidebar } from "@/layout/Sidebar";
import { TopBar } from "@/layout/TopBar";

interface AppShellProps {
  activeKey: string;
  title: string;
  sidebarCollapsed: boolean;
  statusText: string;
  onNavigate: (key: string) => void;
  onToggleSidebar: () => void;
  onSelectMedia: (mediaId: number) => void;
  children: ReactNode;
}

/**
 * The stable frame described in Part 4 (WINDOW STRUCTURE): a top bar,
 * a left navigation rail, a main content area, and an optional bottom
 * status bar. "The layout should feel stable. Navigation should never
 * jump around", this component never unmounts as the user moves
 * between views; only `children` changes.
 */
export function AppShell({
  activeKey,
  title,
  sidebarCollapsed,
  statusText,
  onNavigate,
  onToggleSidebar,
  onSelectMedia,
  children,
}: AppShellProps) {
  return (
    <div className="app-shell">
      <Sidebar
        activeKey={activeKey}
        collapsed={sidebarCollapsed}
        onNavigate={onNavigate}
        onToggleCollapsed={onToggleSidebar}
      />

      <div className="app-main">
        <TopBar title={title} onSelectMedia={onSelectMedia} />
        <main className="app-content">{children}</main>
        {statusText && (
          <footer className="app-statusbar" role="status">
            <span>{statusText}</span>
          </footer>
        )}
      </div>
    </div>
  );
}
