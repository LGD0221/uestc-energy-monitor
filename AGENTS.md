# AGENTS.md

Guidance for AI coding agents working in `uestc-energy-monitor`.

## Project Overview

- **Purpose**: Windows-first UESTC dormitory electricity balance monitor with system tray, local Web dashboard (REST + SSE), SQLite history & consumption estimation, multi-channel alerts, and zero-resident Windows Task Scheduler mode.
- **Tech Stack**: Python `>= 3.10`, stdlib `ThreadingHTTPServer` + `sqlite3`, `requests`, `pystray`, `Pillow`. Frontend is zero-dependency vanilla HTML/CSS/JS/SVG (no Node/npm, no external CDN).
- **Packaging**: Windows portable bundle built via `scripts/build_portable.py` (official Embeddable Python + minimal C# launcher `scripts/launcher.cs` compiled with Windows built-in `csc.exe`, no PyInstaller).

## Repository Layout

- `main.py`: Unified entry point (no args -> tray + Web UI; subcommands -> CLI).
- `src/uestc_energy/core/`:
  - `auth.py`, `api.py`, `client.py`: UESTC portal session reuse, silent CAS cookie renewal, bedroom balance API & retry logic.
  - `browser_login.py`: Local Chromium/Edge CDP browser login to capture `*.uestc.edu.cn` cookies (never stores user passwords).
  - `notify.py`: Notification senders (`serverchan`, `pushplus`, `wecom`, `webhook`, `email`).
- `src/uestc_energy/storage/`:
  - `models.py`: Dataclasses (`AppConfig`, `UserConfig`, `ChannelConfig`, `UserState`) and normalization helpers.
  - `config.py`: Atomic JSON load/save, DPAPI encryption/decryption (`SECRET_FIELDS`), Web UI masking (`mask_config`), `StateStore`.
  - `secret.py`: Windows DPAPI `protect`/`unprotect` and `icacls` ACL tightening.
  - `history.py`: SQLite WAL history store, recharge-jump filtering, daily usage & days-left estimation, CSV export, online backup/merge.
  - `migration.py`: Zero-plaintext `.zip` migration archive export (`dpapi` / `redacted`) and safe import/merge.
  - `log.py`: Rotating file logger (`data/logs/app.log`, 1 MB × 3) + log listeners.
- `src/uestc_energy/runtime/`:
  - `app.py`: Tray + Web server orchestration.
  - `cli.py`: Subcommands (`dev`, `web`, `check`, `login`, `run`, `notify`, `schedule`, `version`, `help`).
  - `monitor.py`: Balance polling, threshold alerting, repeat cooldown, session-expired alerts.
  - `scheduler.py`: Windows `schtasks` XML registration (`minute`/`hour`/`day`), status query, and removal.
  - `tray.py`: `pystray` system tray menu & icon loader.
  - `dev_reload.py`: Development hot-reload runner (restarts Python backend on `.py` edits, live-reloads frontend via SSE).
- `src/uestc_energy/web/`:
  - `server.py`: Local `127.0.0.1` REST + SSE server, `AppRuntime`, `EventHub`.
  - `static/`: `index.html`, `styles.css`, `app.js`, `charts.js`, `icon.svg`, `icon.png`, `icon.ico`.
- `scripts/`: `build_portable.py`, `launcher.cs`.
- `tests/`: `unittest` suite (`test_api`, `test_auth`, `test_browser_login`, `test_dev_reload`, `test_history`, `test_migration`, `test_models_config`, `test_monitor`, `test_notify`, `test_scheduler`, `test_web_api`).

## Essential Commands

```powershell
# Compile check (matches CI)
python -m compileall -q src/uestc_energy main.py scripts/build_portable.py

# Run full unit test suite
python -m unittest discover -t . -s tests -v

# Lint (optional dev dependency: ruff)
ruff check src tests

# Local development server with hot reload (default port 18420)
python main.py dev

# Build Windows portable zip (output in dist-portable/)
python scripts/build_portable.py --zip
```

## Engineering Conventions & Guardrails

1. **Zero Frontend Build Chain**: Keep `src/uestc_energy/web/static/` pure HTML/CSS/JS/SVG. Do not add npm packages or external CDN links.
2. **Secret Protection & Masking**:
   - Any new secret field on a channel/config item MUST be added to `SECRET_FIELDS` in `src/uestc_energy/storage/config.py`, popped and replaced with `has*` / masked `targetPreview` in `mask_config()`, and preserved on `PUT /api/channels/<idx>` when submitted blank.
   - Never commit `config.json`, `data/`, or build outputs (`build*/`, `dist*/`).
3. **Local Web Server Security**:
   - Bind strictly to `127.0.0.1`, enforce `Host` header validation (`127.0.0.1`/`localhost`), and require session token (`X-Session-Token` or `?token=`).
4. **Windows Silent Background Execution**:
   - Every `subprocess.run` / `Popen` reachable from `check`, `scheduler`, or `storage` MUST pass `creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0)` on Windows so background tasks never flash a console window.
   - Windows scheduled tasks MUST be registered via `schtasks /Create /TN <name> /XML <temp_utf16_xml> /F` (cleaning up the temp XML in `finally`), with `StartWhenAvailable=true`, `RunOnlyIfNetworkAvailable=true`, `DisallowStartIfOnBatteries=false`, and `StopIfGoingOnBatteries=false`, invoking `pythonw.exe` directly.
5. **Unified Icon Assets**:
   - `src/uestc_energy/web/static/icon.svg`, `icon.png` (256×256 RGBA), and `icon.ico` (multi-size) are the single source of truth for Web topbar, Favicon, `tray.py`, and `build_portable.py` (`/win32icon`). Keep all three in sync if updating the icon.
6. **Testing Rules**:
   - Use Python stdlib `unittest` + `unittest.mock`; never make live network calls to UESTC or notification providers.
   - On Windows, always call `log_mod.reset_logging()` in a `finally:` block whenever a test writes logs inside `tempfile.TemporaryDirectory()`, otherwise open file handles cause `PermissionError` on cleanup.
   - Follow `pyproject.toml` ruff settings (`line-length = 110`, rules `E, F, I, W, B`, `E501` ignored).
7. **Chinese Release Notes & Commit Summaries**:
   - All GitHub Release notes MUST be written in Simplified Chinese.
   - Because `.github/scripts/generate_release_notes.py` generates Release notes directly from commit subjects, write Conventional Commit summaries in Simplified Chinese (e.g., `feat(notify): 新增 PushPlus 推送渠道`, `fix(ci): 修复可编辑安装缺少 setuptools 问题`), and verify/edit any published Release notes so no English bullet descriptions remain.
