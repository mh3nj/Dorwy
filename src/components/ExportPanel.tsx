import { useState, type FormEvent } from "react";
import { Download } from "lucide-react";
import { exportMediaKnowledgeToFile } from "@/lib/tauri";
import { useI18n } from "@/i18n";
import type { ExportFormat } from "@/types/media";

interface ExportPanelProps {
  mediaId: number;
}

/**
 * Part 7: EXPORT, "The exported files should remain readable without
 * Dorwy." Notes, journal entries, memories, and quotes all render into
 * one self-contained file. A plain target path for now, same reasoning
 * as ArtworkPanel: no native save dialog wired in yet (see
 * docs/ARCHITECTURE.md).
 */
export function ExportPanel({ mediaId }: ExportPanelProps) {
  const { t } = useI18n();
  const [format, setFormat] = useState<ExportFormat>("markdown");
  const [targetPath, setTargetPath] = useState("");
  const [busy, setBusy] = useState(false);
  const [result, setResult] = useState<string | null>(null);

  async function handleExport(event: FormEvent) {
    event.preventDefault();
    const trimmed = targetPath.trim();
    if (!trimmed) return;

    setBusy(true);
    setResult(null);
    const written = await exportMediaKnowledgeToFile(mediaId, trimmed, format);
    setBusy(false);
    setResult(
      written
        ? t("Saved to {path}", { path: written })
        : t("Couldn't write that file. Check the path."),
    );
  }

  return (
    <form className="export-panel" onSubmit={handleExport}>
      <h3 className="view-subheading">{t("Export notes, journal, and quotes")}</h3>
      <div className="artwork-add-form">
        <select
          className="input"
          style={{ maxWidth: 160 }}
          value={format}
          onChange={(event) => setFormat(event.target.value as ExportFormat)}
        >
          <option value="markdown">Markdown</option>
          <option value="plain_text">{t("Plain text")}</option>
        </select>
        <input
          className="input"
          placeholder={t("/path/to/export.md")}
          dir="ltr"
          value={targetPath}
          onChange={(event) => setTargetPath(event.target.value)}
        />
        <button className="btn btn-secondary" type="submit" disabled={busy || !targetPath.trim()}>
          <Download size={13} /> {busy ? t("Exporting...") : t("Export")}
        </button>
      </div>
      {result && <p className="muted">{result}</p>}
    </form>
  );
}
