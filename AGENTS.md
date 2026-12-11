# AGENTS.md

## Scope
- Windows-only Python/Tkinter desktop app (`KHANHNQ TECH TOOL`, `khanh_tool/`). Git repo (`main`). CI: `.github/workflows/release.yml` builds the EXE on `v*` tags (or manual dispatch) and attaches `KHANHNQ_TECH_TOOL-<tag>-windows.zip` to a GitHub Release. No lint/typecheck config, no dependency manifest (runtime is stdlib only).
- Do not edit generated/runtime artifacts: `**/__pycache__/`, `system_repair.log`, `khanh_tool/build_temp/`, `khanh_tool/dist/`.

## Commands
- Run from repo root: `python run.py` or `START.bat`.
- Package entry (as documented in code): `python -m khanh_tool.run` from repo root; do not run `run.py` from inside `khanh_tool/`.
- Build Windows EXE (PyInstaller, onedir, UAC admin): run `khanh_tool\BUILD.bat` from `khanh_tool\` (it `cd /d "%~dp0"`). Output: `khanh_tool\dist\KHANHNQ_TECH_TOOL\KHANHNQ_TECH_TOOL.exe`; distribute the whole `dist\KHANHNQ_TECH_TOOL\` folder.
- Tests: stdlib `unittest` in `tests/` — run `python -m unittest -v` from repo root (covers updater zip guards, Office macro stripping, optimize catalog, handover HTML escaping). UI changes still need a manual run of the affected tab/flow.

## Architecture
- Entrypoints: root `run.py`/`START.bat` -> `khanh_tool.run.main()` -> `tk.Tk()` + `ui.app.TechTool`.
- `core/`: shared primitives. `command_runner.py` is the subprocess boundary (`CommandRunner` singleton `runner`, `CmdResult`; list-arg `cmd()`, internal-only `cmd_str()`, `ps()`, `ps_or_cmd()`, `net()` wraps with `chcp 437`); it resolves PowerShell/winget paths and uses `CREATE_NO_WINDOW`.
- `services/`: business wrappers over runner/system (`network_svc`, `system_svc`, `user_svc` singletons). Prefer adding reusable system/network logic here or in `core/` rather than embedding shell calls in UI.
- `features/`: feature mixins composed into `ui.app.TechTool` by multiple inheritance. `ui/widgets_lib/` contains shared widget factories/log widget. `core/optimize_catalog.py` defines optimization actions; `core/models.py` holds `OptAction/CmdAction/PsAction` and session log.
- `plugins/`: drop-in `BaseFeature` subclasses in `khanh_tool/plugins/*.py` are auto-discovered by `plugins/__init__.py`; skip `_*.py` and `__init__.py`.

## Conventions / Gotchas
- This is a Windows admin-oriented tool. Keep subprocess calls safe: pass args as lists to `runner.cmd()`; use `cmd_str()` only for trusted internal command strings. Preserve `CREATE_NO_WINDOW` behavior for background commands.
- Tkinter is not thread-safe. Do UI updates on the main thread via `root.after(...)` or `ui.widgets_lib.log_widget.LogWidget` queue. For background work, prefer `TaskQueue.submit(slot, ...)` / `TechTool._run_in_bg()` to prevent duplicate clicks; pass `on_busy`/`on_done` as needed.
- Many feature mixins contain legacy compatibility shims (`run_cmd`, `run_ps`, etc.). When changing command execution, logging, or path behavior, check core implementations and shim callers before duplicating fixes.
- Config is persisted at `%APPDATA%\KhanhTool\config.json` via `core.config.Config` (atomic JSON save). App log file is `system_repair.log` in the repo root, created by `core.logger`.
- When adding Python modules that must ship in the EXE, update `khanh_tool/build.spec` `hiddenimports` as needed; PyInstaller is configured explicitly there.
- UI/content strings are primarily Vietnamese; keep existing wording/style consistent and preserve user-facing Vietnamese messages unless changing behavior intentionally.
