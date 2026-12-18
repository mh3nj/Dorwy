import { Merge, Star, Tag as TagIcon } from "lucide-react";
import { useCallback, useEffect, useState } from "react";
import { EmptyState } from "@/components/EmptyState";
import { useI18n } from "@/i18n";
import { LibraryView } from "@/views/LibraryView";
import { getTagInsights, listAllTags, listMediaByTag, mergeTags } from "@/lib/tauri";
import type { Tag, TagInsights } from "@/types/media";

interface TagsViewProps {
  selectedTagName: string | null;
  onSelectTag: (tagName: string | null) => void;
  onSelectMedia: (mediaId: number) => void;
}

function TagInsightsPanel({ insights }: { insights: TagInsights }) {
  const { t } = useI18n();
  return (
    <div className="card insights-section">
      <ul className="health-run-list">
        <li className="health-run-row">
          <span className="health-run-path">{t("Used on")}</span>
          <span className="muted">{t("{count} items", { count: insights.usage_count })}</span>
        </li>
        {insights.average_rating !== null && (
          <li className="health-run-row">
            <span className="health-run-path">{t("Average rating")}</span>
            <span className="muted">{insights.average_rating.toFixed(1)}</span>
          </li>
        )}
        {insights.related_tags.length > 0 && (
          <li className="health-run-row">
            <span className="health-run-path">{t("Often used with")}</span>
            <span className="muted">{insights.related_tags.map((tag) => tag.name).join(", ")}</span>
          </li>
        )}
        {insights.associated_genres.length > 0 && (
          <li className="health-run-row">
            <span className="health-run-path">{t("Common genres")}</span>
            <span className="muted">{insights.associated_genres.map((genre) => genre.name).join(", ")}</span>
          </li>
        )}
        {insights.associated_collections.length > 0 && (
          <li className="health-run-row">
            <span className="health-run-path">{t("Appears in collections")}</span>
            <span className="muted">
              {insights.associated_collections.map((collection) => collection.name).join(", ")}
            </span>
          </li>
        )}
      </ul>
    </div>
  );
}

/**
 * Tags are unlimited and user-created, shown as a simple cloud sized by
 * how often each one is used, so importance comes through size and
 * weight.
 *
 * The merge UI (`merge_tags` had no caller until now: pick a source,
 * then a target, and everything the source was tagging moves over) and
 * the Tag Insights panel both live here. Insights appear once a tag is
 * opened.
 */
export function TagsView({ selectedTagName, onSelectTag, onSelectMedia }: TagsViewProps) {
  const { t } = useI18n();
  const [tags, setTags] = useState<Tag[] | null>(null);
  const [mergeMode, setMergeMode] = useState(false);
  const [mergeSource, setMergeSource] = useState<Tag | null>(null);
  const [mergeTargetTag, setMergeTargetTag] = useState<Tag | null>(null);
  const [insights, setInsights] = useState<TagInsights | null>(null);

  const load = useCallback(async () => {
    const result = await listAllTags();
    setTags(result ?? []);
  }, []);

  useEffect(() => {
    load();
  }, [load]);

  useEffect(() => {
    if (selectedTagName === null || tags === null) {
      setInsights(null);
      return;
    }
    const tag = tags.find((t) => t.name === selectedTagName);
    if (!tag) return;
    getTagInsights(tag.id).then((result) => setInsights(result));
  }, [selectedTagName, tags]);

  function handleTagClick(tag: Tag) {
    if (!mergeMode) {
      onSelectTag(tag.name);
      return;
    }
    if (!mergeSource) {
      setMergeSource(tag);
    } else if (mergeSource.id === tag.id) {
      setMergeSource(null);
    } else {
      setMergeTargetTag(tag);
    }
  }

  async function confirmMerge() {
    if (!mergeSource || !mergeTargetTag) return;
    await mergeTags(mergeSource.id, mergeTargetTag.id);
    setMergeSource(null);
    setMergeTargetTag(null);
    setMergeMode(false);
    load();
  }

  function cancelMerge() {
    setMergeSource(null);
    setMergeTargetTag(null);
  }

  if (selectedTagName !== null) {
    return (
      <div>
        <button className="btn btn-secondary media-detail-back" onClick={() => onSelectTag(null)}>
          ← {t("All tags")}
        </button>
        {insights && <TagInsightsPanel insights={insights} />}
        <LibraryView
          title={selectedTagName}
          loader={() => listMediaByTag(selectedTagName)}
          emptyDescription={t("Tag media from its Tags tab on a media page.")}
          onSelectMedia={onSelectMedia}
        />
      </div>
    );
  }

  return (
    <div>
      <div className="view-header">
        <div>
          <h1 className="view-heading">{t("Tags")}</h1>
          <p className="view-subheading">
            {tags === null ? t("Loading...") : t("{count} tags", { count: tags.length })}
          </p>
        </div>
        {tags !== null && tags.length > 1 && (
          <button
            className={mergeMode ? "btn btn-primary" : "btn btn-secondary"}
            onClick={() => {
              setMergeMode((v) => !v);
              cancelMerge();
            }}
          >
            <Merge size={14} /> {mergeMode ? t("Cancel merge") : t("Merge tags")}
          </button>
        )}
      </div>

      {mergeMode && (
        <p className="muted">
          {!mergeSource
            ? t("Pick the tag you want to merge away.")
            : t("Merging “{name}”. Now pick the tag to merge it into.", { name: mergeSource.name })}
        </p>
      )}

      {mergeTargetTag && mergeSource && (
        <div className="import-form-row">
          <p className="import-form-summary" style={{ flex: 1 }}>
            {t(
              "Merge “{source}” into “{target}”? Every item tagged “{source}” will be tagged “{target}” instead, and “{source}” will be removed.",
              { source: mergeSource.name, target: mergeTargetTag.name },
            )}
          </p>
          <button className="btn btn-primary" onClick={confirmMerge}>
            {t("Confirm merge")}
          </button>
          <button className="btn-text" onClick={cancelMerge}>
            {t("Cancel")}
          </button>
        </div>
      )}

      {tags !== null && tags.length === 0 && (
        <EmptyState
          icon={TagIcon}
          title={t("No tags yet")}
          description={t(
            "Tags work like folders that don't fight each other. One item can carry as many as you like.",
          )}
        />
      )}

      {tags !== null && tags.length > 0 && (
        <div className="tag-cloud">
          {tags.map((tag) => (
            <button
              key={tag.id}
              className="tag-pill"
              data-active={mergeSource?.id === tag.id || mergeTargetTag?.id === tag.id}
              onClick={() => handleTagClick(tag)}
            >
              {mergeSource?.id === tag.id && <Star size={11} />}
              {tag.name}
              <span className="tag-pill-count">{tag.usage_count ?? 0}</span>
            </button>
          ))}
        </div>
      )}
    </div>
  );
}
