import { useI18n } from "@/i18n";
import { formatNumber, mediaTypeLabel } from "@/lib/format";
import type { HomeTypeCount } from "@/lib/tauri";

interface HomeChartsProps {
  typeBreakdown: HomeTypeCount[];
}

const TONE_COLORS = ["var(--color-accent)", "var(--color-success)", "var(--color-warning)", "var(--color-text-secondary)"];
const DONUT_RADIUS = 15.9155;

export function HomeCharts({ typeBreakdown }: HomeChartsProps) {
  const { t } = useI18n();
  const total = typeBreakdown.reduce((acc, entry) => acc + entry.count, 0);
  let start = 0;
  const segments = typeBreakdown.map((entry) => {
    const pct = total > 0 ? (entry.count / total) * 100 : 0;
    const seg = { entry, pct, start };
    start += pct;
    return seg;
  });

  return (
    <section className="home-charts" aria-label={t("Home charts")}>
      <div className="home-charts-card">
        <h3 className="home-charts-title">{t("Media by type")}</h3>
        {total > 0 ? (
          <div className="home-charts-body">
            <svg className="home-donut" viewBox="0 0 42 42" role="img" aria-label={t("Media type distribution")}>
              <g transform="rotate(-90 21 21)">
                <circle
                  cx="21"
                  cy="21"
                  r={DONUT_RADIUS}
                  fill="none"
                  stroke="var(--color-border)"
                  strokeWidth="6"
                  pathLength={100}
                />
                {segments.map((seg, idx) => (
                  <circle
                    key={seg.entry.media_type}
                    cx="21"
                    cy="21"
                    r={DONUT_RADIUS}
                    fill="none"
                    stroke={TONE_COLORS[idx % TONE_COLORS.length]}
                    strokeWidth="6"
                    pathLength={100}
                    strokeDasharray={`${seg.pct} ${100 - seg.pct}`}
                    strokeDashoffset={-seg.start}
                  />
                ))}
              </g>
            </svg>
            <ul className="home-charts-legend">
              {segments.map((seg, idx) => (
                <li key={seg.entry.media_type} className="home-charts-legend-item">
                  <span
                    className="home-charts-swatch"
                    style={{ background: TONE_COLORS[idx % TONE_COLORS.length] }}
                  />
                  <span className="home-charts-legend-label">{mediaTypeLabel(seg.entry.media_type)}</span>
                  <span className="home-charts-legend-count">{formatNumber(seg.entry.count)}</span>
                  <span className="home-charts-legend-pct">{seg.pct.toFixed(1)}%</span>
                </li>
              ))}
            </ul>
          </div>
        ) : (
          <p className="home-charts-empty">{t("No media types yet")}</p>
        )}
      </div>
    </section>
  );
}
