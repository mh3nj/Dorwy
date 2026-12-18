import { ArrowUpRight, Database, Layers, Palette, ShieldCheck } from "lucide-react";
import { useEffect, useState } from "react";
import { DorwyWordmark } from "@/components/DorwyBrand";
import { useI18n } from "@/i18n";
import { formatBytes, formatNumber } from "@/lib/format";
import { getLibraryStats, getVersionInfo } from "@/lib/tauri";
import { VSCODE_THEMES } from "@/themes/vscodeThemes";
import type { LibraryStats, VersionInfo } from "@/types/media";

interface AboutViewProps {
  onNavigate?: (key: string) => void;
}

const PARTNERS = [
  {
    role: "Lead Architect & Developer",
    name: "Mohsen Jafari",
    url: "https://mh3n.com",
    displayUrl: "mh3n.com",
  },
  {
    role: "Software Studio",
    name: "Dahgan",
    url: "https://dahgan.com",
    displayUrl: "dahgan.com",
  },
  {
    role: "Brand Identity Studio",
    name: "Parsegan",
    url: "https://parsegan.com",
    displayUrl: "parsegan.com",
  },
];

export function AboutView({ onNavigate }: AboutViewProps) {
  const { t } = useI18n();
  const [versionInfo, setVersionInfo] = useState<VersionInfo | null>(null);
  const [stats, setStats] = useState<LibraryStats | null>(null);

  useEffect(() => {
    let cancelled = false;
    Promise.all([getVersionInfo(), getLibraryStats()]).then(([v, s]) => {
      if (cancelled) return;
      setVersionInfo(v);
      setStats(s);
    });
    return () => {
      cancelled = true;
    };
  }, []);

  const themeFamilies = Math.round(VSCODE_THEMES.length / 2);

  return (
    <div className="about-shell">
      <section className="about-hero">
        <div className="about-hero-top">
          <DorwyWordmark height={42} brandColor="signature" />
          <div className="about-version-meta tabular-nums">
            <span>v{versionInfo?.application_version ?? "1.0.0"}</span>
            <span aria-hidden="true">·</span>
            <span>{t("Schema v{version}", { version: versionInfo?.database_version ?? 13 })}</span>
          </div>
        </div>
        <p className="about-tagline">
          {t(
            "A private, offline-first personal media archive and knowledge engine. Every film, series, album, course, note, rating, and link lives locally on your machine in an open SQLite vault.",
          )}
        </p>
      </section>

      <section className="about-credits-card">
        <h2 className="view-subheading">{t("Credits & Stewardship")}</h2>
        <p className="about-credits-statement">
          {t(
            "Developed by Mohsen Jafari (mh3n.com) from Dahgan (dahgan.com), with help of Parsegan (parsegan.com).",
          )}
        </p>

        <div className="about-partner-grid">
          {PARTNERS.map((partner) => (
            <a
              key={partner.url}
              className="about-partner-card"
              href={partner.url}
              target="_blank"
              rel="noopener noreferrer"
            >
              <span className="about-partner-role">{t(partner.role)}</span>
              <span className="about-partner-name" style={{ display: "flex", alignItems: "center", justifyContent: "space-between" }}>
                {partner.name}
                <ArrowUpRight size={14} />
              </span>
              <span className="about-partner-url">{partner.displayUrl}</span>
            </a>
          ))}
        </div>
      </section>

      <section className="about-credits-card">
        <h2 className="view-subheading">{t("Source & Feedback")}</h2>
        <p className="about-credits-statement">
          {t("Latest version of Dorwy: https://github.com/mh3nj/dorwy (desktop).")}
        </p>
        <p className="about-credits-statement">
          {t("If you have any issues or suggestions, report via report@mh3n.com or send via GitHub issues.")}
        </p>
      </section>

      <section className="about-spec-grid">
        <div className="about-spec-item">
          <span className="about-spec-label">
            <Database size={12} style={{ verticalAlign: "-1px", marginInlineEnd: 4 }} />
            {t("Database engine")}
          </span>
          <span className="about-spec-value">
            SQLite + FTS5 ({versionInfo?.migration_count ?? 13} {t("migrations")})
          </span>
        </div>

        <div className="about-spec-item">
          <span className="about-spec-label">
            <Layers size={12} style={{ verticalAlign: "-1px", marginInlineEnd: 4 }} />
            {t("Archive footprint")}
          </span>
          <span className="about-spec-value">
            {stats
              ? t("{count} items · {size}", {
                  count: formatNumber(stats.total_media),
                  size: formatBytes(stats.total_file_size_bytes),
                })
              : "—"}
          </span>
        </div>

        <div className="about-spec-item">
          <span className="about-spec-label">
            <Palette size={12} style={{ verticalAlign: "-1px", marginInlineEnd: 4 }} />
            {t("Mh3nj Themes")}
          </span>
          <span className="about-spec-value">
            {t("{families} families · {variants} variants", {
              families: formatNumber(themeFamilies),
              variants: formatNumber(VSCODE_THEMES.length),
            })}
          </span>
        </div>

        <div className="about-spec-item">
          <span className="about-spec-label">
            <ShieldCheck size={12} style={{ verticalAlign: "-1px", marginInlineEnd: 4 }} />
            {t("Export format")}
          </span>
          <span className="about-spec-value">
            v{versionInfo?.export_format_version ?? "1.0"} · Markdown / JSON
          </span>
        </div>
      </section>

      <section className="about-credits-card">
        <div style={{ display: "flex", alignItems: "center", justifyContent: "space-between", gap: 12, flexWrap: "wrap" }}>
          <div>
            <h2 className="view-subheading">{t("Mh3nj Themes & Design System")}</h2>
            <p className="muted" style={{ marginTop: 4 }}>
              {t(
                "Includes the complete 17-family, 34-variant Mh3nj palette collection adapted directly from VS Code tokens, plus full 7-language RTL and LTR typography.",
              )}
            </p>
          </div>
          {onNavigate && (
            <button className="btn btn-secondary" onClick={() => onNavigate("themes")}>
              <Palette size={14} /> {t("Browse Mh3nj Themes")}
            </button>
          )}
        </div>
      </section>
    </div>
  );
}
