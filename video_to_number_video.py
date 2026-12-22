#!/usr/bin/env python3
"""Convert an input video into a monochrome "number video" (luminance-mapped digit grid).

High-contrast dark background, crisp luminance-modulated digits whose character choice
and brightness/opacity map accurately to pixel luminance. Original audio is preserved.

Usage:
    pip install opencv-python numpy pillow
    python video_to_number_video.py input.mp4 output_numbers.mp4
"""

import argparse
from collections import deque
import os
import shutil
import subprocess
import sys

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageFont

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
if hasattr(sys.stderr, "reconfigure"):
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")


# ---------------------------------------------------------------------------
# Visual presets for digit videos
# ---------------------------------------------------------------------------

DEFAULT_RAMP = "0123456789"

RAMPS = {
    "numbers": "0123456789",
    "terminal": " .:-=+*#%@",
    "custom": "1798642350",
    "blocky": "000111222333444555666777888999",
}


# ---------------------------------------------------------------------------
# Utility: ffmpeg / encoder detection
# ---------------------------------------------------------------------------

def check_ffmpeg() -> bool:
    """Return True if ffmpeg CLI is on PATH."""
    try:
        return subprocess.run(["ffmpeg", "-version"], capture_output=True).returncode == 0
    except FileNotFoundError:
        return False


def check_nvenc() -> bool:
    """Return True if ffmpeg h264_nvenc actually initializes on this system."""
    try:
        res = subprocess.run(
            [
                "ffmpeg", "-nostdin", "-hide_banner", "-loglevel", "error",
                "-f", "lavfi", "-i", "color=black:s=128x128:d=0.04",
                "-c:v", "h264_nvenc", "-f", "null", "-",
            ],
            stdin=subprocess.DEVNULL,
            capture_output=True, text=True,
        )
        return res.returncode == 0
    except Exception:
        return False


def load_monospace_font(font_path: str, size: int) -> ImageFont.FreeTypeFont:
    """Load a TTF font at the given pixel size, with OS-specific monospace fallbacks."""
    candidates = []
    if font_path and os.path.exists(font_path):
        candidates.append(font_path)
    if os.name == "nt":
        candidates.extend([
            "C:/Windows/Fonts/consola.ttf",
            "C:/Windows/Fonts/lucon.ttf",
            "C:/Windows/Fonts/cour.ttf",
        ])
    else:
        candidates.extend([
            "/usr/share/fonts/truetype/dejavu/DejaVuSansMono.ttf",
            "/usr/share/fonts/truetype/liberation/LiberationMono-Regular.ttf",
            "/System/Library/Fonts/Menlo.ttc",
        ])

    for path in candidates:
        if os.path.exists(path):
            try:
                return ImageFont.truetype(path, max(4, size))
            except Exception:
                continue
    return ImageFont.load_default()


def load_emoji_font(size: int):
    """Load an OS color emoji font if available, else None."""
    candidates = []
    if os.name == "nt":
        candidates.append("C:/Windows/Fonts/seguiemj.ttf")
    else:
        candidates.extend([
            "/usr/share/fonts/truetype/noto/NotoColorEmoji.ttf",
            "/System/Library/Fonts/Apple Color Emoji.ttc",
        ])
    for path in candidates:
        if os.path.exists(path):
            try:
                return ImageFont.truetype(path, max(4, size))
            except Exception:
                continue
    return None


def _is_emoji_char(ch: str) -> bool:
    """Heuristic check for emoji / pictograph codepoints."""
    cp = ord(ch)
    return (
        0x1F300 <= cp <= 0x1FAFF
        or 0x2600 <= cp <= 0x27BF
        or 0x2300 <= cp <= 0x23FF
        or 0xFE00 <= cp <= 0xFE0F
    )


# ---------------------------------------------------------------------------
# Pre-rendered Glyph Atlas for vectorized rendering
# ---------------------------------------------------------------------------

class GlyphAtlas:
    """Pre-renders ramp characters (including color emojis) into a NumPy uint8 RGB atlas."""

    def __init__(
        self,
        frame_w: int,
        frame_h: int,
        cols: int,
        ramp: str,
        font_path: str = "",
        char_scale: float = 1.0,
    ):
        self.frame_w = frame_w
        self.frame_h = frame_h
        self.cols = max(10, cols)
        self.ramp = ramp if ramp else DEFAULT_RAMP
        self.char_scale = max(0.2, min(3.0, char_scale))

        # Measure a full-height reference character ('0') for monospace cell aspect ratio
        # (never measure '.' or '-', which are tiny and distort cell_h!)
        sample_font = load_monospace_font(font_path, 24)
        has_text = any(c.strip() and not _is_emoji_char(c) for c in self.ramp)
        if has_text:
            try:
                bbox = sample_font.getbbox("0")
                sample_w = max(1, bbox[2] - bbox[0])
                sample_h = max(1, bbox[3] - bbox[1])
            except Exception:
                sample_w, sample_h = 12, 24
            char_aspect = sample_h / sample_w
        else:
            # Pure emoji/symbol ramp: use square cells
            char_aspect = 1.0

        raw_cell_w = frame_w / self.cols
        raw_cell_h = raw_cell_w * char_aspect
        self.rows = max(4, int(round(frame_h / raw_cell_h)))

        # Integer cell dimensions so (rows * cell_h, cols * cell_w) fits inside (frame_h, frame_w)
        self.cell_w = max(2, frame_w // self.cols)
        self.cell_h = max(2, frame_h // self.rows)
        self.grid_w = self.cols * self.cell_w
        self.grid_h = self.rows * self.cell_h
        self.offset_x = (frame_w - self.grid_w) // 2
        self.offset_y = (frame_h - self.grid_h) // 2

        font_size = max(4, int(self.cell_h * 0.85 * self.char_scale))
        text_font = load_monospace_font(font_path, font_size)

        emoji_size = max(4, int(min(self.cell_w, self.cell_h) * 0.95 * self.char_scale))
        emoji_font = load_emoji_font(emoji_size) if not (font_path and os.path.exists(font_path)) else None

        # Build (len(ramp), cell_h, cell_w, 3) uint8 RGB glyph tiles
        tiles = []
        for ch in self.ramp:
            if ch == " ":
                tiles.append(np.zeros((self.cell_h, self.cell_w, 3), dtype=np.uint8))
                continue

            use_emoji = _is_emoji_char(ch) and emoji_font is not None
            fnt = emoji_font if use_emoji else text_font

            img = Image.new("RGBA", (self.cell_w, self.cell_h), (0, 0, 0, 0))
            draw = ImageDraw.Draw(img)
            try:
                gb = fnt.getbbox(ch)
                tw = gb[2] - gb[0]
                th = gb[3] - gb[1]
                tx = (self.cell_w - tw) / 2.0 - gb[0]
                ty = (self.cell_h - th) / 2.0 - gb[1]
            except Exception:
                tx, ty = 0, 0

            if use_emoji:
                draw.text((tx, ty), ch, font=fnt, embedded_color=True)
            else:
                draw.text((tx, ty), ch, font=fnt, fill=(255, 255, 255, 255))

            rgba = np.array(img, dtype=np.uint16)
            alpha = rgba[:, :, 3:4]
            rgb_premult = ((rgba[:, :, :3] * alpha) // 255).astype(np.uint8)
            tiles.append(rgb_premult)

        self.glyphs = np.stack(tiles, axis=0)  # (N, cell_h, cell_w, 3)
        self.num_chars = len(self.ramp)

    def render(
        self,
        frame_bgr: np.ndarray,
        contrast_boost: float = 1.5,
        clahe_clip: float = 3.0,
        dark_threshold: int = 12,
        gamma: float = 1.0,
        invert: bool = False,
        color_amount: float = 0.0,
    ) -> np.ndarray:
        """Convert a BGR frame to an RGB uint8 number-grid image (frame_h, frame_w, 3)."""
        gray = cv2.cvtColor(frame_bgr, cv2.COLOR_BGR2GRAY)

        # Optional CLAHE for local detail
        if clahe_clip > 0:
            try:
                clahe = cv2.createCLAHE(clipLimit=clahe_clip, tileGridSize=(8, 8))
                gray = clahe.apply(gray)
            except Exception:
                pass

        # Proper mid-gray-centered contrast boost (preserves blacks instead of lifting them)
        if contrast_boost != 1.0:
            gray_f = (gray.astype(np.float32) - 128.0) * contrast_boost + 128.0
            gray = np.clip(gray_f, 0, 255).astype(np.uint8)

        if invert:
            gray = 255 - gray

        # Area-averaged downsampling to exact grid size (cols, rows)
        cell_lum = cv2.resize(gray, (self.cols, self.rows), interpolation=cv2.INTER_AREA)

        # Map luminance above dark_threshold to [0.0, 1.0] for both character choice & opacity
        denom = max(1.0, 255.0 - float(dark_threshold))
        lum_norm = np.clip((cell_lum.astype(np.float32) - dark_threshold) / denom, 0.0, 1.0)
        if gamma != 1.0:
            lum_norm = np.power(lum_norm, gamma)

        # Character index from luminance (0 -> darkest ramp char, N-1 -> lightest ramp char)
        if self.num_chars <= 1:
            idx = np.zeros((self.rows, self.cols), dtype=np.int32)
        else:
            idx = np.clip((lum_norm * (self.num_chars - 1) + 0.5).astype(np.int32), 0, self.num_chars - 1)

        # Modulate glyph opacity/brightness by luminance so dark areas stay dark/transparent
        bright_u16 = (lum_norm * 255.0).astype(np.uint16)  # (rows, cols)
        cell_glyphs = self.glyphs[idx].astype(np.uint16)    # (rows, cols, cell_h, cell_w, 3)
        lit_cells = ((cell_glyphs * bright_u16[:, :, None, None, None]) // 255)

        # Optional color blending (0.0 = monochrome, 1.0 = full source color)
        ca = max(0.0, min(1.0, float(color_amount)))
        if ca > 0.0:
            cell_bgr = cv2.resize(frame_bgr, (self.cols, self.rows), interpolation=cv2.INTER_AREA)
            cell_rgb = cell_bgr[:, :, ::-1].astype(np.float32)
            max_ch = np.maximum(cell_rgb.max(axis=2, keepdims=True), 1.0)
            hue_rgb = cell_rgb / max_ch
            tint = (1.0 - ca) + ca * hue_rgb  # (rows, cols, 3) in [0, 1]
            tint_u16 = (tint * 255.0).astype(np.uint16)
            lit_cells = (lit_cells * tint_u16[:, :, None, None, :]) // 255

        lit_cells_u8 = lit_cells.astype(np.uint8)

        # Stitch cells into (grid_h, grid_w, 3) in one memory transpose/reshape
        grid_rgb = lit_cells_u8.transpose(0, 2, 1, 3, 4).reshape(self.grid_h, self.grid_w, 3)

        # Place centered into exact (frame_h, frame_w, 3) RGB output
        out_rgb = np.zeros((self.frame_h, self.frame_w, 3), dtype=np.uint8)
        y0, y1 = self.offset_y, self.offset_y + self.grid_h
        x0, x1 = self.offset_x, self.offset_x + self.grid_w
        out_rgb[y0:y1, x0:x1] = grid_rgb
        return out_rgb


# ---------------------------------------------------------------------------
# Video I/O helpers
# ---------------------------------------------------------------------------

def resize_center_fit(frame: np.ndarray, target_w: int, target_h: int) -> np.ndarray:
    """Resize and center-crop a frame to exact (target_w, target_h)."""
    orig_h, orig_w = frame.shape[:2]
    src_aspect = orig_w / orig_h
    tgt_aspect = target_w / target_h
    if src_aspect > tgt_aspect:
        new_w = int(round(target_h * src_aspect))
        new_h = target_h
    else:
        new_w = target_w
        new_h = int(round(target_w / src_aspect))

    resized = cv2.resize(frame, (new_w, new_h), interpolation=cv2.INTER_AREA)
    sx = max(0, (new_w - target_w) // 2)
    sy = max(0, (new_h - target_h) // 2)
    return resized[sy:sy + target_h, sx:sx + target_w]


def open_ffmpeg_writer(out_path: str, fps: float, w: int, h: int, use_nvenc: bool):
    """Open an ffmpeg subprocess stdin pipe for fast streaming video encoding."""
    codec = "h264_nvenc" if use_nvenc else "libx264"
    preset = "p4" if use_nvenc else "veryfast"
    cmd = [
        "ffmpeg", "-y", "-nostdin",
        "-hide_banner", "-loglevel", "error",
        "-f", "rawvideo",
        "-vcodec", "rawvideo",
        "-s", f"{w}x{h}",
        "-pix_fmt", "rgb24",
        "-r", f"{fps:.6f}",
        "-i", "-",
        "-c:v", codec,
        "-preset", preset,
        "-pix_fmt", "yuv420p",
        out_path,
    ]
    return subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)


def mux_audio(source_video: str, silent_video: str, output_video: str):
    """Mux the original audio from source_video into silent_video -> output_video."""
    if not check_ffmpeg():
        print("⚠️  ffmpeg not found; outputting silent video only.", file=sys.stderr)
        shutil.copy2(silent_video, output_video)
        return

    try:
        probe = subprocess.run(
            ["ffprobe", "-v", "quiet", "-show_streams", "-of", "csv=p=0", source_video],
            stdin=subprocess.DEVNULL,
            capture_output=True, text=True,
        )
        has_audio = "audio" in probe.stdout.lower() if probe.stdout else False
    except Exception:
        has_audio = False

    if not has_audio:
        print("ℹ️  Source video has no audio track; copying video only.", flush=True)
        shutil.copy2(silent_video, output_video)
        return

    cmd = [
        "ffmpeg", "-y", "-nostdin",
        "-hide_banner", "-loglevel", "error",
        "-i", silent_video,
        "-i", source_video,
        "-c:v", "copy",
        "-c:a", "aac",
        "-map", "0:v:0",
        "-map", "1:a:0",
        "-shortest",
        output_video,
    ]
    result = subprocess.run(cmd, stdin=subprocess.DEVNULL, capture_output=True, text=True)
    if result.returncode != 0:
        print(f"⚠️  FFmpeg mux failed: {result.stderr.strip()}", file=sys.stderr)
        shutil.copy2(silent_video, output_video)
    else:
        print(f"✅ Audio muxed successfully: {output_video}", flush=True)


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------

def main():
    parser = argparse.ArgumentParser(
        description="Convert a video into a monochrome number-grid (luminance-mapped digit) video."
    )
    parser.add_argument("input", help="Path to input video file")
    parser.add_argument("output", nargs="?", default="output_numbers.mp4",
                        help="Path for output MP4 (default: output_numbers.mp4)")
    parser.add_argument("--cols", type=int, default=80,
                        help="Number of character columns (default: 80)")
    parser.add_argument("--mode", choices=["digits", "matrix-resolve"],
                        default="digits",
                        help="Rendering mode (default: digits)")
    parser.add_argument("--ramp", default="0123456789",
                        help="Digit/character ramp: numbers, terminal, custom, blocky, or custom string")
    parser.add_argument("--contrast", type=float, default=1.5,
                        help="Contrast boost factor around mid-gray (default: 1.5)")
    parser.add_argument("--clahe-clip", type=float, default=2.0,
                        help="CLAHE clip limit (0 disables CLAHE, default: 2.0)")
    parser.add_argument("--dark-threshold", type=int, default=12,
                        help="Luminance floor 0-255 below which cells stay black/transparent (default: 12)")
    parser.add_argument("--gamma", type=float, default=1.0,
                        help="Brightness gamma curve (<1 brighter midtones, >1 deeper darks, default: 1.0)")
    parser.add_argument("--invert", action="store_true",
                        help="Invert luminance mapping (bright areas become dark, dark become bright)")
    parser.add_argument("--resolve-frames", type=int, default=5,
                        help="Temporal blend window size in matrix-resolve mode (default: 5)")
    parser.add_argument("--target-res", default="",
                        help="Target resolution: Original, HD, Full HD, 2K, 4K (preserves aspect ratio), or WxH")
    parser.add_argument("--font", default="",
                        help="TTF font file for rendering characters (default: system monospace)")
    parser.add_argument("--char-scale", type=float, default=1.0,
                        help="Overall character size multiplier (default: 1.0, range: 0.2-3.0)")
    parser.add_argument("--color-amount", type=float, default=0.0,
                        help="Color blend 0.0 (monochrome B&W) to 1.0 (full source color), default: 0.0")

    args = parser.parse_args()

    input_path = os.path.abspath(args.input)
    output_path = os.path.abspath(args.output)
    if not output_path.lower().endswith(".mp4"):
        output_path += ".mp4"

    if not os.path.exists(input_path):
        print(f"❌ Input file not found: {input_path}", file=sys.stderr)
        sys.exit(1)

    ramp_str = RAMPS.get(args.ramp.lower(), args.ramp)
    if args.ramp.lower() in {"digits", "0-9"}:
        ramp_str = RAMPS["numbers"]

    RES_SHORT_SIDE = {
        "hd": 720,
        "full hd": 1080,
        "fullhd": 1080,
        "fhd": 1080,
        "2k": 1440,
        "qhd": 1440,
        "4k": 2160,
        "uhd": 2160,
    }

    target_w, target_h = None, None
    preset_short = None
    res_arg = args.target_res.strip()
    if res_arg and res_arg.lower() != "original":
        if res_arg.lower() in RES_SHORT_SIDE:
            preset_short = RES_SHORT_SIDE[res_arg.lower()]
        else:
            try:
                tw, th = res_arg.lower().split("x")
                target_w, target_h = int(tw), int(th)
            except ValueError:
                print("❌ Invalid --target-res: use HD, Full HD, 2K, 4K, Original, or WxH", file=sys.stderr)
                sys.exit(1)

    cap = cv2.VideoCapture(input_path)
    if not cap.isOpened():
        print(f"❌ Cannot open video: {input_path}", file=sys.stderr)
        sys.exit(1)

    fps = cap.get(cv2.CAP_PROP_FPS)
    if fps <= 0:
        fps = 30.0
    orig_w = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH))
    orig_h = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
    total_frames = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))

    if preset_short is not None:
        if orig_w >= orig_h:
            disp_h = preset_short
            disp_w = int(round(preset_short * (orig_w / orig_h)))
        else:
            disp_w = preset_short
            disp_h = int(round(preset_short * (orig_h / orig_w)))
        target_w, target_h = disp_w, disp_h
    else:
        disp_w = target_w if target_w else orig_w
        disp_h = target_h if target_h else orig_h
    # Ensure even dimensions for H.264 yuv420p
    disp_w -= disp_w % 2
    disp_h -= disp_h % 2

    print(f"📹 Video: {orig_w}x{orig_h} -> {disp_w}x{disp_h} @ {fps:.2f}fps ({total_frames} frames)", flush=True)

    # Pre-build glyph atlas once
    atlas = GlyphAtlas(
        disp_w, disp_h, args.cols, ramp_str,
        font_path=args.font, char_scale=args.char_scale,
    )
    print(f"🔤 Grid: {atlas.cols}x{atlas.rows} cells ({atlas.cell_w}x{atlas.cell_h}px each)", flush=True)

    tmp_silent = output_path + ".tmp.mp4"
    has_ffmpeg = check_ffmpeg()
    use_nvenc = check_nvenc() if has_ffmpeg else False

    ff_proc = None
    cv_writer = None

    if has_ffmpeg:
        ff_proc = open_ffmpeg_writer(tmp_silent, fps, disp_w, disp_h, use_nvenc)
        enc_label = "h264_nvenc (GPU)" if use_nvenc else "libx264 (CPU)"
        print(f"⚡ Streaming to ffmpeg [{enc_label}]...", flush=True)
    else:
        fourcc = cv2.VideoWriter_fourcc(*"mp4v")
        cv_writer = cv2.VideoWriter(tmp_silent, fourcc, fps, (disp_w, disp_h))
        print("🎞️  Streaming to OpenCV VideoWriter (ffmpeg not found)...", flush=True)

    resolve_window = deque(maxlen=max(1, args.resolve_frames)) if args.mode == "matrix-resolve" else None
    frame_idx = 0

    try:
        while True:
            ret, frame = cap.read()
            if not ret:
                break

            if target_w and target_h:
                frame = resize_center_fit(frame, disp_w, disp_h)
            elif frame.shape[1] != disp_w or frame.shape[0] != disp_h:
                frame = frame[:disp_h, :disp_w]

            rendered_rgb = atlas.render(
                frame,
                contrast_boost=args.contrast,
                clahe_clip=args.clahe_clip,
                dark_threshold=args.dark_threshold,
                gamma=args.gamma,
                invert=args.invert,
                color_amount=args.color_amount,
            )

            if resolve_window is not None:
                resolve_window.append(rendered_rgb)
                if len(resolve_window) > 1:
                    rendered_rgb = np.mean(np.stack(resolve_window, axis=0), axis=0).astype(np.uint8)

            if ff_proc is not None:
                try:
                    ff_proc.stdin.write(rendered_rgb.tobytes())
                except BrokenPipeError:
                    # Fallback to libx264 if NVENC failed on first write
                    err = ff_proc.stderr.read().decode(errors="replace") if ff_proc.stderr else ""
                    raise RuntimeError(f"FFmpeg pipe closed unexpectedly: {err}")
            else:
                cv_writer.write(cv2.cvtColor(rendered_rgb, cv2.COLOR_RGB2BGR))

            frame_idx += 1
            if frame_idx % 5 == 0 or frame_idx == total_frames:
                print(f"PROGRESS:{frame_idx}/{max(total_frames, frame_idx)}", flush=True)
    finally:
        cap.release()
        if ff_proc is not None:
            print("🎞️ Finalizing video stream...", flush=True)
            if ff_proc.stdin:
                ff_proc.stdin.close()
            ret_code = ff_proc.wait()
            if ret_code != 0:
                stderr_out = ff_proc.stderr.read().decode(errors="replace") if ff_proc.stderr else ""
                print(f"❌ FFmpeg encoding failed ({ret_code}): {stderr_out}", file=sys.stderr)
                sys.exit(1)
        if cv_writer is not None:
            cv_writer.release()

    print("🔊 Muxing audio...", flush=True)
    mux_audio(input_path, tmp_silent, output_path)
    if os.path.exists(tmp_silent):
        os.remove(tmp_silent)

    print(f"🎬 Done! Output: {output_path}", flush=True)


if __name__ == "__main__":
    main()
