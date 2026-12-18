# Contributing to Dorwy

Thanks for your interest in contributing. This document covers everything you
need to get a development environment running and submit changes.

## Ways to contribute

- Report bugs or request features through GitHub issues.
- Improve documentation.
- Add or fix tests.
- Submit code changes that follow the guidelines below.

## Development setup

Requirements:

- Node.js 18 or newer (LTS recommended)
- npm
- Python 3.11 or newer, with Pillow for icon generation
- Rust stable toolchain, plus the `windows-msvc` target for Windows builds

Clone the repository and install dependencies:

```bash
git clone https://github.com/mh3nj/Dorwy.git
cd Dorwy
npm install
pip install -r backend/requirements.txt
```

The repository is a single npm project with no workspaces.

## Everyday commands

From the project root:

```bash
npm run build                    # tsc typecheck + vite build
npm test                         # frontend unit tests (tsx --test)
npm run lint                     # lint checks
python scripts/sync_bundle.py    # stage backend/ and themes/ into src-tauri/resources/
python scripts/gen_icons.py      # regenerate src-tauri/icons/ from public/logo.png
```

For the desktop app:

```bash
npx tauri dev     # run the app in development mode
npx tauri build   # production build, MSI and NSIS on Windows
```

Run `sync_bundle.py` before `npx tauri dev` or `npx tauri build` whenever
anything under `backend/` or `themes/` has changed. Without it, the bundled
resources lag behind your working tree.

## Tests

- Frontend: `npm test`
- Rust: `cargo test`, run from inside `src-tauri/`
- Python: `python -m pytest backend/tests`

## Code style

- TypeScript: strict mode, no unused variables.
- Rust: `cargo fmt` and `cargo clippy` clean.
- Python: PEP 8.

## Pull request guidelines

1. Keep changes focused. One PR per feature or fix.
2. Update tests and docs for user-visible changes.
3. Make sure `npm run build`, `npm test`, and `cargo test` pass before opening
   the PR.
4. Fill in the PR template. Describe what changed and why.

## Reporting issues

Open a GitHub issue with steps to reproduce, expected and actual behavior, and
environment details (OS, app version, build type).

Report security vulnerabilities privately. Do not open a public issue for them.
Use GitHub's private vulnerability reporting on the repository if it is
enabled, or contact the maintainer through the address on their profile.