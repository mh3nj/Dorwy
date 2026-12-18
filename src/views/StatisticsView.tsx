import { BarChart3 } from "lucide-react";
import { useEffect, useState } from "react";
import { useI18n } from "@/i18n";
import { formatBytes, mediaTypeLabel } from "@/lib/format";
import { getLibraryInsights } from "@/lib/tauri";
import type { LibraryInsights } from "@/types/media";

/**
 * Real numbers computed live from the database. Nothing here is cached
 * or guessed, and nothing is stored that can be recalculated.
 */
export function StatisticsView() {
  const { t } = useI18n();
  const [stats, setStats] = useState<LibraryInsights | null>(null);

  useEffect(() => {
    getLibraryInsights().then((result) => setStats(result));
  }, []);

  if (!stats) {
    return (
      <div>
        <div className="view-header">
          <h1 className="view-heading">{t("Statistics")}</h1>
        </div>
        <p className="view-subheading">{t("Loading...")}</p>
      </div>
    );
  }

  const typeEntries = Object.entries(stats.media_by_type).sort((a, b) => b[1] - a[1]);
  const maxTypeCount = typeEntries.length > 0 ? typeEntries[0][1] : 1;
  const totalTyped = typeEntries.reduce((acc, [, c]) => acc + c, 0) || 1;

  const pillars: {
    heading: string;
    primaryLabel: string;
    primaryValue: string | number;
    rows: [string, string | number][];
  }[] = [
    {
      heading: "Library",
      primaryLabel: "Media items",
      primaryValue: stats.total_media,
      rows: [
        ["Files tracked", stats.total_files],
        ["Storage referenced", formatBytes(stats.storage_used_bytes)],
        ["Collections", stats.total_collections],
      ],
    },
    {
      heading: "Watch history",
      primaryLabel: "Watch sessions",
      primaryValue: stats.total_watch_sessions,
      rows: [
        ["Completed", stats.total_completed],
        ["Favorites", stats.total_favorites],
        ["Pinned", stats.total_pinned],
      ],
    },
    {
      heading: "Knowledge",
      primaryLabel: "Notes",
      primaryValue: stats.total_notes,
      rows: [
        ["Ratings", stats.total_ratings],
        ["Average rating", stats.average_rating != null ? `★ ${stats.average_rating}` : "—"],
        ["Bookmarks", stats.total_bookmarks],
      ],
    },
    {
      heading: "System",
      primaryLabel: "Tags",
      primaryValue: stats.total_tags,
      rows: [
        ["Themes", stats.themes_count],
        ["Automation rules", stats.automation_rules_count],
      ],
    },
  ];

  return (
    <div className="stats-stage">
      <div className="view-header">
        <div>
          <h1 className="view-heading">{t("Statistics")}</h1>
          <p className="view-subheading">
            {t("A snapshot of your library, computed live from the database.")}
          </p>
        </div>
      </div>

      <section className="stats-ledger">
        {pillars.map((pillar) => (
          <div key={pillar.heading} className="stats-ledger-cell">
            <span className="stats-ledger-kicker">{t(pillar.primaryLabel)}</span>
            <span className="stats-ledger-primary tabular-nums">{pillar.primaryValue}</span>
            <dl className="stats-ledger-rows">
              {pillar.rows.map(([label, val]) => (
                <div key={label} className="stats-ledger-row">
                  <dt>{t(label)}</dt>
                  <dd className="tabular-nums">{val}</dd>
                </div>
              ))}
            </dl>
          </div>
        ))}
      </section>

      {typeEntries.length > 0 && (
        <section className="stats-breakdown">
          <div className="stats-breakdown-head">
            <h2 className="section-row-title">
              <BarChart3 size={15} />
              <span>{t("By type")}</span>
            </h2>
            <span className="stats-breakdown-total tabular-nums">{stats.total_media}</span>
          </div>

          <div className="stats-breakdown-list">
            {typeEntries.map(([type, count], idx) => {
              const pct = Math.round((count / totalTyped) * 100);
              return (
                <div key={type} className="stats-breakdown-row">
                  <span className="stats-breakdown-label">{mediaTypeLabel(type)}</span>
                  <div className="stats-breakdown-track" aria-hidden="true">
                    <span
                      className={`stats-breakdown-fill home-mix-tone-${idx % 4}`}
                      style={{ width: `${Math.max(3, (count / maxTypeCount) * 100)}%` }}
                    />
                  </div>
                  <span className="stats-breakdown-value tabular-nums">
                    {count} <span className="stats-breakdown-pct">({pct}%)</span>
                  </span>
                </div>
              );
            })}
          </div>
        </section>
      )}
    </div>
  );
}
