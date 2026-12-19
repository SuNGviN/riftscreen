# Building and releasing RiftScreen

## Build from source

Needs Python 3.9+ (3.12 recommended) and, for the installer, [Inno Setup 6](https://jrsoftware.org/isdl.php).

- `start_gui.bat` — run the window from source;
- `build_exe.bat` — build `dist\RiftScreen\` (portable folder), `dist\RiftScreen-<version>-portable.zip` and, if Inno Setup is installed, `dist\RiftScreen-<version>-setup.exe`;
- `python tools/smoke_test.py` — a quick end-to-end check in demo mode (any OS).

Translations live in `tools/i18n/<lang>.py`; after editing run `python tools/build_i18n.py`, which checks that every language has every key and writes `server/web/static/i18n.js`.

| Path | What |
|---|---|
| `server/app.py` | the program window (local control server + WebView2 / Edge app window) |
| `server/riftscreen.py` | the streaming server |
| `server/web/` | `ui.html` (PC window), `index.html` (second device), shared theme, fonts, textures |
| `driver/` | `vdd.ps1` (install / uninstall / status), `vdd_config` (modes, display count) |
| `installer/RiftScreen.iss` | Inno Setup script |
| `tools/build.ps1` | full release build |
| `.github/workflows/` | `check.yml` on every push, `release.yml` on version tags |

## Releasing

1. Change `VERSION` in `server/riftscreen.py` (e.g. `1.1.0`) and commit.
2. `git tag v1.1.0 && git push origin main v1.1.0`.
3. GitHub Actions builds the installer, the portable zip and checksums on Windows and publishes the release.
   *Actions → Release → Run workflow* makes a test build without publishing.
