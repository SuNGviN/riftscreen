## RiftScreen 1.3.4

- After an update, the page on the device always loads the new scripts and translations. Before, a browser could keep the previous ones for up to a day, and new texts showed up as raw keys.

## RiftScreen 1.3.3

- **"Smooth video is off" hint on the device.** Browsers allow H.264 only on secure pages, so a device that opened the plain `http://` link got JPEG pictures: fewer frames and several times more Wi-Fi traffic. Now such a device shows a card that explains it and switches to the secure link in one tap; the PC window marks the device "no smooth video (http)".
- Diagnostic build: records whether the device can decode H.264 (and why not), the H.264 decoding time, and no longer blames the capture when the programs on the PC simply draw fewer frames.

## RiftScreen 1.3.2

- **Diagnostics.** RiftScreen can write the statistics of every second — capture, encoding, network and what the device actually shows — to a CSV file, plus a summary with frame-rate dips and the stage that held them back. It is off by default: to turn it on, put an empty file named `diag.flag` next to `RiftScreen.exe` (or start `RiftScreen.exe --diag`); delete the file to turn it off. The files go to the `stats` folder inside the program's data folder and never leave your PC. Testers can also get a ready diagnostic build: *Actions → Diagnostic build*.

## RiftScreen 1.3.1

- **Demo mode: noise speed slider.** The test picture had a corner of noise that changed 30 times a second, so on a fast screen (90–144 Hz) the demo could not show more than about 60 new frames a second. Now a slider in the *Virtual display* panel (demo mode only) sets how often it changes: still, 15, 30, 60, 90, 120, 144 times a second or **every frame** — then every captured frame is new, and the statistics show the highest frame rate this PC and device reach.
- In the demo picture the orange box moves at a steady speed and no longer pauses at the edges.

## RiftScreen 1.3 — Nicody's Revision

This version is dedicated to **Nicody**, who stress-tested RiftScreen, measured every step of the capture, and found why it could not reach 60 fps. Thank you!

- **New, much faster screen capture (DXGI Desktop Duplication).** Windows now hands RiftScreen each new frame straight from video memory, the way OBS, Parsec and Sunshine capture. A 1920×1080 frame takes about 2–5 ms instead of 18–28 ms, so smooth 60 fps is possible, and the PC does less work when nothing on the screen moves. If DXGI is not available on a PC (remote desktop, a rotated or HDR screen it cannot convert, unusual drivers), RiftScreen uses the old capture automatically.
- **Precise frame timing (Nicody's fix).** Windows rounded short pauses in the capture loop up to about 16 ms, which held some PCs near 30 fps even when everything else was fast. RiftScreen now uses a high-resolution timer.
- **Full speed with the window minimized.** While a device is connected, Windows no longer slows RiftScreen down in the background (Efficiency mode / power throttling), the capture thread gets a higher priority, and the PC's display does not go to sleep — a sleeping display would stop the picture.
- **As many frames as the device's screen shows.** The device measures its screen's refresh rate when it connects (it takes about a second, nothing changes on the screen) and RiftScreen sends that many frames — 90, 120 or 144 fps on fast tablets and phones, 60 on most screens. The virtual display is switched to a matching refresh rate (and never runs below 60 Hz any more). *Frames per second* in Settings is now **Auto** by default; choose a number to cap it, e.g. 60 to save battery and Wi-Fi. Note: Safari on iPad and iPhone shows at most 60 fps in a web page.
- If the virtual display driver was set up without 90–144 Hz, the **Driver…** button lights up with a hint: press it once (administrator rights) and the modes are added. The installer adds them too.
- The statistics panel on the second device shows the device's screen rate, the target frame rate and how the PC captures: **DXGI** or **GDI**.
- Advanced: `"capture": "gdi"` in `data\settings.json` (with the program closed) brings back the old capture, in case DXGI misbehaves on some PC.

## What's new in 1.2.4

- **New versions are announced in the program.** When a newer RiftScreen is out, a notice appears above the main panel (in a narrow window, a button with a green dot in the title bar). **Download** opens the release page; **×** hides the notice, and a small button with a green dot stays in the title bar until you update. RiftScreen asks GitHub once at start; you can turn this off in Settings → *Check for new versions*.
- In the smallest window the language picker is hidden to keep the title-bar buttons full size; make the window wider to change the language.

## What's new since 1.1

- **The window can be any size.** Drag any edge or corner, like any other window. Make it as small as 380×230 and it becomes a compact panel: status, Start/Stop, the address with a copy button and the PIN. Everything else is below, one scroll away. In between, the layout goes from two columns to one. The largest size stays as before (1060×980).
- The window stays exactly where you put it, at the size you chose, when the server starts or stops. (Windows used to move it back to where it was the last time the virtual display was connected.)
- **Full / compact button** in the title bar: one click shrinks the window to the compact panel, another brings it back to full size. The window stays on its monitor.
- **Behaves like an ordinary Windows window:** minimize and restore are animated, it can be snapped to the screen edges (drag it there, or Win + arrow keys), and it has a shadow.
- The scroll bar is easier to see, and a soft shade at the bottom shows that there is more below.


## Download

| File | For |
|---|---|
| **RiftScreen-…-setup.exe** | Installer for the main Windows PC. Installs the program, the virtual display driver and a firewall rule. |
| **RiftScreen-…-portable.zip** | The same program without installing. Unpack anywhere, run `RiftScreen.exe`, press **Driver…** once to install the virtual display driver. |
| SHA256SUMS.txt | Checksums of the files above. |

The second device (tablet, phone, laptop) needs nothing: open the address or scan the QR code shown in RiftScreen.

Windows may show *"Windows protected your PC"*, because the program is not code-signed yet: **More info → Run anyway**.
