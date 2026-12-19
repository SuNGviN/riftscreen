## What's new in 1.1.0

- **No leftover virtual monitor.** The virtual display now exists only while RiftScreen serves: it is switched on when the server starts and switched off when it stops or the program closes. Swapping a monitor for a projector (or any other display) while RiftScreen is closed no longer leaves windows on an invisible screen.
  *Already installed RiftScreen 1.0?* Press **Driver…** once after updating (Windows asks for administrator rights) — this sets up the on/off switch.
- If the virtual display ever becomes the main display, RiftScreen gives that role back to your real monitor; **Off** now works in that case too.
- Closing is guaranteed: a stuck shutdown can no longer leave a hidden RiftScreen that keeps the port busy. Starting RiftScreen while an old copy is stuck closes the old copy; starting it twice brings the open window to the front.
- The portable version no longer falls back to an Edge window when the zip was unpacked with Windows Explorer (Windows marks downloaded files, and the window library refused to load them).
- A log file, `riftscreen.log`, is written next to the settings (`%APPDATA%\RiftScreen` for the installed version, the `data` folder for the portable one) to make problems easier to report.

## Download

| File | For |
|---|---|
| **RiftScreen-…-setup.exe** | Installer for the main Windows PC. Installs the program, the virtual display driver and a firewall rule. |
| **RiftScreen-…-portable.zip** | The same program without installing. Unpack anywhere, run `RiftScreen.exe`, press **Driver…** once to install the virtual display driver. |
| SHA256SUMS.txt | Checksums of the files above. |

The second device (tablet, phone, laptop) needs nothing: open the address or scan the QR code shown in RiftScreen.

Windows may show *"Windows protected your PC"*, because the program is not code-signed yet: **More info → Run anyway**.
