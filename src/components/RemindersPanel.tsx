import { Clock } from "lucide-react";
import { useEffect, useState } from "react";
import { allSettings, runDailyDigest, setSetting } from "@/lib/tauri";
import { useI18n } from "@/i18n";
import type { DailyDigestResult } from "@/types/media";

/**
 * Part 8: NOTIFICATION CATEGORIES, "Daily Digest." `daily_digest_enabled`
 * is a Settings-level feature toggle (should this run at all, same
 * shape as an automation rule's own enabled flag), separate from the
 * "Daily digest" entry in the notification-preferences grid above
 * (should a digest notification actually be created once it runs).
 * The 15-minute polling thread in main.rs already drives the real
 * schedule; "Check digest now" below just calls the same command with
 * `force: true` so trying it out doesn't mean waiting until tomorrow.
 */
export function RemindersPanel() {
  const { t } = useI18n();
  const [enabled, setEnabled] = useState(true);
  const [checking, setChecking] = useState(false);
  const [lastResult, setLastResult] = useState<DailyDigestResult | null>(null);

  useEffect(() => {
    allSettings().then((result) => {
      if (!result) return;
      setEnabled(result.daily_digest_enabled !== "false");
    });
  }, []);

  async function handleToggle(next: boolean) {
    setEnabled(next);
    await setSetting("daily_digest_enabled", next ? "true" : "false");
  }

  async function handleCheckNow() {
    setChecking(true);
    const result = await runDailyDigest({ force: true });
    setLastResult(result);
    setChecking(false);
  }

  const itemCount = lastResult ? lastResult.anniversaries.length + lastResult.journal_memories.length : 0;

  return (
    <div className="card" style={{ maxWidth: 480, display: "flex", flexDirection: "column", gap: "var(--space-3)" }}>
      <div>
        <h2 className="view-subheading">{t("Reminders")}</h2>
        <p className="import-form-summary" style={{ marginTop: 2 }}>
          {t(
            "A once-a-day summary of anniversaries, like \"added 3 years ago today\", and journal entries written on this day in past years.",
          )}
        </p>
      </div>

      <label className="notification-settings-toggle">
        <input type="checkbox" checked={enabled} onChange={(event) => handleToggle(event.target.checked)} />
        {t("Daily digest")}
      </label>

      <div>
        {enabled ? (
          <>
            <button className="btn btn-secondary" disabled={checking} onClick={handleCheckNow}>
              <Clock size={14} /> {checking ? t("Checking...") : t("Check digest now")}
            </button>
            {lastResult && (
              <p className="import-form-summary" style={{ marginTop: 6 }}>
                {itemCount === 0
                  ? t("Nothing for today.")
                  : itemCount === 1
                    ? t("One item for today.")
                    : t("{count} items for today.", { count: itemCount })}
                {itemCount > 0 && lastResult.notified && <> {t("Sent to your notifications.")}</>}
              </p>
            )}
          </>
        ) : (
          <p className="import-form-summary">{t("Turn the digest on above to check it on demand.")}</p>
        )}
      </div>
    </div>
  );
}
