# Dorwy: Privacy & Offline-First Media Manager

A local-first personal media archive and knowledge engine for collectors,
researchers, and anyone who prefers their library to stay on their own disk.
Dorwy combines library indexing, timestamped journaling, bidirectional wiki
links, and deterministic automation in one desktop app, with no accounts, no
telemetry, and no outbound requests.

**Software Studio:** Dahgan ([dahgan.com](https://dahgan.com))  
**Lead Architect & Developer:** Mohsen Jafari ([mh3n.com](https://mh3n.com))  
**Brand Identity:** Parsegan Studio ([parsegan.com](https://parsegan.com))

---

## Quick Start

Requirements:

- Node.js 18+
- Rust 1.75+ (2021 edition) and the Tauri v2 toolchain for your platform
- Python 3.11+

```bash
git clone https://github.com/mh3nj/Dorwy.git
cd Dorwy

npm install
pip install -r backend/requirements.txt
python scripts/sync_bundle.py

npx tauri dev
```

`sync_bundle.py` stages `backend/` and `themes/` into `src-tauri/resources/`
before Tauri builds. `tauri.conf.json` runs it automatically on `tauri build`,
but not on `tauri dev`, so run it once after cloning and again after changes to
those directories.

Production builds:

```bash
npx tauri build   # .msi / .exe on Windows, .dmg on macOS, .deb/.AppImage on Linux
```

The web preview runs against the Express proxy instead of the Tauri shell:

```bash
npm run dev
```

First launch creates a library database under `$APPDATA/dorwy/libraries/`. Nothing
leaves that directory unless you export it.

---

## Features

**Private media vault.** Indexes nine media categories read-only, from movies
through podcasts. Files are tracked without being modified, and metadata
provenance is locked so imported values do not get silently overwritten.

**Knowledge graph and memory.** Bidirectional `[[wiki links]]`, an interactive
force-relaxed graph explorer, versioned notes, timestamped bookmarks, immutable
rating history, and "On This Day" reminders.

**Automation and health.** An event- and schedule-driven rules engine, a
background job queue, SQLite integrity and vacuum tools, and a Safe Mode
recovery path if a library fails to open.

**Mh3nj theme system.** 34 palettes across 17 light and dark families, generated
from VS Code token definitions, with live color customization and JSON export.

**Localization.** 1,107 keys with full parity across English, Farsi (RTL),
Arabic (RTL), German, Korean, Simplified Chinese, and Japanese.

---

## Architecture

Dorwy is a three-tier desktop app with a thin native shell.

**Presentation tier.** React 18, TypeScript 5.6, and CSS custom properties.
19 views, 30 modular components, a live SVG knowledge graph, and RTL/LTR
typography across seven languages.

**Desktop shell and bridge.** A Tauri v2 host written in Rust handles tray
behavior, per-user startup registration, scoped asset protocols, and 329 typed
IPC commands. An Express/Node proxy mirrors the same interface for browser
preview.

**Domain engine.** A Python 3.11 core of 42 services backed by SQLite with FTS5
full-text indexes and 13 versioned schema migrations.

UI actions call typed RPC commands in `src/lib/tauri.ts`. Those are routed
through the Rust `commands.rs` layer, or through Express `/api/invoke` in web
mode, and land in `dorwy.cli`. Python services run each operation inside a
transaction, refresh FTS5 indexes, evaluate automation triggers, and return
structured state to React.

---

## Stack

| Layer | Technology |
| --- | --- |
| Languages | TypeScript, Rust (2021), Python 3.11, SQL |
| Frontend | React 18, Vite 5, `lucide-react` |
| Shell | Tauri v2, Express |
| Storage | SQLite, WAL mode, FTS5, 13 migrations |
| Tooling | Mh3nj Token Compiler (34 JSON palettes), AST i18n parity checker, command wiring validator |

---

## Algorithms

**Knowledge graph layout.** Nodes are initialized on concentric entity rings,
then refined over 65 iterations of deterministic spring attraction and pairwise
repulsion. The result renders as SVG with no graph library dependency.

**FTS5 prefix search.** Real-time wildcard matching on the trailing token across
titles, aliases, notes, quotes, tags, and credits, with each result attributing
the field that matched.

**Token compilation.** `build_vscode_themes.mjs` extracts workbench keys through
a priority cascade, mapping over 200 VS Code keys onto 16 semantic UI tokens per
palette.

---

## Performance

- Graph hydration batches related records in groups of six concurrent requests
  to keep the IPC channel from becoming a bottleneck.
- Theme switching does not trigger a React re-render. It swaps root CSS custom
  properties and recomputes accents with `color-mix()`.
- The SQLite query planner is kept current with `ANALYZE`, space is reclaimed
  with `VACUUM`, and read and search timings are exposed as live telemetry in
  Diagnostics.

---

## Security and Privacy

- **Fully local.** No telemetry, no cloud accounts, no outbound tracking of any
  kind.
- **Scoped runtime.** The Tauri asset protocol is limited to
  `$APPDATA/libraries/*`, and plugins are gated behind explicit permissions.
- **Portable by design.** The schema is plain SQLite, and Archive Mode exports
  human-readable Markdown with artwork.

---

## Compatibility

- **OS:** Windows 10/11 (MSI, NSIS), macOS, Linux
- **Runtimes:** Tauri v2 WebView2, WKWebView, WebKitGTK, and current desktop browsers
- **Locales:** LTR (`en`, `de`, `ko`, `zh`, `ja`) and RTL (`fa`, `ar`)

---

## Engineering Notes

Build verification covers command wiring (329 signatures), AST-based i18n
checks (0 missing keys out of 1,107), 59 Python test modules (799 tests, all
passing), strict TypeScript and Vite builds, and Tauri v2 packaging through
`sync_bundle.py`.

The harder bugs and how they were resolved are documented in
[docs/ENGINEERING.md](docs/ENGINEERING.md). That file covers the trash purge
over-count, the Windows-only registry calls that broke non-Windows builds, the
`startup_behavior` and `set_window_setting` coercion drift, and the dropped
camelCase payload in `update_automation_rule`.

---

## Contributing

See [CONTRIBUTING.md](CONTRIBUTING.md) for setup, commands, tests, code style,
and pull request guidelines.

---

## License

Released under the terms in [LICENSE](LICENSE).

---

## Screenshots

<table>
  <tbody>
    <tr>
      <td align="center" valign="top">
        <a href="docs/screenshots/Home.png"><img src="docs/screenshots/Home.png" alt="Home screen" width="320"></a><br>
        <sub><b>Home</b></sub>
      </td>
      <td align="center" valign="top">
        <a href="docs/screenshots/Library.png"><img src="docs/screenshots/Library.png" alt="Library view" width="320"></a><br>
        <sub><b>Library</b></sub>
      </td>
    </tr>
    <tr>
      <td align="center" valign="top">
        <a href="docs/screenshots/KnowledgeGraph.png"><img src="docs/screenshots/KnowledgeGraph.png" alt="Knowledge graph view" width="320"></a><br>
        <sub><b>Knowledge Graph</b></sub>
      </td>
      <td align="center" valign="top">
        <a href="docs/screenshots/Item.png"><img src="docs/screenshots/Item.png" alt="Item detail view" width="320"></a><br>
        <sub><b>Item</b></sub>
      </td>
    </tr>
    <tr>
      <td align="center" valign="top">
        <a href="docs/screenshots/Statistics.png"><img src="docs/screenshots/Statistics.png" alt="Statistics view" width="320"></a><br>
        <sub><b>Statistics</b></sub>
      </td>
      <td align="center" valign="top">
        <a href="docs/screenshots/automation.png"><img src="docs/screenshots/automation.png" alt="Automation view" width="320"></a><br>
        <sub><b>Automation</b></sub>
      </td>
    </tr>
    <tr>
      <td align="center" valign="top">
        <a href="docs/screenshots/Settings1.png"><img src="docs/screenshots/Settings1.png" alt="Settings page 1" width="320"></a><br>
        <sub><b>Settings 1</b></sub>
      </td>
      <td align="center" valign="top">
        <a href="docs/screenshots/Settings2.png"><img src="docs/screenshots/Settings2.png" alt="Settings page 2" width="320"></a><br>
        <sub><b>Settings 2</b></sub>
      </td>
    </tr>
    <tr>
      <td align="center" valign="top">
        <a href="docs/screenshots/Themes1.png"><img src="docs/screenshots/Themes1.png" alt="Themes page 1" width="320"></a><br>
        <sub><b>Themes 1</b></sub>
      </td>
      <td align="center" valign="top">
        <a href="docs/screenshots/Themes2.png"><img src="docs/screenshots/Themes2.png" alt="Themes page 2" width="320"></a><br>
        <sub><b>Themes 2</b></sub>
      </td>
    </tr>
  </tbody>
</table>