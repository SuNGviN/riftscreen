# Third-party notices

RiftScreen's own code is under the MIT license (see `LICENSE`). The release builds
(`RiftScreen-…-setup.exe`, `RiftScreen-…-portable.zip`) also contain the components below.
License texts that are not part of the Python packages themselves are in the `licenses` folder.

## Shipped next to the program

| Component | License | Source |
|---|---|---|
| Virtual Display Driver (MttVDD) | MIT — `licenses/Virtual-Display-Driver-MIT.txt` | https://github.com/VirtualDrivers/Virtual-Display-Driver |
| nefcon (driver installer tool) | MIT — `licenses/nefcon-MIT.txt` | https://github.com/nefarius/nefcon |
| Fonts: Alegreya, Alegreya SC, Cormorant SC | SIL Open Font License 1.1 — `licenses/Fonts-OFL-1.1.txt` | https://fontsource.org |
| Microsoft Visual C++ Redistributable (installer only) | Microsoft Software License Terms (redistributable) | https://learn.microsoft.com/cpp/windows/latest-supported-vc-redist |

## Bundled into RiftScreen.exe by PyInstaller

| Component | License |
|---|---|
| Python | PSF License |
| aiohttp and its dependencies | Apache-2.0 / MIT |
| NumPy | BSD-3-Clause |
| Pillow | MIT-CMU (HPND) |
| qrcode | BSD |
| cryptography | Apache-2.0 or BSD-3-Clause |
| pywebview | BSD-3-Clause |
| pythonnet, clr_loader | MIT |
| PyInstaller bootloader | GPL-2.0 with an exception that allows distributing programs built with it under any license |
| PyAV | BSD-3-Clause |
| FFmpeg (inside PyAV) | LGPL-3.0-or-later |
| x264 and x265 (inside PyAV's FFmpeg build) | GPL-2.0-or-later |

### About FFmpeg, x264 and x265

PyAV's binary packages include FFmpeg built with the x264 and x265 encoders, which are under the GNU GPL.
Because of that, the release builds of RiftScreen as a whole are distributed under the terms of the
GNU GPL version 3 (the MIT-licensed RiftScreen code is compatible with it). You may get the complete
corresponding source code of every part:

- RiftScreen: this repository, at the tag of the release;
- PyAV and its FFmpeg build: https://github.com/PyAV-Org/PyAV and https://github.com/PyAV-Org/pyav-ffmpeg
  (the PyAV version is listed in `requirements.txt` / the build log);
- FFmpeg: https://ffmpeg.org, x264: https://code.videolan.org/videolan/x264, x265: https://bitbucket.org/multicoreware/x265_git.

RiftScreen uses x264 only as the last fallback video encoder when no GPU encoder (AMD AMF, NVIDIA NVENC,
Intel Quick Sync, Media Foundation) works. A build of PyAV linked against an LGPL-only FFmpeg works too.
