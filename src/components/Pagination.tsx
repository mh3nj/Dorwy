import { ChevronLeft, ChevronRight } from "lucide-react";
import { useEffect, useState } from "react";
import { useI18n } from "@/i18n";

interface PaginationProps {
  page: number;
  totalPages: number;
  onChange: (page: number) => void;
}

/**
 * The pager under every paged grid: previous/next arrows, a window of
 * numbered pages, and a "Go to page" field for jumping straight to a
 * known page number in a big library. Numbers appear as text buttons
 * so they pick up the app's own button styling.
 */
export function Pagination({ page, totalPages, onChange }: PaginationProps) {
  const { t } = useI18n();
  const [jumpDraft, setJumpDraft] = useState(String(page));

  // Keep the field honest when the page changes from the arrows.
  useEffect(() => {
    setJumpDraft(String(page));
  }, [page]);

  if (totalPages <= 1) return null;

  // A small window of page numbers around the current one, with the
  // first and last page always reachable.
  const windowSize = 5;
  let start = Math.max(1, page - Math.floor(windowSize / 2));
  const end = Math.min(totalPages, start + windowSize - 1);
  start = Math.max(1, end - windowSize + 1);
  const numbers: number[] = [];
  for (let p = start; p <= end; p++) numbers.push(p);

  function submitJump() {
    const parsed = Number.parseInt(jumpDraft, 10);
    if (Number.isNaN(parsed)) return;
    const clamped = Math.min(totalPages, Math.max(1, parsed));
    if (clamped !== page) onChange(clamped);
    else setJumpDraft(String(page));
  }

  return (
    <nav className="pagination" aria-label={t("Pagination")}>
      <button
        className="pagination-arrow"
        aria-label={t("Previous page")}
        disabled={page <= 1}
        onClick={() => onChange(page - 1)}
      >
        <ChevronLeft size={15} />
      </button>

      {start > 1 && (
        <>
          <button className={page === 1 ? "pagination-page is-current" : "pagination-page"} onClick={() => onChange(1)}>
            1
          </button>
          {start > 2 && <span className="pagination-ellipsis">…</span>}
        </>
      )}

      {numbers.map((p) => (
        <button
          key={p}
          className={p === page ? "pagination-page is-current" : "pagination-page"}
          aria-current={p === page ? "page" : undefined}
          onClick={() => onChange(p)}
        >
          {p}
        </button>
      ))}

      {end < totalPages && (
        <>
          {end < totalPages - 1 && <span className="pagination-ellipsis">…</span>}
          <button
            className={page === totalPages ? "pagination-page is-current" : "pagination-page"}
            onClick={() => onChange(totalPages)}
          >
            {totalPages}
          </button>
        </>
      )}

      <button
        className="pagination-arrow"
        aria-label={t("Next page")}
        disabled={page >= totalPages}
        onClick={() => onChange(page + 1)}
      >
        <ChevronRight size={15} />
      </button>

      <span className="pagination-jump">
        <label className="pagination-jump-label" htmlFor="pagination-jump-input">
          {t("Page")}
        </label>
        <input
          id="pagination-jump-input"
          className="input pagination-jump-input"
          type="number"
          min={1}
          max={totalPages}
          value={jumpDraft}
          onChange={(event) => setJumpDraft(event.target.value)}
          onKeyDown={(event) => {
            if (event.key === "Enter") submitJump();
          }}
          onBlur={submitJump}
          aria-label={t("Go to page (1–{total})", { total: totalPages })}
        />
        <span className="pagination-jump-total">{t("of {total}", { total: totalPages })}</span>
      </span>
    </nav>
  );
}
