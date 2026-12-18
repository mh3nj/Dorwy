/**
 * Matches a browser `KeyboardEvent` against a Dorwy shortcut string like
 * `"Ctrl+Shift+P"` (the format `backend/dorwy/shortcuts/service.py`'s
 * `DEFAULT_SHORTCUTS` and `get_shortcuts()` use).
 *
 * Part 10 (KEYBOARD SHORTCUTS): "Users may customize shortcuts", this
 * is the one place that has to actually interpret those strings against
 * real key events, so every other component just calls
 * {@link matchesCombo} rather than re-parsing combo strings itself.
 */

const MODIFIER_KEYS = new Set(["ctrl", "control", "shift", "alt", "option", "meta", "cmd", "command"]);

function normalizeKeyToken(token: string): string {
  const lower = token.trim().toLowerCase();
  if (lower === "control") return "ctrl";
  if (lower === "option") return "alt";
  if (lower === "cmd" || lower === "command") return "meta";
  return lower;
}

/** True if `event` matches a combo string such as `"Ctrl+K"` or `"Ctrl+Shift+P"`. */
export function matchesCombo(event: KeyboardEvent, combo: string): boolean {
  const tokens = combo.split("+").map(normalizeKeyToken).filter(Boolean);
  if (tokens.length === 0) return false;

  const wantsCtrl = tokens.includes("ctrl");
  const wantsShift = tokens.includes("shift");
  const wantsAlt = tokens.includes("alt");
  const wantsMeta = tokens.includes("meta");
  const keyToken = tokens.find((token) => !MODIFIER_KEYS.has(token));
  if (!keyToken) return false;

  // Ctrl and Meta are treated as interchangeable "primary modifier" so
  // the same shortcut profile works on both Windows/Linux and macOS
  // without a separate combo per platform.
  const primaryPressed = event.ctrlKey || event.metaKey;
  const primaryWanted = wantsCtrl || wantsMeta;

  if (primaryWanted !== primaryPressed) return false;
  if (wantsShift !== event.shiftKey) return false;
  if (wantsAlt !== event.altKey) return false;

  return event.key.toLowerCase() === keyToken;
}

/** True if `event` matches any of the given combos (some actions have more than one, e.g. the palette opener). */
export function matchesAnyCombo(event: KeyboardEvent, combos: (string | undefined)[]): boolean {
  return combos.some((combo) => combo !== undefined && matchesCombo(event, combo));
}
