# RiftScreen — a second screen over your local network

[Русская версия](README.ru.md)

RiftScreen turns a tablet, phone or laptop into a second monitor for a Windows PC — like spacedesk, but open source.
The PC gets a real virtual display (**Win+P → Extend** works), and the second device shows it in a web browser
over Wi‑Fi or cable. Nothing has to be installed on the second device.

```
 Main PC (Windows)                                       Second device
┌──────────────────────────────────┐   Wi-Fi / LAN   ┌─────────────────────────┐
│ Virtual Display Driver           │                 │ web browser             │
│   └─ virtual display (Win+P)     │   picture  →    │  http://PC-IP:8765      │
│ RiftScreen (Python)              │ ← touch, mouse  │  (Chrome, Edge, Safari) │
│   capture → compress → WebSocket │   and keyboard  │                         │
└──────────────────────────────────┘                 └─────────────────────────┘
```

**Features**

- a real extended desktop through the open-source [Virtual Display Driver](https://github.com/VirtualDrivers/Virtual-Display-Driver);
- smooth video and scrolling: H.264 on the GPU (AMD, NVIDIA, Intel) while things move, sharp JPEG tiles for text when the screen is still;
- touch, mouse and keyboard from the second device;
- the virtual display is turned on when the server starts and off when it stops;
- QR code and PIN to connect; the resolution can follow the second device's screen;
- interface in English, Русский, 中文, Deutsch, Français, Italiano, 日本語, हिन्दी, Español — one language for the PC and all devices.

## Install

Download from **[Releases](../../releases/latest)**:

- **`RiftScreen-…-setup.exe`** — the installer. It installs the program, the virtual display driver and a Windows Firewall rule, and adds RiftScreen to the Start menu. Uninstall it in *Settings → Apps*; it will offer to remove the driver too.
- **`RiftScreen-…-portable.zip`** — no installation: unpack anywhere and run `RiftScreen.exe`. The first time, press **Driver…** in the window to install the virtual display driver (Windows asks for administrator rights once), and run `firewall.bat` or allow RiftScreen when the firewall asks.

Windows 10 1809 or newer, 64-bit. Because the program is not code-signed yet, Windows may show *"Windows protected your PC"*: **More info → Run anyway**.

The Wi‑Fi network must be **Private** in Windows (*Settings → Network → Wi‑Fi → network properties*), otherwise the firewall blocks the second device.

## Use

1. Start **RiftScreen**. The server starts by itself, the virtual display turns on, and the window shows the address, a QR code and the PIN.
2. In *Settings → System → Display*, drag the virtual display to where the second device physically stands (left or right of your monitor).
3. On the second device scan the QR code with the camera or type the address into a browser. The PIN is remembered.

The golden globe in the title bar switches the language — on the PC and on every connected device at once.

**On the second device** a strip at the top centre opens the menu (on a computer, just move the mouse to the top edge):

- display choice, if there are several;
- **Fit screen** — sets the virtual display to the device's native resolution, so the picture is sharp;
- **Control** — touches, mouse and keyboard of the device control the PC;
- **Smooth video** — H.264 on/off (see below);
- **Statistics** — mode, frames per second, Mbit/s, capture speed on the PC;
- full screen and language.

On iPad / iPhone, *Share → Add to Home Screen* hides Safari's bars.
On a second Windows laptop, copy `client.bat` there and run it: it opens a full-screen viewer in which smooth video works without certificate warnings.

| Gesture on a tablet | On the PC |
|---|---|
| tap | left click (double tap — double click) |
| tap and drag | drag with the left button |
| long press | right click |
| two fingers | scroll |

## Smooth video

While a video plays or windows scroll, RiftScreen switches to H.264: up to 60 fps at about 8–16 Mbit/s. When the screen is still for half a second it sends a sharp JPEG frame and goes back to sending only changed areas, so text stays crisp.
The video is encoded by the GPU — AMD (AMF), NVIDIA (NVENC) or Intel (Quick Sync); otherwise by the CPU (x264). The chosen encoder is shown next to **Smooth video (H.264)** in the window.

Browsers allow the H.264 decoder (WebCodecs) only on secure pages. On a tablet or phone pick the `https://…:8766` address in the window (or press **Smooth video…** in the menu) and accept the certificate warning once: *Advanced → Proceed* (Safari: *Show Details → visit this website*). Chrome/Edge 94+ or Safari 16.4+ is needed.

## Virtual display resolution

The picture is best when the virtual display's resolution matches the second device's screen. The driver knows 1920×1080, 2560×1440 and 3840×2160 by default; to add another mode (RiftScreen suggests the command when needed):

```
driver\vdd_config.bat -AddResolution 2360x1640
driver\vdd_config.bat -AddResolution 2560x1600,1600x2560     (several at once, portrait too)
driver\vdd_config.bat -Count 2                               (two virtual displays for two tablets)
driver\vdd_config.bat                                        (show the current settings)
```

## Troubleshooting

- **The second device does not connect.** Both devices must be on the same network, the network must be *Private*, and the firewall rule must exist (`firewall.bat`). A VPN in TUN / "all traffic" mode on the PC can block local connections — exclude the local network. Try another address from the list in the window.
- **"No virtual display found — the main screen is shown".** The driver is not installed or the display is off: press **Driver…** or **Turn on** in the window (or Win+P → Extend).
- **The cursor flickers on the main monitor** — run the console server with `--no-captureblt`.
- **UAC prompts and the lock screen are not shown** — Windows does not allow capturing the secure desktop.
- **Control does not work in windows started as administrator** (e.g. Task Manager) — run RiftScreen as administrator.
- **Laggy over Wi‑Fi** — keep Smooth video on, use 5 GHz, connect the PC to the router by cable.
- **The display driver reset and the main monitor became "secondary"** — press **Win+Ctrl+Shift+B** (restarts the graphics driver) or **Win+P → Duplicate**, then make the physical monitor the main display in *Settings → Display*. If it happens again, start the console server with `--encoder libx264`.
- **No picture on the main monitor after installing the driver** (rare) — boot into Safe Mode and remove *Virtual Display Driver* in Device Manager.

## Console server and options

`start.bat` runs the server without a window (it installs the Python packages on first run): `start.bat --fps 30 --match-client`.

| Option | What it does |
|---|---|
| `--list` | list displays and their modes |
| `--monitor N` | stream display N from `--list` (default `auto` — the first virtual one) |
| `--port 8765` / `--https-port 8766` | ports (HTTPS port 0 turns HTTPS off) |
| `--fps 60` | capture rate (30 on a slow PC) |
| `--video auto` | H.264 while moving (`auto`), always (`always`) or never (`off`) |
| `--encoder auto` | `h264_amf`, `h264_nvenc`, `h264_qsv`, `h264_mf`, `libx264` |
| `--bitrate 0` | video bitrate in Mbit/s (0 = auto) |
| `--match-client` | set the resolution to the client's screen on connect |
| `--pin 1234` / `--no-pin` | own PIN / no PIN |
| `--view-only` | no control from the client |
| `--keep-display` | do not turn the virtual display on at start and off at stop |
| `--lang ru` | language of the client pages |
| `--demo` | test pattern instead of the screen (works without the driver, on any OS) |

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

1. Change `VERSION` in `server/riftscreen.py` (e.g. `2.1.0`) and commit.
2. `git tag v2.1.0 && git push origin main v2.1.0`.
3. GitHub Actions builds the installer, the portable zip and checksums on Windows and publishes the release.
   *Actions → Release → Run workflow* makes a test build without publishing.

## How it works

- **Driver.** Virtual Display Driver is an Indirect Display Driver (IddCx): Windows sees it as a real monitor, so Win+P, arranging and resolutions work. It is installed with nefcon from the files that come with RiftScreen.
- **Capture.** GDI `BitBlt` of the virtual display; the cursor is drawn on top (`DrawIconEx`). The process is per-monitor DPI aware.
- **Compression.** 128×128 tiles, only changed ones are sent, merged into rectangles. Small changes (text, cursor) go as JPEG q85 4:4:4, large ones as q60 4:2:0; after 0.4 s of stillness blurry areas are re-sent sharp.
- **Video.** H.264 through FFmpeg (PyAV) without B-frames, low-latency; decoded in the browser by WebCodecs.
- **Latency.** The client acknowledges every drawn frame and at most two frames are in flight, so a slow network lowers the frame rate instead of adding delay.
- **Input.** `SendInput` with absolute desktop coordinates; held keys and buttons are released when a client disconnects.
- **Security.** A 6-digit PIN; after 10 wrong attempts an address is blocked for 5 minutes. Traffic is not encrypted (HTTPS only for the video decoder), so use RiftScreen on a home network.

## License

RiftScreen is under the [MIT license](LICENSE). The release builds also contain the Virtual Display Driver (MIT), nefcon (MIT), the fonts (OFL 1.1) and FFmpeg with x264/x265 inside PyAV (LGPL/GPL) — see [THIRD-PARTY-NOTICES.md](THIRD-PARTY-NOTICES.md).
