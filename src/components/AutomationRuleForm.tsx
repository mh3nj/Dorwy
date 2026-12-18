import { useState, type FormEvent } from "react";
import { Plus, Trash2 } from "lucide-react";
import { createAutomationRule, updateAutomationRule } from "@/lib/tauri";
import { useI18n } from "@/i18n";
import type {
  AutomationAction,
  AutomationActionType,
  AutomationCondition,
  AutomationRule,
  AutomationTrigger,
  ConditionField,
} from "@/types/media";

const TRIGGER_OPTIONS: [AutomationTrigger, string][] = [
  ["media_imported", "Media imported"],
  ["media_completed", "Media completed"],
  ["rating_changed", "Rating changed"],
  ["bookmark_created", "Bookmark added"],
  ["favorited", "Favorite added"],
  ["unfavorited", "Favorite removed"],
  ["pinned", "Item pinned"],
  ["unpinned", "Item unpinned"],
  ["tag_added", "Tag added"],
  ["journal_entry_created", "Journal entry added"],
  ["note_created", "Note added"],
  ["reply_added", "Reply added"],
  ["snapshot_created", "Snapshot created"],
  ["collection_changed", "Added to a collection"],
  ["schedule", "On a schedule"],
];

const CONDITION_FIELD_OPTIONS: [ConditionField, string][] = [
  ["media_type", "Media type"],
  ["rating", "Rating"],
  ["genre", "Genre"],
  ["collection", "Collection"],
  ["tag", "Tag"],
  ["language", "Language"],
  ["country", "Country"],
  ["runtime_seconds", "Runtime (seconds)"],
  ["year", "Year"],
  ["completed", "Completed"],
  ["favorite", "Favorite"],
  ["pinned", "Pinned"],
];

const NUMERIC_FIELDS = new Set<ConditionField>(["rating", "runtime_seconds", "year"]);
const BOOLEAN_FIELDS = new Set<ConditionField>(["completed", "favorite", "pinned"]);

// Only actions that make sense outside "this specific action button was
// clicked on this specific media item", everything below takes a
// media_id automatically from whatever triggered the rule.
const ACTION_TYPE_OPTIONS: [AutomationActionType, string][] = [
  ["add_tag", "Add tag"],
  ["remove_tag", "Remove tag"],
  ["add_collection", "Add to collection"],
  ["remove_collection", "Remove from collection"],
  ["create_bookmark", "Create bookmark"],
  ["create_timeline_event", "Create timeline event"],
  ["create_notification", "Send a notification"],
  ["set_favorite", "Set favorite"],
  ["set_pinned", "Set pinned"],
  ["set_archived", "Set archived"],
  ["set_hidden", "Set hidden"],
  ["create_journal_entry", "Create journal entry"],
  ["create_snapshot", "Create snapshot"],
  ["create_note", "Create note"],
  ["mark_metadata_verified", "Mark metadata field verified"],
];

// A schedule-triggered rule isn't about one specific media item, so it
// can only send a notification (see automation/service.py's
// SCHEDULE_SAFE_ACTION_TYPES).
const SCHEDULE_SAFE_ACTIONS = new Set<AutomationActionType>(["create_notification"]);

const EDITABLE_METADATA_FIELDS = [
  "title",
  "original_title",
  "sort_title",
  "description",
  "release_date",
  "runtime_seconds",
  "language",
  "country",
  "poster_path",
  "backdrop_path",
];

// Display names only, the option value sent to the backend stays the
// raw field identifier above.
const METADATA_FIELD_LABELS: Record<string, string> = {
  title: "Title",
  original_title: "Original title",
  sort_title: "Sort title",
  description: "Description",
  release_date: "Release date",
  runtime_seconds: "Runtime (seconds)",
  language: "Language",
  country: "Country",
  poster_path: "Poster",
  backdrop_path: "Backdrop",
};

function defaultActionFor(type: AutomationActionType): AutomationAction {
  switch (type) {
    case "add_tag":
    case "remove_tag":
      return { type, tag_name: "" };
    case "add_collection":
    case "remove_collection":
      return { type, collection_id: 0 };
    case "create_bookmark":
      return { type, name: "", timestamp_seconds: 0 };
    case "create_timeline_event":
      return { type, event_type: "milestone" };
    case "create_notification":
      return { type, title: "", body: "", category: "history_events", priority: "normal" };
    case "set_favorite":
    case "set_pinned":
    case "set_archived":
    case "set_hidden":
      return { type, value: true };
    case "create_journal_entry":
    case "create_note":
      return { type, content: "" };
    case "create_snapshot":
      return { type, label: "" };
    case "mark_metadata_verified":
      return { type, field_name: "title" };
    default:
      return { type };
  }
}

function ActionFields({ action, onChange }: { action: AutomationAction; onChange: (next: AutomationAction) => void }) {
  const { t } = useI18n();
  const set = (key: string, value: unknown) => onChange({ ...action, [key]: value });

  switch (action.type) {
    case "add_tag":
    case "remove_tag":
      return (
        <input
          className="input"
          placeholder={t("Tag name")}
          value={String(action.tag_name ?? "")}
          onChange={(e) => set("tag_name", e.target.value)}
        />
      );
    case "add_collection":
    case "remove_collection":
      return (
        <input
          className="input"
          type="number"
          placeholder={t("Collection ID")}
          value={Number(action.collection_id ?? 0)}
          onChange={(e) => set("collection_id", Number(e.target.value))}
        />
      );
    case "create_bookmark":
      return (
        <>
          <input
            className="input"
            placeholder={t("Name (optional)")}
            value={String(action.name ?? "")}
            onChange={(e) => set("name", e.target.value)}
          />
          <input
            className="input"
            type="number"
            placeholder={t("Timestamp (seconds)")}
            value={Number(action.timestamp_seconds ?? 0)}
            onChange={(e) => set("timestamp_seconds", Number(e.target.value))}
          />
        </>
      );
    case "create_timeline_event":
      return (
        <input
          className="input"
          placeholder={t("Event type")}
          value={String(action.event_type ?? "")}
          onChange={(e) => set("event_type", e.target.value)}
        />
      );
    case "create_notification":
      return (
        <>
          <input
            className="input"
            placeholder={t("Title")}
            value={String(action.title ?? "")}
            onChange={(e) => set("title", e.target.value)}
          />
          <input
            className="input"
            placeholder={t("Body (optional)")}
            value={String(action.body ?? "")}
            onChange={(e) => set("body", e.target.value)}
          />
        </>
      );
    case "set_favorite":
    case "set_pinned":
    case "set_archived":
    case "set_hidden":
      return (
        <label className="notification-settings-toggle">
          <input
            type="checkbox"
            checked={Boolean(action.value ?? true)}
            onChange={(e) => set("value", e.target.checked)}
          />
          {t("On")}
        </label>
      );
    case "create_journal_entry":
    case "create_note":
      return (
        <input
          className="input"
          placeholder={t("Content")}
          value={String(action.content ?? "")}
          onChange={(e) => set("content", e.target.value)}
        />
      );
    case "create_snapshot":
      return (
        <input
          className="input"
          placeholder={t("Label (optional)")}
          value={String(action.label ?? "")}
          onChange={(e) => set("label", e.target.value)}
        />
      );
    case "mark_metadata_verified":
      return (
        <select className="input" value={String(action.field_name ?? "")} onChange={(e) => set("field_name", e.target.value)}>
          {EDITABLE_METADATA_FIELDS.map((field) => (
            <option key={field} value={field}>
              {t(METADATA_FIELD_LABELS[field] ?? field)}
            </option>
          ))}
        </select>
      );
    default:
      return null;
  }
}

interface AutomationRuleFormProps {
  existing?: AutomationRule;
  onSaved: () => void;
  onCancel: () => void;
}

/** Part 9: AUTOMATION LIBRARY / RULE INTERFACE, "Simple interface, no
 * programming required." Every condition and action here is a
 * dropdown-and-fields row, never a code box. */
export function AutomationRuleForm({ existing, onSaved, onCancel }: AutomationRuleFormProps) {
  const { t } = useI18n();
  const [name, setName] = useState(existing?.name ?? "");
  const [description, setDescription] = useState(existing?.description ?? "");
  const [trigger, setTrigger] = useState<AutomationTrigger>(existing?.trigger ?? "media_completed");
  const [frequency, setFrequency] = useState<"daily" | "weekly" | "monthly" | "yearly">(
    existing?.trigger_config?.frequency ?? "weekly",
  );
  const [priority, setPriority] = useState(existing?.priority ?? "normal");
  const [conditions, setConditions] = useState<AutomationCondition[]>(existing?.conditions ?? []);
  const [actions, setActions] = useState<AutomationAction[]>(
    existing?.actions ?? [defaultActionFor("create_notification")],
  );
  const [saving, setSaving] = useState(false);

  const availableActions = trigger === "schedule" ? ACTION_TYPE_OPTIONS.filter(([kind]) => SCHEDULE_SAFE_ACTIONS.has(kind)) : ACTION_TYPE_OPTIONS;

  function addCondition() {
    setConditions((current) => [...current, { field: "media_type", operator: "equals", value: "" }]);
  }

  function updateCondition(index: number, next: Partial<AutomationCondition>) {
    setConditions((current) => current.map((c, i) => (i === index ? { ...c, ...next } : c)));
  }

  function removeCondition(index: number) {
    setConditions((current) => current.filter((_, i) => i !== index));
  }

  function addAction() {
    setActions((current) => [...current, defaultActionFor(availableActions[0][0])]);
  }

  function updateAction(index: number, next: AutomationAction) {
    setActions((current) => current.map((a, i) => (i === index ? next : a)));
  }

  function removeAction(index: number) {
    setActions((current) => current.filter((_, i) => i !== index));
  }

  async function handleSubmit(event: FormEvent) {
    event.preventDefault();
    setSaving(true);
    const input = {
      name,
      description: description || undefined,
      trigger,
      priority,
      conditions,
      actions,
      triggerConfig: trigger === "schedule" ? { frequency: frequency as "daily" | "weekly" | "monthly" | "yearly" } : undefined,
    };
    if (existing) {
      await updateAutomationRule(existing.id, input);
    } else {
      await createAutomationRule(input);
    }
    setSaving(false);
    onSaved();
  }

  return (
    <form className="automation-form card" onSubmit={handleSubmit}>
      <div className="stacked-form">
        <input
          className="input"
          placeholder={t("Rule name")}
          value={name}
          onChange={(e) => setName(e.target.value)}
          required
        />
        <input
          className="input"
          placeholder={t("Description (optional)")}
          value={description}
          onChange={(e) => setDescription(e.target.value)}
        />

        <div className="automation-row">
          <label>
            {t("When")}
            <select
              className="input"
              value={trigger}
              onChange={(e) => setTrigger(e.target.value as AutomationTrigger)}
            >
              {TRIGGER_OPTIONS.map(([value, label]) => (
                <option key={value} value={value}>
                  {t(label)}
                </option>
              ))}
            </select>
          </label>

          {trigger === "schedule" && (
            <label>
              {t("Frequency")}
              <select className="input" value={frequency} onChange={(e) => setFrequency(e.target.value as "daily" | "weekly" | "monthly" | "yearly")}>
                <option value="daily">{t("Daily")}</option>
                <option value="weekly">{t("Weekly")}</option>
                <option value="monthly">{t("Monthly")}</option>
                <option value="yearly">{t("Yearly")}</option>
              </select>
            </label>
          )}

          <label>
            {t("Priority")}
            <select className="input" value={priority} onChange={(e) => setPriority(e.target.value as typeof priority)}>
              <option value="low">{t("Low")}</option>
              <option value="normal">{t("Normal")}</option>
              <option value="high">{t("High")}</option>
              <option value="critical">{t("Critical")}</option>
            </select>
          </label>
        </div>
      </div>

      {trigger !== "schedule" && (
        <div className="automation-section">
          <h3 className="view-subheading">{t("Conditions (all must be true)")}</h3>
          {conditions.map((condition, index) => (
            <div className="automation-row" key={index}>
              <select
                className="input"
                value={condition.field}
                onChange={(e) => {
                  const field = e.target.value as ConditionField;
                  updateCondition(index, {
                    field,
                    operator: NUMERIC_FIELDS.has(field) ? "at_least" : "equals",
                    value: BOOLEAN_FIELDS.has(field) ? true : "",
                  });
                }}
              >
                {CONDITION_FIELD_OPTIONS.map(([value, label]) => (
                  <option key={value} value={value}>
                    {t(label)}
                  </option>
                ))}
              </select>

              {NUMERIC_FIELDS.has(condition.field) && (
                <select
                  className="input"
                  value={condition.operator}
                  onChange={(e) => updateCondition(index, { operator: e.target.value as "at_least" | "at_most" })}
                >
                  <option value="at_least">{t("at least")}</option>
                  <option value="at_most">{t("at most")}</option>
                </select>
              )}
              {!NUMERIC_FIELDS.has(condition.field) && <span className="muted">{t("is")}</span>}

              {BOOLEAN_FIELDS.has(condition.field) ? (
                <select
                  className="input"
                  value={String(condition.value)}
                  onChange={(e) => updateCondition(index, { value: e.target.value === "true" })}
                >
                  <option value="true">{t("Yes")}</option>
                  <option value="false">{t("No")}</option>
                </select>
              ) : (
                <input
                  className="input"
                  type={NUMERIC_FIELDS.has(condition.field) ? "number" : "text"}
                  value={String(condition.value)}
                  onChange={(e) =>
                    updateCondition(index, {
                      value: NUMERIC_FIELDS.has(condition.field) ? Number(e.target.value) : e.target.value,
                    })
                  }
                />
              )}

              <button type="button" className="icon-btn" onClick={() => removeCondition(index)} aria-label={t("Remove condition")}>
                <Trash2 size={14} />
              </button>
            </div>
          ))}
          <button type="button" className="btn-text" onClick={addCondition}>
            <Plus size={13} /> {t("Add condition")}
          </button>
        </div>
      )}

      <div className="automation-section">
        <h3 className="view-subheading">{t("Then")}</h3>
        {actions.map((action, index) => (
          <div className="automation-row" key={index}>
            <select
              className="input"
              value={action.type}
              onChange={(e) => updateAction(index, defaultActionFor(e.target.value as AutomationActionType))}
            >
              {availableActions.map(([value, label]) => (
                <option key={value} value={value}>
                  {t(label)}
                </option>
              ))}
            </select>
            <ActionFields action={action} onChange={(next) => updateAction(index, next)} />
            <button type="button" className="icon-btn" onClick={() => removeAction(index)} aria-label={t("Remove action")}>
              <Trash2 size={14} />
            </button>
          </div>
        ))}
        <button type="button" className="btn-text" onClick={addAction}>
          <Plus size={13} /> {t("Add action")}
        </button>
      </div>

      <div className="automation-row">
        <button className="btn btn-primary" type="submit" disabled={saving || !name || actions.length === 0}>
          {existing ? t("Save changes") : t("Create rule")}
        </button>
        <button className="btn btn-secondary" type="button" onClick={onCancel}>
          {t("Cancel")}
        </button>
      </div>
    </form>
  );
}
