import { useCallback, useEffect, useState, type FormEvent } from "react";
import { Award, Clock, Download, TrendingUp } from "lucide-react";
import {
  exportInsightsReportToFile,
  getActivityTimeline,
  getLearningInsights,
  getMediaProfile,
  getMovieInsights,
  getMusicInsights,
  getPersonalImportanceScore,
  getRatingTrend,
} from "@/lib/tauri";
import { currentLocale, useI18n } from "@/i18n";
import type {
  ActivityTimeline,
  InsightsReportFormat,
  LearningInsights,
  MediaProfile,
  MovieInsights,
  MusicInsights,
  PersonalImportanceScore,
  RatingTrendPoint,
} from "@/types/media";

interface InsightsPanelProps {
  mediaId: number;
}

// Backend identifiers, turned into readable labels at render time.
const COMPLETION_LABELS: Record<string, string> = {
  not_started: "Not started",
  in_progress: "In progress",
  completed: "Completed",
};

const FACTOR_LABELS: Record<string, string> = {
  watch_or_listen_sessions: "Watch or listen sessions",
  learning_hours: "Learning hours",
  journal_entries: "Journal entries",
  notes: "Notes",
  quotes: "Quotes",
  bookmarks: "Bookmarks",
  snapshots: "Snapshots",
  timeline_events: "Timeline events",
  favorite: "Favorite",
  pinned: "Pinned",
};

function formatDateTime(value: string | null): string {
  if (!value) return "-";
  const parsed = new Date(value);
  return Number.isNaN(parsed.getTime()) ? value : parsed.toLocaleString(currentLocale());
}

/**
 * Part 12: the Insights Engine's per-media view, Media Profile,
 * Rating History trend, the (transparent) Personal Importance Score,
 * Activity Timeline, and whichever of Learning/Music/Movie Insights
 * fits this item's type. Everything here is read-only and derived, * there's nothing to edit, only to understand.
 */
export function InsightsPanel({ mediaId }: InsightsPanelProps) {
  const { t } = useI18n();
  const [profile, setProfile] = useState<MediaProfile | null>(null);
  const [trend, setTrend] = useState<RatingTrendPoint[]>([]);
  const [importance, setImportance] = useState<PersonalImportanceScore | null>(null);
  const [timeline, setTimeline] = useState<ActivityTimeline | null>(null);
  const [learning, setLearning] = useState<LearningInsights | null>(null);
  const [music, setMusic] = useState<MusicInsights | null>(null);
  const [movie, setMovie] = useState<MovieInsights | null>(null);

  const [exportFormat, setExportFormat] = useState<InsightsReportFormat>("markdown");
  const [exportPath, setExportPath] = useState("");
  const [exportResult, setExportResult] = useState<string | null>(null);
  const [exporting, setExporting] = useState(false);

  const load = useCallback(async () => {
    const [profileResult, trendResult, importanceResult, timelineResult] = await Promise.all([
      getMediaProfile(mediaId),
      getRatingTrend(mediaId),
      getPersonalImportanceScore(mediaId),
      getActivityTimeline(mediaId),
    ]);
    setProfile(profileResult);
    setTrend(trendResult ?? []);
    setImportance(importanceResult);
    setTimeline(timelineResult);

    if (profileResult?.activity_category === "learn") {
      setLearning(await getLearningInsights(mediaId));
    } else if (profileResult?.activity_category === "listen") {
      setMusic(await getMusicInsights(mediaId));
    } else if (profileResult?.activity_category === "watch") {
      setMovie(await getMovieInsights(mediaId));
    }
  }, [mediaId]);

  useEffect(() => {
    load();
  }, [load]);

  async function handleExport(event: FormEvent) {
    event.preventDefault();
    const trimmed = exportPath.trim();
    if (!trimmed) return;
    setExporting(true);
    setExportResult(null);
    const written = await exportInsightsReportToFile("media_profile", trimmed, mediaId, exportFormat);
    setExporting(false);
    setExportResult(
      written
        ? t("Saved to {path}", { path: written })
        : t("Couldn't write that file. Check the path."),
    );
  }

  const daysLabel = (days: number) => (days === 1 ? t("1 day") : t("{count} days", { count: days }));

  if (!profile) return <p className="view-subheading">{t("Loading insights...")}</p>;

  const sessionCount = profile.watch_count ?? profile.listen_count ?? profile.learning_sessions ?? 0;
  const sessionLabel =
    profile.activity_category === "learn"
      ? t("Learning sessions")
      : profile.activity_category === "listen"
        ? t("Listens")
        : t("Watches");

  return (
    <div className="insights-panel">
      <div className="insights-summary-grid">
        <div className="card insights-summary-card">
          <p className="collection-card-name" style={{ fontSize: "var(--text-xl)" }}>
            {sessionCount}
          </p>
          <p className="collection-card-meta">{sessionLabel}</p>
        </div>
        <div className="card insights-summary-card">
          <p className="collection-card-name" style={{ fontSize: "var(--text-xl)" }}>
            {t(COMPLETION_LABELS[profile.completion_status] ?? profile.completion_status)}
          </p>
          <p className="collection-card-meta">{t("Status")}</p>
        </div>
        <div className="card insights-summary-card">
          <p className="collection-card-name" style={{ fontSize: "var(--text-xl)" }}>
            {profile.current_rating ?? "-"}
          </p>
          <p className="collection-card-meta">{t("Current rating")}</p>
        </div>
        <div className="card insights-summary-card">
          <p className="collection-card-name" style={{ fontSize: "var(--text-xl)" }}>
            {importance ? importance.score : t("Off")}
          </p>
          <p className="collection-card-meta">
            <Award size={11} style={{ verticalAlign: "-1px", marginRight: 3 }} />
            {t("Importance score")}
          </p>
        </div>
      </div>

      {trend.length > 0 && (
        <div className="card insights-section">
          <p className="collection-card-name">
            <TrendingUp size={14} style={{ verticalAlign: "-2px", marginRight: 4 }} />
            {t("Rating over time")}
          </p>
          <div className="insights-bar-list">
            {trend.map((point) => (
              <div key={point.year} className="insights-bar-row">
                <span className="insights-bar-label">{point.year}</span>
                <div className="insights-bar-track">
                  <div className="insights-bar-fill" style={{ width: `${(point.rating / 10) * 100}%` }} />
                </div>
                <span className="insights-bar-value">{point.rating}</span>
              </div>
            ))}
          </div>
        </div>
      )}

      {importance && (
        <div className="card insights-section">
          <p className="collection-card-name">{t("Why this score?")}</p>
          <ul className="insights-breakdown-list">
            {importance.breakdown
              .filter((factor) => factor.count)
              .map((factor) => (
                <li key={factor.factor} className="insights-breakdown-row">
                  <span>{t(FACTOR_LABELS[factor.factor] ?? factor.factor.replace(/_/g, " "))}</span>
                  <span className="muted">
                    {factor.count} &times; {factor.weight}
                  </span>
                  <span className="chip">+{factor.contribution}</span>
                </li>
              ))}
            {importance.breakdown.every((factor) => !factor.count) && (
              <li className="muted">{t("Nothing has contributed to this score yet.")}</li>
            )}
          </ul>
        </div>
      )}

      {timeline && (
        <div className="card insights-section">
          <p className="collection-card-name">
            <Clock size={14} style={{ verticalAlign: "-2px", marginRight: 4 }} />
            {t("Activity timeline")}
          </p>
          <div className="insights-fact-grid">
            <div>
              <span className="muted">{t("First opened")}</span>
              <p>{formatDateTime(timeline.first_viewed)}</p>
            </div>
            <div>
              <span className="muted">{t("Most recent")}</span>
              <p>{formatDateTime(timeline.most_recent_viewing)}</p>
            </div>
            <div>
              <span className="muted">{t("Longest break")}</span>
              <p>{daysLabel(timeline.longest_break_days)}</p>
            </div>
            <div>
              <span className="muted">{t("Most active")}</span>
              <p>{timeline.most_active_month ?? "-"}</p>
            </div>
          </div>
        </div>
      )}

      {learning && (
        <div className="card insights-section">
          <p className="collection-card-name">{t("Learning progress")}</p>
          <div className="insights-fact-grid">
            <div>
              <span className="muted">{t("Lessons completed")}</span>
              <p>
                {learning.lessons_completed} / {learning.lessons_completed + learning.lessons_remaining}
              </p>
            </div>
            <div>
              <span className="muted">{t("Hours studied")}</span>
              <p>{learning.hours_studied}</p>
            </div>
            <div>
              <span className="muted">{t("Current streak")}</span>
              <p>{daysLabel(learning.current_streak_days)}</p>
            </div>
            <div>
              <span className="muted">{t("Longest streak")}</span>
              <p>{daysLabel(learning.longest_streak_days)}</p>
            </div>
          </div>
          {learning.most_reviewed_lessons.length > 0 && (
            <>
              <p className="muted" style={{ marginTop: "var(--space-3)" }}>
                {t("Most reviewed")}
              </p>
              <ul className="insights-breakdown-list">
                {learning.most_reviewed_lessons.map((lesson) => (
                  <li key={lesson.media_id} className="insights-breakdown-row">
                    <span>{lesson.title}</span>
                    <span className="chip">{t("{count}x", { count: lesson.session_count })}</span>
                  </li>
                ))}
              </ul>
            </>
          )}
        </div>
      )}

      {music && (
        <div className="card insights-section">
          <p className="collection-card-name">{t("Listening")}</p>
          <div className="insights-fact-grid">
            <div>
              <span className="muted">{t("Listening time")}</span>
              <p>{t("{hours}h", { hours: music.listening_time_hours })}</p>
            </div>
            <div>
              <span className="muted">{t("Lyric coverage")}</span>
              <p>
                {music.lyric_usage === 1 ? t("1 track") : t("{count} tracks", { count: music.lyric_usage })}
              </p>
            </div>
          </div>
        </div>
      )}

      {movie && (
        <div className="card insights-section">
          <p className="collection-card-name">{t("Viewing")}</p>
          <div className="insights-fact-grid">
            <div>
              <span className="muted">{t("Favorite scenes")}</span>
              <p>{movie.favorite_scenes_count}</p>
            </div>
            <div>
              <span className="muted">{t("Quotes saved")}</span>
              <p>{movie.quotes_count}</p>
            </div>
          </div>
        </div>
      )}

      <form className="export-panel" onSubmit={handleExport}>
        <h3 className="view-subheading">{t("Export this profile as a report")}</h3>
        <div className="artwork-add-form">
          <select
            className="input"
            style={{ maxWidth: 140 }}
            value={exportFormat}
            onChange={(event) => setExportFormat(event.target.value as InsightsReportFormat)}
          >
            <option value="markdown">Markdown</option>
            <option value="csv">CSV</option>
            <option value="json">JSON</option>
          </select>
          <input
            className="input"
            placeholder={t("/path/to/report.md")}
            dir="ltr"
            value={exportPath}
            onChange={(event) => setExportPath(event.target.value)}
          />
          <button className="btn btn-secondary" type="submit" disabled={exporting || !exportPath.trim()}>
            <Download size={13} /> {exporting ? t("Exporting...") : t("Export")}
          </button>
        </div>
        {exportResult && <p className="muted">{exportResult}</p>}
      </form>
    </div>
  );
}
