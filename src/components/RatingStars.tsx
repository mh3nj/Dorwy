import { Star } from "lucide-react";
import { useState } from "react";
import { useI18n } from "@/i18n";

interface RatingStarsProps {
  /** Current rating on the app's 0–10 scale; null/undefined = un-rated. */
  value: number | null;
  /** When provided the control is interactive; when omitted it's display-only. */
  onChange?: (value: number) => void;
  size?: number;
}

/**
 * A 0–10 star rating on the same scale `add_rating` uses (every star is
 * one point, half-star steps displayed but click sets whole points).
 * Interactive mode previews on hover, commits on click, and supports
 * Left/Right arrow keys in half-point steps. In the Rankings view each
 * card carries one, so rating media never leaves the list.
 */
export function RatingStars({ value, onChange, size = 14 }: RatingStarsProps) {
  const { t } = useI18n();
  const [hover, setHover] = useState<number | null>(null);
  const shown = hover ?? value ?? 0;
  const interactive = typeof onChange === "function";

  function handleKeyDown(event: React.KeyboardEvent) {
    if (!interactive) return;
    const current = value ?? 0;
    if (event.key === "ArrowRight" || event.key === "ArrowUp") {
      event.preventDefault();
      event.stopPropagation();
      onChange!(Math.min(10, current + 0.5));
    } else if (event.key === "ArrowLeft" || event.key === "ArrowDown") {
      event.preventDefault();
      event.stopPropagation();
      onChange!(Math.max(0, current - 0.5));
    }
  }

  return (
    <span
      className={interactive ? "rating-stars is-interactive" : "rating-stars"}
      role={interactive ? "slider" : undefined}
      tabIndex={interactive ? 0 : undefined}
      aria-label={
        interactive
          ? t("Rating: {value} of 10", { value: value ?? 0 })
          : t("Rated {value} of 10", { value: value ?? 0 })
      }
      aria-valuemin={interactive ? 0 : undefined}
      aria-valuemax={interactive ? 10 : undefined}
      aria-valuenow={interactive ? value ?? 0 : undefined}
      onKeyDown={interactive ? handleKeyDown : undefined}
      onMouseLeave={interactive ? () => setHover(null) : undefined}
      onClick={(event) => {
        // Inside MediaCard the whole card is a <button>; don't open the detail view.
        event.stopPropagation();
      }}
    >
      {Array.from({ length: 10 }, (_, i) => {
        const starNumber = i + 1;
        // Half-point precision: a star lights when the rating reaches
        // its lower half (7.5 lights star 8's left half visually, // the fill-width trick below renders that honestly).
        const fillFraction = Math.max(0, Math.min(1, shown - i));
        return (
          <span
            key={starNumber}
            className="rating-stars-star"
            style={fillFraction > 0 && fillFraction < 1 ? { position: "relative" } : undefined}
            onMouseEnter={interactive ? () => setHover(starNumber) : undefined}
            onClick={
              interactive
                ? (event) => {
                    event.stopPropagation();
                    onChange!(starNumber === value ? 0 : starNumber);
                  }
                : undefined
            }
          >
            {fillFraction > 0 && (
              <span
                className="rating-stars-fill"
                style={{ width: `${fillFraction * 100}%` }}
              >
                <Star size={size} fill="currentColor" strokeWidth={1} aria-hidden="true" />
              </span>
            )}
            <Star
              size={size}
              fill={fillFraction >= 1 ? "currentColor" : "none"}
              strokeWidth={1}
              aria-hidden="true"
            />
          </span>
        );
      })}
      {interactive && <span className="rating-stars-value">{value ?? "-"}</span>}
    </span>
  );
}
