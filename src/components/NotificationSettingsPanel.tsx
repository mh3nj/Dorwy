import { useEffect, useState } from "react";
import { getNotificationPreferences, getQuietMode, setNotificationPreference, setQuietMode } from "@/lib/tauri";
import { useI18n } from "@/i18n";
import type { NotificationCategory, NotificationPreferences } from "@/types/media";

const CATEGORY_LABELS: [NotificationCategory, string][] = [
  ["bookmarks", "Bookmarks"],
  ["pinned_notes", "Pinned notes"],
  ["comments", "New notes"],
  ["replies", "Replies"],
  ["journal_entries", "Journal entries"],
  ["favorite_scenes", "Favorite scenes"],
  ["favorite_quotes", "Favorite quotes"],
  ["snapshot_created", "Snapshots"],
  ["import_finished", "Imports finished"],
  ["metadata_review", "Metadata needing review"],
  ["artwork_missing", "Missing artwork"],
  ["history_events", "History events"],
  ["plugin_errors", "Plugin errors"], // was missing from this grid despite being a real, toggle-able category
  ["daily_digest", "Daily digest"],
];

/** Part 8: NOTIFICATION SYSTEM, every category is independently
 * toggle-able, and Quiet Mode is one settings value, not a new table
 * (see backend/dorwy/notifications/service.py). This UI only edits a
 * single schedule window; the backend can hold more, a person just
 * doesn't need the UI complexity of several for a first pass. */
export function NotificationSettingsPanel() {
  const { t } = useI18n();
  const [preferences, setPreferences] = useState<NotificationPreferences | null>(null);
  const [quietEnabled, setQuietEnabled] = useState(false);
  const [quietStart, setQuietStart] = useState("21:00");
  const [quietEnd, setQuietEnd] = useState("08:00");
  const [useSchedule, setUseSchedule] = useState(false);

  useEffect(() => {
    getNotificationPreferences().then((result) => result && setPreferences(result));
    getQuietMode().then((config) => {
      if (!config) return;
      setQuietEnabled(config.enabled);
      if (config.schedule.length > 0) {
        setUseSchedule(true);
        setQuietStart(config.schedule[0].start);
        setQuietEnd(config.schedule[0].end);
      }
    });
  }, []);

  async function togglePreference(category: NotificationCategory) {
    if (!preferences) return;
    const next = !preferences[category];
    setPreferences({ ...preferences, [category]: next });
    await setNotificationPreference(category, next);
  }

  async function handleQuietEnabledChange(enabled: boolean) {
    setQuietEnabled(enabled);
    await setQuietMode({ enabled });
  }

  async function handleScheduleChange(useIt: boolean, start = quietStart, end = quietEnd) {
    setUseSchedule(useIt);
    await setQuietMode({ schedule: useIt ? [{ start, end }] : [] });
  }

  return (
    <div className="card notification-settings">
      <h2 className="view-subheading">{t("Notifications")}</h2>

      <div className="notification-settings-quiet">
        <label className="notification-settings-toggle">
          <input
            type="checkbox"
            checked={quietEnabled}
            onChange={(event) => handleQuietEnabledChange(event.target.checked)}
          />
          {t("Quiet Mode")}
        </label>

        <label className="notification-settings-toggle">
          <input
            type="checkbox"
            checked={useSchedule}
            onChange={(event) => handleScheduleChange(event.target.checked)}
          />
          {t("Quiet on a schedule")}
        </label>

        {useSchedule && (
          <div className="notification-settings-schedule">
            <input
              type="time"
              className="input"
              value={quietStart}
              onChange={(event) => {
                setQuietStart(event.target.value);
                handleScheduleChange(true, event.target.value, quietEnd);
              }}
            />
            <span className="muted">{t("to")}</span>
            <input
              type="time"
              className="input"
              value={quietEnd}
              onChange={(event) => {
                setQuietEnd(event.target.value);
                handleScheduleChange(true, quietStart, event.target.value);
              }}
            />
          </div>
        )}
      </div>

      <p className="muted notification-settings-hint">
        {t(
          "Quiet Mode never hides a notification. It only stops the toast. Everything still shows up in the bell.",
        )}
      </p>

      <div className="notification-settings-grid">
        {CATEGORY_LABELS.map(([category, label]) => (
          <label key={category} className="notification-settings-toggle">
            <input
              type="checkbox"
              checked={preferences?.[category] ?? true}
              onChange={() => togglePreference(category)}
            />
            {t(label)}
          </label>
        ))}
      </div>
    </div>
  );
}
