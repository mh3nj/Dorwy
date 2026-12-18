import { History } from "lucide-react";
import { useEffect, useState } from "react";
import { listAnniversaries } from "@/lib/tauri";
import { mediaTypeLabel } from "@/lib/format";
import { useI18n } from "@/i18n";
import type { Anniversary } from "@/types/media";

const ACTION_PHRASING: Record<string, string> = {
  added: "added to your library",
  watched: "watched",
  completed: "finished",
  favorited: "favorited",
};

interface OnThisDayProps {
  onSelectMedia: (mediaId: number) => void;
  initialHits?: Anniversary[];
}

export function OnThisDay({ onSelectMedia, initialHits }: OnThisDayProps) {
  const { t } = useI18n();
  const [hits, setHits] = useState<Anniversary[]>(initialHits ?? []);

  useEffect(() => {
    if (initialHits) {
      setHits(initialHits);
      return;
    }
    listAnniversaries().then((result) => setHits(result ?? []));
  }, [initialHits]);

  if (hits.length === 0) return null;

  return (
    <section className="section-row on-this-day">
      <div className="section-row-head">
        <div className="section-row-heading-wrap">
          <History size={15} />
          <h2 className="section-row-title">{t("On this day")}</h2>
        </div>
      </div>
      <ul className="on-this-day-list">
        {hits.map((hit) => (
          <li key={hit.id}>
            <button className="on-this-day-row" onClick={() => onSelectMedia(hit.media_id)}>
              <span>
                <strong>{hit.title}</strong>{" "}
                <span className="muted">
                  · {mediaTypeLabel(hit.media_type)} · {t(ACTION_PHRASING[hit.action] ?? hit.action)}
                </span>
              </span>
              <span className="on-this-day-years">
                {hit.years_ago === 1
                  ? t("1 year ago")
                  : t("{years} years ago", { years: hit.years_ago })}
              </span>
            </button>
          </li>
        ))}
      </ul>
    </section>
  );
}
