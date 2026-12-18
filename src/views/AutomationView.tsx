import { useCallback, useEffect, useState } from "react";
import { Clock, Copy, Play, Plus, Trash2, Zap } from "lucide-react";
import { AutomationRuleForm } from "@/components/AutomationRuleForm";
import { EmptyState } from "@/components/EmptyState";
import {
  deleteAutomationRule,
  disableAutomationRule,
  duplicateAutomationRule,
  enableAutomationRule,
  exportAutomationRule,
  listAutomationRuleRuns,
  listAutomationRules,
  runDueScheduledRules,
  searchLibrary,
  testAutomationRule,
} from "@/lib/tauri";
import type { AutomationRule, AutomationRuleRun, AutomationRuleTestResult, SearchResult } from "@/types/media";
import { useI18n } from "@/i18n";
import { formatDateTime } from "@/lib/format";

const TRIGGER_LABELS: Record<string, string> = {
  media_imported: "Media imported",
  media_completed: "Media completed",
  rating_changed: "Rating changed",
  bookmark_created: "Bookmark added",
  favorited: "Favorite added",
  unfavorited: "Favorite removed",
  pinned: "Pinned",
  unpinned: "Unpinned",
  tag_added: "Tag added",
  journal_entry_created: "Journal entry added",
  note_created: "Note added",
  reply_added: "Reply added",
  snapshot_created: "Snapshot created",
  collection_changed: "Collection changed",
  schedule: "Scheduled",
};

function RuleTester({ ruleId }: { ruleId: number }) {
  const { t } = useI18n();
  const [query, setQuery] = useState("");
  const [results, setResults] = useState<SearchResult[]>([]);
  const [result, setResult] = useState<AutomationRuleTestResult | null>(null);

  async function handleSearch(value: string) {
    setQuery(value);
    setResult(null);
    if (value.trim().length < 2) {
      setResults([]);
      return;
    }
    setResults((await searchLibrary(value)) ?? []);
  }

  async function handleTest(mediaId: number) {
    setResult(await testAutomationRule(ruleId, mediaId));
    setResults([]);
    setQuery("");
  }

  return (
    <div className="automation-tester">
      <input
        className="input"
        placeholder={t("Test against a media item, search by title")}
        value={query}
        onChange={(e) => handleSearch(e.target.value)}
      />
      {results.length > 0 && (
        <ul className="topbar-search-results">
          {results.slice(0, 5).map((item) => (
            <li key={item.media_id}>
              <button onClick={() => handleTest(item.media_id)}>{item.title}</button>
            </li>
          ))}
        </ul>
      )}
      {result && (
        <p className={result.would_match ? "automation-test-match" : "muted"}>
          {result.would_match
            ? t("Would run {count} actions.", { count: result.would_perform.length })
            : t("Conditions would not match this item.")}
        </p>
      )}
    </div>
  );
}

function RuleCard({
  rule,
  onChanged,
}: {
  rule: AutomationRule;
  onChanged: () => void;
}) {
  const { t } = useI18n();
  const [testing, setTesting] = useState(false);

  async function handleToggle() {
    if (rule.enabled) await disableAutomationRule(rule.id);
    else await enableAutomationRule(rule.id);
    onChanged();
  }

  async function handleDuplicate() {
    await duplicateAutomationRule(rule.id);
    onChanged();
  }

  async function handleDelete() {
    await deleteAutomationRule(rule.id);
    onChanged();
  }

  async function handleExport() {
    const exported = await exportAutomationRule(rule.id);
    if (!exported) return;
    await navigator.clipboard.writeText(JSON.stringify(exported, null, 2));
  }

  return (
    <li className="automation-rule-card card">
      <div className="automation-rule-header">
        <label className="notification-settings-toggle">
          <input type="checkbox" checked={rule.enabled} onChange={handleToggle} />
          <strong>{rule.name}</strong>
        </label>
        <span className="chip">{rule.priority}</span>
      </div>

      <p className="muted">
        {t(TRIGGER_LABELS[rule.trigger] ?? rule.trigger)}
        {rule.conditions.length > 0 && (
          <span>
            {" · "}
            {rule.conditions.length === 1
              ? t("1 condition")
              : t("{count} conditions", { count: rule.conditions.length })}
          </span>
        )}
        <span>
          {" · "}
          {rule.actions.length === 1 ? t("1 action") : t("{count} actions", { count: rule.actions.length })}
        </span>
        {rule.last_run_at && (
          <span> · {t("last ran {date}", { date: formatDateTime(rule.last_run_at) })}</span>
        )}
      </p>
      {rule.description && <p className="muted">{rule.description}</p>}

      <div className="automation-rule-actions">
        {rule.trigger !== "schedule" && (
          <button className="btn-text" onClick={() => setTesting((v) => !v)}>
            <Play size={13} /> {t("Test")}
          </button>
        )}
        <button className="btn-text" onClick={handleDuplicate}>
          <Copy size={13} /> {t("Duplicate")}
        </button>
        <button className="btn-text" onClick={handleExport}>
          {t("Export")}
        </button>
        <button className="btn-text" onClick={handleDelete}>
          <Trash2 size={13} /> {t("Delete")}
        </button>
      </div>

      {testing && <RuleTester ruleId={rule.id} />}
    </li>
  );
}

/** Every rule follows the same shape: a trigger, some conditions, and
 * the actions to run. This view is the rule library: create, test,
 * enable or disable, and see what actually ran. */
export function AutomationView() {
  const { t } = useI18n();
  const [rules, setRules] = useState<AutomationRule[]>([]);
  const [runs, setRuns] = useState<AutomationRuleRun[]>([]);
  const [creating, setCreating] = useState(false);
  const [loading, setLoading] = useState(true);
  const [checkingSchedule, setCheckingSchedule] = useState(false);

  const refresh = useCallback(() => {
    listAutomationRules().then((result) => setRules(result ?? []));
    listAutomationRuleRuns({ limit: 20 }).then((result) => {
      setRuns(result ?? []);
      setLoading(false);
    });
  }, []);

  useEffect(() => {
    refresh();
  }, [refresh]);

  function handleSaved() {
    setCreating(false);
    refresh();
  }

  async function handleCheckSchedule() {
    setCheckingSchedule(true);
    await runDueScheduledRules();
    setCheckingSchedule(false);
    refresh();
  }

  const hasScheduledRules = rules.some((rule) => rule.trigger === "schedule");

  if (loading) return null;

  return (
    <div className="automation-view">
      <div className="automation-view-header">
        <p className="view-subheading">
          {t(
            "Rules that quietly handle the small, repetitive work for you: tagging, pinning, collecting. Nothing here interrupts you, and every run is logged below. Scheduled rules are also checked every 15 minutes while Dorwy is open.",
          )}
        </p>
        <div className="stacked-form-inline">
          {hasScheduledRules && (
            <button className="btn btn-secondary" disabled={checkingSchedule} onClick={handleCheckSchedule}>
              <Clock size={14} /> {checkingSchedule ? t("Checking...") : t("Check scheduled rules now")}
            </button>
          )}
          {!creating && (
            <button className="btn btn-primary" onClick={() => setCreating(true)}>
              <Plus size={14} /> {t("New rule")}
            </button>
          )}
        </div>
      </div>

      {creating && (
        <AutomationRuleForm onSaved={handleSaved} onCancel={() => setCreating(false)} />
      )}

      {rules.length === 0 && !creating ? (
        <EmptyState
          icon={Zap}
          title={t("No automation rules yet")}
          description={t(
            "Create one to have Dorwy react to things automatically, like pinning whatever you favorite or tagging anything rated 9 or above.",
          )}
        />
      ) : (
        <ul className="automation-rule-list">
          {rules.map((rule) => (
            <RuleCard key={rule.id} rule={rule} onChanged={refresh} />
          ))}
        </ul>
      )}

      {runs.length > 0 && (
        <div className="automation-history">
          <h2 className="view-subheading">{t("Recent activity")}</h2>
          <ul className="note-list">
            {runs.map((run) => (
              <li key={run.id} className="automation-run-row">
                <span>
                  <strong>{run.rule_name}</strong>{" "}
                  <span className="muted">
                    · {t(TRIGGER_LABELS[run.triggered_by] ?? run.triggered_by)} ·{" "}
                    {formatDateTime(run.executed_at)}
                  </span>
                </span>
                {run.error ? (
                  <span className="chip snapshot-diff-removed">{run.error}</span>
                ) : (
                  <span className="muted">
                    {run.actions_performed.length === 1
                      ? t("1 action ran")
                      : t("{count} actions ran", { count: run.actions_performed.length })}
                  </span>
                )}
              </li>
            ))}
          </ul>
        </div>
      )}
    </div>
  );
}
