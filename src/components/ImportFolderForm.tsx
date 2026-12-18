import { useState, type FormEvent } from "react";
import { scanFolder } from "@/lib/tauri";
import { useI18n } from "@/i18n";
import type { MediaType } from "@/types/media";

const MEDIA_TYPE_OPTIONS: { value: MediaType; label: string }[] = [
  { value: "movie", label: "Movies" },
  { value: "tv_series", label: "Series" },
  { value: "anime", label: "Anime" },
  { value: "animation", label: "Animation" },
  { value: "documentary", label: "Documentaries" },
  { value: "course", label: "Courses" },
  { value: "music", label: "Music" },
  { value: "audiobook", label: "Audiobooks" },
  { value: "podcast", label: "Podcasts" },
];

interface ImportFolderFormProps {
  onImported: () => void;
}

/**
 * A plain path input rather than a native folder picker, wiring up
 * `tauri-plugin-dialog` for a real "Browse..." button is a natural
 * next step (noted in docs/ARCHITECTURE.md) that only touches this
 * one component.
 */
export function ImportFolderForm({ onImported }: ImportFolderFormProps) {
  const { t } = useI18n();
  const [path, setPath] = useState("");
  const [mediaType, setMediaType] = useState<MediaType>("movie");
  const [busy, setBusy] = useState(false);
  const [summary, setSummary] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (!path.trim()) return;

    setBusy(true);
    setError(null);
    setSummary(null);

    const result = await scanFolder(path.trim(), mediaType);
    setBusy(false);

    if (!result) {
      setError(
        t(
          "Couldn't reach the Dorwy backend. Make sure you're running the full Tauri app, not just the Vite dev server in a browser tab.",
        ),
      );
      return;
    }

    setSummary(
      result.skipped_existing > 0
        ? t("Added {added} to the library. {skipped} were already there.", {
            added: result.added,
            skipped: result.skipped_existing,
          })
        : t("Added {added} to the library.", { added: result.added }),
    );
    onImported();
  }

  return (
    <form className="import-form" onSubmit={handleSubmit}>
      <div className="import-form-row">
        <input
          className="input"
          type="text"
          placeholder={t("/absolute/path/to/a/folder")}
          dir="ltr"
          value={path}
          onChange={(event) => setPath(event.target.value)}
        />
        <select
          className="input import-form-select"
          value={mediaType}
          onChange={(event) => setMediaType(event.target.value as MediaType)}
        >
          {MEDIA_TYPE_OPTIONS.map((option) => (
            <option key={option.value} value={option.value}>
              {t(option.label)}
            </option>
          ))}
        </select>
        <button className="btn btn-primary" type="submit" disabled={busy || !path.trim()}>
          {busy ? t("Scanning...") : t("Scan folder")}
        </button>
      </div>
      {summary && <p className="import-form-summary">{summary}</p>}
      {error && <p className="import-form-error">{error}</p>}
    </form>
  );
}
