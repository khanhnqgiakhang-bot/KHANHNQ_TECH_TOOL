# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

@AGENTS.md

## Corrections / additions to AGENTS.md

- This **is** a git repo (`main`), and CI exists: `.github/workflows/release.yml` builds the EXE with PyInstaller (Python 3.11, `windows-latest`) on `v*` tags or manual dispatch, zips `khanh_tool/dist/KHANHNQ_TECH_TOOL/*` as `KHANHNQ_TECH_TOOL-<tag>-windows.zip`, and attaches it to a GitHub Release. Still no lint/test suite.
- Runtime is Python 3.9+ **stdlib only** — don't add third-party dependencies to the app (PyInstaller is build-only).
- App version lives in `khanh_tool/core/constants.py` (`APP_VERSION`, e.g. `v5.17.7-stable`); README states it too, keep both in sync when bumping.
- Manual build without `BUILD.bat` (from `khanh_tool\`):
  `python -m PyInstaller --workpath build_temp --distpath dist --noconfirm --clean build.spec`

## Self-update flow (cross-cutting)

The version button checks GitHub Releases at startup (background, 8 s timeout). When running from EXE it downloads the release `.zip`, extracts it, exits, and a detached PowerShell waits for the EXE to unlock, overwrites the install folder, and relaunches (log: `%TEMP%\KhanhToolUpdate\update.log`). Invariants to preserve: downloads only from GitHub hosts (`github.com`, `objects.githubusercontent.com`, `release-assets.githubusercontent.com`), zip extraction guarded against path traversal, package must contain `KHANHNQ_TECH_TOOL.exe`. So the release zip layout produced by CI is a contract with the updater.

## Office macro cleaning (`features/docx/`, `features/docx_convert.py`)

- Files are processed purely as ZIP/OOXML — **never** open them via Word/Excel/COM (macros must not run). 512 MB decompression cap (zip-bomb guard); never overwrite the source file.
- Quarantine/in-place mode order matters: clean to temp → copy original to Backup → `os.replace` → delete original only after the clean file is in place. Each step is journaled to `<Backup>\.journal\quarantine-<pid>-<time>.jsonl`; restore from journal must never overwrite an existing file. Dry-run is on by default.
- AV deleting the backed-up `.docm` (`OSError … Invalid argument`) is an expected case: reported as a warning, not counted as an error.
