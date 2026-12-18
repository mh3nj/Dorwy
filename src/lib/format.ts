/** Small, pure presentation helpers, no state, no side effects. */

import { currentLocale, tr } from "@/i18n";

/** Locale-aware timestamp, so Persian users get Persian digits and calendar. */
export function formatDateTime(value: string | number | Date): string {
  const date = value instanceof Date ? value : new Date(value);
  return Number.isNaN(date.getTime()) ? String(value) : date.toLocaleString(currentLocale());
}

export function formatDate(value: string | number | Date): string {
  const date = value instanceof Date ? value : new Date(value);
  return Number.isNaN(date.getTime()) ? String(value) : date.toLocaleDateString(currentLocale());
}

export function formatNumber(value: number): string {
  return value.toLocaleString(currentLocale());
}

export function formatYear(releaseDate: string | null): string {
  if (!releaseDate) return "";
  const year = releaseDate.slice(0, 4);
  return /^\d{4}$/.test(year) ? year : "";
}

export function formatRuntime(seconds: number | null): string {
  if (!seconds || seconds <= 0) return "";
  const hours = Math.floor(seconds / 3600);
  const minutes = Math.round((seconds % 3600) / 60);
  if (hours > 0) return tr("{hours}h {minutes}m", { hours, minutes });
  return tr("{minutes}m", { minutes });
}

/** "5:23", "1:02:45", an exact moment (quote, favorite scene, screenshot),
 * as opposed to formatRuntime's coarse-rounded total-length display. */
export function formatTimestamp(seconds: number | null): string {
  if (seconds == null || seconds < 0) return "";
  const total = Math.floor(seconds);
  const hours = Math.floor(total / 3600);
  const minutes = Math.floor((total % 3600) / 60);
  const secs = total % 60;
  const paddedSecs = String(secs).padStart(2, "0");
  if (hours > 0) return `${hours}:${String(minutes).padStart(2, "0")}:${paddedSecs}`;
  return `${minutes}:${paddedSecs}`;
}

export function initials(title: string): string {
  const cleaned = title
    .replace(/\([^)]*\)|\[[^\]]*\]/g, " ")
    .replace(/[^\p{L}\p{N}\s]+/gu, " ")
    .trim();
  const source = cleaned || title.trim();
  const words = source.split(/\s+/).filter(Boolean);
  if (words.length === 0) return "·";
  if (words.length === 1) {
    return Array.from(words[0]).slice(0, 2).join("").toUpperCase();
  }
  return words
    .slice(0, 2)
    .map((word) => Array.from(word)[0]?.toUpperCase() ?? "")
    .join("");
}

const MEDIA_TYPE_LABELS: Record<string, string> = {
  movie: "Movie",
  tv_series: "Series",
  tv_season: "Season",
  tv_episode: "Episode",
  mini_series: "Mini-Series",
  anime: "Anime",
  anime_season: "Season",
  anime_episode: "Episode",
  animation: "Animation",
  documentary: "Documentary",
  course: "Course",
  course_module: "Module",
  course_lesson: "Lesson",
  audiobook: "Audiobook",
  audiobook_chapter: "Chapter",
  music: "Track",
  album: "Album",
  single: "Single",
  ep: "EP",
  podcast: "Podcast",
  podcast_episode: "Episode",
  lecture: "Lecture",
  talk: "Talk",
  concert: "Concert",
  music_video: "Music Video",
  personal_video: "Personal Video",
};

export function mediaTypeLabel(mediaType: string): string {
  return tr(MEDIA_TYPE_LABELS[mediaType] ?? mediaType);
}

/** "1.2 GB", "340 MB", "0 B", for the Statistics page's storage total. */
export function formatBytes(bytes: number): string {
  if (!bytes || bytes <= 0) return "0 B";
  const units = ["B", "KB", "MB", "GB", "TB"];
  const exponent = Math.min(Math.floor(Math.log(bytes) / Math.log(1024)), units.length - 1);
  const value = bytes / 1024 ** exponent;
  return `${exponent === 0 ? value : value.toFixed(1)} ${units[exponent]}`;
}

/** "just now", "12m ago", "3h ago", "5d ago", then falls back to a plain
 * date, for the notification bell (Part 8), where a small dropdown has
 * no room for `toLocaleString()`'s full timestamp. SQLite's
 * `datetime('now')` stores naive UTC ("YYYY-MM-DD HH:MM:SS"), so a "T"
 * is spliced in before parsing to get a spec-compliant date string. */
export function formatRelativeTime(isoLike: string): string {
  const normalized = isoLike.includes("T") ? isoLike : isoLike.replace(" ", "T") + "Z";
  const then = new Date(normalized).getTime();
  if (Number.isNaN(then)) return isoLike;

  const diffSeconds = Math.round((Date.now() - then) / 1000);
  if (diffSeconds < 30) return tr("just now");
  if (diffSeconds < 60) return tr("{seconds}s ago", { seconds: diffSeconds });
  const diffMinutes = Math.round(diffSeconds / 60);
  if (diffMinutes < 60) return tr("{minutes}m ago", { minutes: diffMinutes });
  const diffHours = Math.round(diffMinutes / 60);
  if (diffHours < 24) return tr("{hours}h ago", { hours: diffHours });
  const diffDays = Math.round(diffHours / 24);
  if (diffDays < 7) return tr("{days}d ago", { days: diffDays });
  return formatDate(normalized);
}
