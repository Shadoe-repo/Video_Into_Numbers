# Number Video Studio

Convert any video into a luminance-mapped digit, ASCII, symbol, or color emoji grid video while preserving the original audio.

---

## Quick Start

### Desktop App (Windows)
1. Double-click **`launcher.exe`** — it automatically creates the `venv` virtual environment, installs `opencv-python`, `numpy`, and `pillow` if missing, and opens the GUI.
2. Or run directly with Python:
   ```powershell
   .\venv\Scripts\python.exe app_gui.py
   ```

### Command Line (CLI)
```powershell
.\venv\Scripts\python.exe video_to_number_video.py input.mp4 output_nv.mp4 --cols 80 --color-amount 0.5
```

> **Note:** `ffmpeg` on `PATH` enables hardware-accelerated encoding (`h264_nvenc` or `libx264`) and original audio muxing. Without `ffmpeg`, it falls back to OpenCV `mp4v` (video only).

---

## Settings Reference

### 1. Source & Output
| Setting | Description |
| :--- | :--- |
| **Input Video** | Path to the source video (`.mp4`, `.mov`, `.mkv`, `.avi`, `.webm`). Selecting a file populates the live **SOURCE** and **OUTPUT** previews and shows resolution, FPS, duration, and frame count. |
| **Output Video (.mp4)** | Destination path for the rendered `.mp4`. Defaults to `<input_name>_NV.mp4`. |

---

### 2. Style & Character Mapping
| Setting | Default | Description |
| :--- | :--- | :--- |
| **Render Mode** | `Digits (Live)` | **`Digits (Live)`**: renders each frame independently in real time.<br>**`Matrix-Resolve`**: blends a sliding window of recent frames (`Resolve Frames`) for a smooth motion-trail / focus-settling effect. |
| **Character Preset** | `0123456789` | Ordered character ramp from **darkest** (left) to **brightest** (right):<br>• `0123456789` — classic numeric ramp<br>• ` .:-=+*#%@` — terminal ASCII density ramp<br>• `1798642350` — midtone-emphasized digit order<br>• `000111...999` — blocky/stepped digit zones<br>• ` ░▒▓█` — Unicode block shading<br>• `Custom` — unlocks **Custom Chars** |
| **Invert** | `Off` | Flips luminance mapping so dark areas become bright and bright areas become dark. |
| **Custom Chars** | *(disabled)* | Enabled when **Character Preset** is set to `Custom`. Type any character(s) from the keyboard or paste emojis (e.g. `🌑🌒🌓🌔🌕` or `🔥`). Single characters render as an opacity-modulated grid; multiple characters map dark-to-light from left to right. |
| **Custom Font (.ttf)** | *(system)* | Optional `.ttf` / `.otf` font file. Leave blank to use the system monospace font (`Consolas` on Windows) and `Segoe UI Emoji` automatically for emojis. |

---

### 3. Grid & Luminance Tuning
| Setting | Default | Range | What It Does |
| :--- | :--- | :--- | :--- |
| **Columns** | `80` | `20 – 300` | Number of character columns across the frame width. Rows are calculated automatically to preserve aspect ratio. Higher = finer detail, smaller characters. |
| **Char Size** | `1.0` | `0.3 – 2.5` | Overall character size multiplier inside each grid cell. `< 1.0` adds spacing between characters; `> 1.0` makes characters larger and bolder. |
| **Color (0-1)** | `0.0` | `0.0 – 1.0` | Controls how much of the original video's color is shown. `0.0` = pure monochrome black & white; `0.5` = subtle tint; `1.0` = full source colors. |
| **Contrast** | `1.5` | `0.5 – 3.0` | Mid-gray-centered contrast boost (`(gray - 128) * contrast + 128`). Higher values make highlights pop and shadows deeper without lifting pure black. |
| **CLAHE Clip** | `2.0` | `0.0 – 10.0` | Local adaptive contrast (CLAHE). Brings out fine facial/texture details. Set to `0.0` to disable if dark backgrounds look noisy. |
| **Dark Floor** | `12` | `0 – 100` | Luminance cutoff (`0–255`) below which cells stay pure black/transparent. Raise this (e.g. `25–40`) to keep dim backgrounds completely clean. |
| **Gamma** | `1.0` | `0.3 – 3.0` | Brightness curve applied after `Dark Floor`. `< 1.0` brightens midtones/shadows; `> 1.0` deepens darks and emphasizes only bright highlights. |
| **Resolve Frames** | `5` | `1 – 50` | Active only in **`Matrix-Resolve`** mode. Number of consecutive frames averaged together for the temporal blend effect. |
| **Target Res** | `Original` | `Original`, `HD`, `Full HD`, `2K`, `4K` | Scales output resolution (`HD` = 720p, `Full HD` = 1080p, `2K` = 1440p, `4K` = 2160p on the short side) while keeping the source video's exact aspect ratio. |

---

## Architecture Overview
- [launcher.c](file:///e:/VSproject/Number_video/launcher.c) — Win32 launcher (`launcher.exe`) that ensures `venv` and required Python packages are installed, then launches `app_gui.py` without a console window.
- [app_gui.py](file:///e:/VSproject/Number_video/app_gui.py) — Tkinter studio UI with Dark/Light themes, dual live previews, progress tracking, and parameter controls.
- [video_to_number_video.py](file:///e:/VSproject/Number_video/video_to_number_video.py) — Core CLI & rendering engine using a pre-rendered `GlyphAtlas` and vectorized NumPy compositing streamed to `ffmpeg`.
