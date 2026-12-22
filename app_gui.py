#!/usr/bin/env python3
"""Number Video Studio — Modern Rounded Dark/Light GUI with Dual Previews & Color Control."""

from collections import deque
import os
import subprocess
import sys
import threading
import time
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageTk

from video_to_number_video import GlyphAtlas, RAMPS


# ---------------------------------------------------------------------------
# Themes (Dark & Light)
# ---------------------------------------------------------------------------
THEMES = {
    "dark": {
        "BG_ROOT": "#0B0F17",
        "BG_CARD": "#141A26",
        "BG_INPUT": "#1C2434",
        "BG_SEG": "#101520",
        "BORDER": "#263044",
        "BORDER_INPUT": "#313D54",
        "FG_PRIMARY": "#F1F5F9",
        "FG_SECONDARY": "#94A3B8",
        "FG_MUTED": "#64748B",
        "ACCENT": "#10B981",
        "ACCENT_HOVER": "#059669",
        "ACCENT_INDIGO": "#6366F1",
        "ACCENT_SOFT": "#282D5E",
        "PILL_OK_BG": "#103024",
        "PILL_OK_FG": "#34D399",
        "PILL_WARN_BG": "#332615",
        "PILL_WARN_FG": "#FBBF24",
        "PILL_ERR_BG": "#3B181E",
        "PILL_ERR_FG": "#F87171",
        "PILL_IDLE_BG": "#1C2434",
        "PILL_IDLE_FG": "#94A3B8",
        "BTN_SEC": "#1E2738",
        "BTN_SEC_HOVER": "#2A354B",
        "BTN_SEC_DIS": "#161D2B",
    },
    "light": {
        "BG_ROOT": "#F1F5F9",
        "BG_CARD": "#FFFFFF",
        "BG_INPUT": "#F8FAFC",
        "BG_SEG": "#E9EEF5",
        "BORDER": "#CBD5E1",
        "BORDER_INPUT": "#CBD5E1",
        "FG_PRIMARY": "#0F172A",
        "FG_SECONDARY": "#475569",
        "FG_MUTED": "#94A3B8",
        "ACCENT": "#10B981",
        "ACCENT_HOVER": "#059669",
        "ACCENT_INDIGO": "#4F46E5",
        "ACCENT_SOFT": "#E0E7FF",
        "PILL_OK_BG": "#D1FAE5",
        "PILL_OK_FG": "#059669",
        "PILL_WARN_BG": "#FEF3C7",
        "PILL_WARN_FG": "#D97706",
        "PILL_ERR_BG": "#FEE2E2",
        "PILL_ERR_FG": "#DC2626",
        "PILL_IDLE_BG": "#E2E8F0",
        "PILL_IDLE_FG": "#475569",
        "BTN_SEC": "#E2E8F0",
        "BTN_SEC_HOVER": "#CBD5E1",
        "BTN_SEC_DIS": "#F1F5F9",
    },
}

RAMP_PRESETS = [
    "0123456789",
    " .:-=+*#%@",
    "1798642350",
    "000111222333444555666777888999",
    " ░▒▓█",
    "Custom",
]

RES_PRESETS = [
    "Original",
    "HD",
    "Full HD",
    "2K",
    "4K",
]


def _rounded_poly_points(x1: float, y1: float, x2: float, y2: float, r: float):
    r = min(r, (x2 - x1) / 2.0, (y2 - y1) / 2.0)
    return [
        x1 + r, y1,
        x2 - r, y1,
        x2, y1,
        x2, y1 + r,
        x2, y2 - r,
        x2, y2,
        x2 - r, y2,
        x1 + r, y2,
        x1, y2,
        x1, y2 - r,
        x1, y1 + r,
        x1, y1,
    ]


class RoundedCard(tk.Canvas):
    """Canvas-backed card with smooth rounded corners holding an inner content frame."""

    def __init__(self, parent, title: str, radius: int = 14, pad_x: int = 12, pad_y: int = 6):
        super().__init__(parent, highlightthickness=0, bd=0)
        self.radius = radius
        self.pad_x = pad_x
        self.pad_y = pad_y
        self._bg_outer = "#0B0F17"
        self._bg_card = "#141A26"
        self._border = "#263044"
        self._last_h = 0

        self.inner = tk.Frame(self)
        self.title_lbl = tk.Label(self.inner, text=title, font=("Segoe UI", 8, "bold"))
        self.title_lbl.pack(anchor="w", pady=(0, 4))

        self._win_id = self.create_window(pad_x, pad_y, window=self.inner, anchor="nw")
        self.bind("<Configure>", self._redraw)
        self.inner.bind("<Configure>", self._sync_height)

    def _sync_height(self, _event=None):
        req_h = self.inner.winfo_reqheight() + self.pad_y * 2
        if self._last_h != req_h:
            self._last_h = req_h
            self.configure(height=req_h)

    def _redraw(self, event=None):
        w = event.width if event else self.winfo_width()
        h = event.height if event else self.winfo_height()
        if w < 10 or h < 10:
            return
        self.itemconfig(self._win_id, width=max(10, w - self.pad_x * 2), height=max(10, h - self.pad_y * 2))
        self.delete("card_bg")
        pts = _rounded_poly_points(1, 1, w - 2, h - 2, self.radius)
        self.create_polygon(pts, smooth=True, fill=self._bg_card, outline=self._border, width=1, tags="card_bg")
        self.tag_lower("card_bg")

    def set_theme(self, bg_outer: str, bg_card: str, border: str, fg_title: str):
        self._bg_outer = bg_outer
        self._bg_card = bg_card
        self._border = border
        self.configure(bg=bg_outer)
        self.inner.configure(bg=bg_card)
        self.title_lbl.configure(bg=bg_card, fg=fg_title)
        self._redraw()


class RoundedButton(tk.Canvas):
    """Smooth rounded pill/button widget with hover and disabled states."""

    def __init__(
        self,
        parent,
        text: str,
        command,
        height: int = 28,
        radius: int = 10,
        pad_x: int = 14,
        font=("Segoe UI", 9, "bold"),
        state: str = "normal",
    ):
        super().__init__(parent, height=height, highlightthickness=0, bd=0, cursor="hand2")
        self._text = text
        self._command = command
        self._height = height
        self._radius = radius
        self._pad_x = pad_x
        self._font = font
        self._state = state
        self._hover = False

        self._parent_bg = "#141A26"
        self._bg = "#1E2738"
        self._bg_hover = "#2A354B"
        self._bg_dis = "#161D2B"
        self._fg = "#F1F5F9"
        self._fg_dis = "#64748B"

        self._text_id = self.create_text(0, 0, text=text, font=font)
        self._fit_width()

        self.bind("<Configure>", lambda _e: self._draw())
        self.bind("<Enter>", self._on_enter)
        self.bind("<Leave>", self._on_leave)
        self.bind("<Button-1>", self._on_click)

    def _fit_width(self):
        bbox = self.bbox(self._text_id)
        tw = (bbox[2] - bbox[0]) if bbox else len(self._text) * 7
        self.configure(width=tw + self._pad_x * 2)

    def configure_colors(self, parent_bg: str, bg: str, bg_hover: str, bg_dis: str, fg: str, fg_dis: str):
        self._parent_bg = parent_bg
        self._bg = bg
        self._bg_hover = bg_hover
        self._bg_dis = bg_dis
        self._fg = fg
        self._fg_dis = fg_dis
        self.configure(bg=parent_bg)
        self._draw()

    def set_text(self, text: str):
        self._text = text
        self.itemconfig(self._text_id, text=text)
        self._fit_width()
        self._draw()

    def set_state(self, state: str):
        self._state = state
        self.configure(cursor="hand2" if state == "normal" else "arrow")
        self._draw()

    def _on_enter(self, _e):
        if self._state == "normal":
            self._hover = True
            self._draw()

    def _on_leave(self, _e):
        self._hover = False
        self._draw()

    def _on_click(self, _e):
        if self._state == "normal" and callable(self._command):
            self._command()

    def _draw(self):
        w = max(20, self.winfo_width())
        h = max(16, self.winfo_height())
        self.delete("btn_bg")
        if self._state != "normal":
            fill = self._bg_dis
            fg = self._fg_dis
        elif self._hover:
            fill = self._bg_hover
            fg = self._fg
        else:
            fill = self._bg
            fg = self._fg
        pts = _rounded_poly_points(1, 1, w - 2, h - 2, self._radius)
        self.create_polygon(pts, smooth=True, fill=fill, outline="", tags="btn_bg")
        self.tag_lower("btn_bg")
        self.coords(self._text_id, w / 2, h / 2)
        self.itemconfig(self._text_id, fill=fg)


def build_app_icon_image(size: int = 64) -> Image.Image:
    """Generate a crisp rounded app logo image for the window/taskbar icon."""
    img = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    d.rounded_rectangle([2, 2, size - 3, size - 3], radius=size // 4, fill=(16, 185, 129, 255))
    d.rounded_rectangle([6, 6, size - 7, size - 7], radius=size // 5, fill=(20, 26, 38, 255))
    # Stylized 2x2 digit grid dots/bars
    step = size // 4
    d.text((step - 2, step - 6), "0 1", fill=(52, 211, 153, 255))
    d.text((step - 2, step * 2 - 2), "8 9", fill=(241, 245, 249, 255))
    return img


class NumberVideoApp:
    def __init__(self, root: tk.Tk):
        self.root = root
        self.root.title("Number Video Studio")
        self.root.geometry("900x650")
        self.root.minsize(700, 520)

        self.theme_name = "dark"
        self.c = THEMES[self.theme_name]

        self.current_process = None
        self.is_cancelled = False
        self.start_time = 0.0
        self.last_output_path = ""
        self.sample_frame_bgr = None
        self.src_preview_photo = None
        self.out_preview_photo = None
        self._preview_job = None
        self._app_icon_photo = None

        try:
            self._app_icon_photo = ImageTk.PhotoImage(build_app_icon_image(64))
            self.root.iconphoto(True, self._app_icon_photo)
        except Exception:
            pass

        self._style = ttk.Style()
        try:
            self._style.theme_use("clam")
        except Exception:
            pass

        self._build_ui()
        self._apply_theme()
        self._on_ramp_select()

    # -----------------------------------------------------------------------
    # UI Construction
    # -----------------------------------------------------------------------
    def _build_ui(self):
        self.canvas = tk.Canvas(self.root, highlightthickness=0, bd=0)
        self.scrollbar = ttk.Scrollbar(self.root, orient="vertical", command=self.canvas.yview)
        self.outer = tk.Frame(self.canvas, padx=16, pady=6)

        self._win_id = self.canvas.create_window((0, 0), window=self.outer, anchor="nw")
        self.canvas.configure(yscrollcommand=self.scrollbar.set)
        self.canvas.pack(side="left", fill="both", expand=True)
        self._scrollbar_visible = False

        def _on_canvas_configure(event):
            req_h = self.outer.winfo_reqheight()
            self.canvas.itemconfig(self._win_id, width=event.width, height=max(event.height, req_h))
            self._update_wraplengths(event.width)
            if event.height < req_h and not self._scrollbar_visible:
                self.scrollbar.pack(side="right", fill="y")
                self._scrollbar_visible = True
            elif event.height >= req_h and self._scrollbar_visible:
                self.scrollbar.pack_forget()
                self._scrollbar_visible = False

        self.canvas.bind("<Configure>", _on_canvas_configure)
        self.outer.bind("<Configure>", lambda _e: self.canvas.configure(scrollregion=self.canvas.bbox("all")))
        self.root.bind_all(
            "<MouseWheel>",
            lambda e: self.canvas.yview_scroll(int(-1 * (e.delta / 120)), "units")
            if self._scrollbar_visible else None,
        )

        # ---- Header ----
        self.header = tk.Frame(self.outer)
        self.header.pack(fill="x", pady=(0, 6))

        self.logo_canvas = tk.Canvas(self.header, width=38, height=38, highlightthickness=0, bd=0)
        self.logo_canvas.pack(side="left", padx=(0, 10))

        title_col = tk.Frame(self.header)
        title_col.pack(side="left", fill="x", expand=True)
        self.title_col = title_col

        top_title_row = tk.Frame(title_col)
        top_title_row.pack(anchor="w")
        self.top_title_row = top_title_row

        self.lbl_title = tk.Label(top_title_row, text="Number Video Studio", font=("Segoe UI", 15, "bold"))
        self.lbl_title.pack(side="left")

        self.pill_canvas = tk.Canvas(top_title_row, width=108, height=22, highlightthickness=0, bd=0)
        self.pill_canvas.pack(side="left", padx=(10, 0))
        self._pill_text = "• READY"
        self._pill_kind = "ok"

        self.lbl_subtitle = tk.Label(
            title_col, text="Video-to-digit, ASCII, color & emoji grid renderer", font=("Segoe UI", 8)
        )
        self.lbl_subtitle.pack(anchor="w")

        self.btn_theme = RoundedButton(
            self.header, text="☀ Light", command=self.toggle_theme, height=28, radius=12, pad_x=12
        )
        self.btn_theme.pack(side="right", anchor="center")

        # ---- Card 1: SOURCE & OUTPUT (with Dual Separate Preview Windows) ----
        self.card_source = RoundedCard(self.outer, "SOURCE & OUTPUT", radius=14, pad_x=12, pad_y=6)
        self.card_source.pack(fill="x")
        src_body = tk.Frame(self.card_source.inner)
        src_body.pack(fill="x")
        self.src_body = src_body

        # Preview 1: SOURCE
        self.src_preview_box = tk.Frame(src_body, width=172, height=98, highlightthickness=1)
        self.src_preview_box.pack(side="left", padx=(0, 8))
        self.src_preview_box.pack_propagate(False)
        self.lbl_src_preview = tk.Label(self.src_preview_box, text="Source\nPreview", font=("Segoe UI", 8), justify="center")
        self.lbl_src_preview.pack(fill="both", expand=True)
        self.lbl_src_tag = tk.Label(self.src_preview_box, text="SOURCE", font=("Segoe UI", 7, "bold"), padx=5, pady=1)
        self.lbl_src_tag.place(relx=0.04, rely=0.92, anchor="sw")

        # Preview 2: OUTPUT
        self.out_preview_box = tk.Frame(src_body, width=172, height=98, highlightthickness=1)
        self.out_preview_box.pack(side="left", padx=(0, 12))
        self.out_preview_box.pack_propagate(False)
        self.lbl_out_preview = tk.Label(self.out_preview_box, text="Output\nPreview", font=("Segoe UI", 8), justify="center")
        self.lbl_out_preview.pack(fill="both", expand=True)
        self.lbl_out_tag = tk.Label(self.out_preview_box, text="OUTPUT", font=("Segoe UI", 7, "bold"), padx=5, pady=1)
        self.lbl_out_tag.place(relx=0.04, rely=0.92, anchor="sw")

        # Right: Paths
        paths_col = tk.Frame(src_body)
        paths_col.pack(side="left", fill="both", expand=True)
        self.paths_col = paths_col

        self.lbl_in_hdr = tk.Label(paths_col, text="Input Video", font=("Segoe UI", 8, "bold"))
        self.lbl_in_hdr.pack(anchor="w")
        row_in = tk.Frame(paths_col)
        row_in.pack(fill="x", pady=(2, 2))
        self.row_in = row_in
        self.entry_input = self._make_entry(row_in)
        self.entry_input.pack(side="left", fill="x", expand=True, ipady=3, padx=(0, 6))
        self.btn_browse_in = RoundedButton(row_in, "Browse...", self.browse_input, height=26, radius=10, pad_x=10)
        self.btn_browse_in.pack(side="right")

        self.lbl_video_info = tk.Label(paths_col, text="No video selected", font=("Segoe UI", 8))
        self.lbl_video_info.pack(anchor="w", pady=(0, 3))

        self.lbl_out_hdr = tk.Label(paths_col, text="Output Video (.mp4)", font=("Segoe UI", 8, "bold"))
        self.lbl_out_hdr.pack(anchor="w")
        row_out = tk.Frame(paths_col)
        row_out.pack(fill="x", pady=(2, 0))
        self.row_out = row_out
        self.entry_output = self._make_entry(row_out)
        self.entry_output.pack(side="left", fill="x", expand=True, ipady=3, padx=(0, 6))
        self.btn_browse_out = RoundedButton(row_out, "Change", self.browse_output, height=26, radius=10, pad_x=10)
        self.btn_browse_out.pack(side="right")

        # ---- Middle Row: 2 Side-by-Side Rounded Cards ----
        self.mid_row = tk.Frame(self.outer)
        self.mid_row.pack(fill="both", expand=True, pady=6)
        self.mid_row.columnconfigure(0, weight=1, uniform="mid")
        self.mid_row.columnconfigure(1, weight=1, uniform="mid")
        self.mid_row.rowconfigure(0, weight=1)

        # Left Card: STYLE & CHARACTER MAPPING
        left_wrap = tk.Frame(self.mid_row)
        left_wrap.grid(row=0, column=0, sticky="nsew", padx=(0, 6))
        self.left_wrap = left_wrap
        self.card_style = RoundedCard(left_wrap, "STYLE & CHARACTER MAPPING", radius=14, pad_x=12, pad_y=6)
        self.card_style.pack(fill="both", expand=True)
        cs = self.card_style.inner

        self.lbl_mode_hdr = tk.Label(cs, text="Render Mode", font=("Segoe UI", 8, "bold"))
        self.lbl_mode_hdr.pack(anchor="w", pady=(0, 2))
        self.seg_frame = tk.Frame(cs, padx=2, pady=2)
        self.seg_frame.pack(fill="x", pady=(0, 6))
        self.mode_var = tk.StringVar(value="digits")
        self.btn_mode_digits = tk.Button(
            self.seg_frame, text="Digits (Live)", font=("Segoe UI", 8, "bold"),
            relief="flat", bd=0, pady=3, cursor="hand2",
            command=lambda: self._set_mode("digits"),
        )
        self.btn_mode_digits.pack(side="left", fill="x", expand=True, padx=(0, 2))
        self.btn_mode_resolve = tk.Button(
            self.seg_frame, text="Matrix-Resolve", font=("Segoe UI", 8, "bold"),
            relief="flat", bd=0, pady=3, cursor="hand2",
            command=lambda: self._set_mode("matrix-resolve"),
        )
        self.btn_mode_resolve.pack(side="left", fill="x", expand=True, padx=(2, 0))

        self.lbl_preset_hdr = tk.Label(cs, text="Character Preset", font=("Segoe UI", 8, "bold"))
        self.lbl_preset_hdr.pack(anchor="w", pady=(0, 2))
        preset_inv_row = tk.Frame(cs)
        preset_inv_row.pack(fill="x", pady=(0, 6))
        self.inv_row = preset_inv_row

        self.combo_ramp = ttk.Combobox(preset_inv_row, values=RAMP_PRESETS, state="readonly")
        self.combo_ramp.set("0123456789")
        self.combo_ramp.bind("<<ComboboxSelected>>", self._on_ramp_select)
        self.combo_ramp.pack(side="left", fill="x", expand=True, padx=(0, 10))

        self.invert_var = tk.BooleanVar(value=False)
        self.switch_canvas = tk.Canvas(preset_inv_row, width=38, height=20, highlightthickness=0, cursor="hand2")
        self.switch_canvas.pack(side="right")
        self.switch_canvas.bind("<Button-1>", lambda _e: self._toggle_invert())
        self.lbl_invert = tk.Label(preset_inv_row, text="Invert", font=("Segoe UI", 8, "bold"))
        self.lbl_invert.pack(side="right", padx=(0, 5))

        self.lbl_custom_hdr = tk.Label(cs, text="Custom Chars (active when 'Custom' selected)", font=("Segoe UI", 8, "bold"))
        self.lbl_custom_hdr.pack(anchor="w", pady=(0, 2))
        row_custom = tk.Frame(cs)
        row_custom.pack(fill="x", pady=(0, 6))
        self.row_custom = row_custom
        self.entry_custom_ramp = self._make_entry(row_custom)
        self.entry_custom_ramp.pack(side="left", fill="x", expand=True, ipady=3, padx=(0, 6))
        self.entry_custom_ramp.bind("<KeyRelease>", lambda _e: self._schedule_preview())
        self.btn_clear_custom = RoundedButton(row_custom, "Clear", self._clear_custom_chars, height=26, radius=10, pad_x=10)
        self.btn_clear_custom.pack(side="right")

        self.lbl_font_hdr = tk.Label(cs, text="Custom Font (.ttf)", font=("Segoe UI", 8, "bold"))
        self.lbl_font_hdr.pack(anchor="w", pady=(0, 2))
        row_font = tk.Frame(cs)
        row_font.pack(fill="x")
        self.row_font = row_font
        self.entry_font = self._make_entry(row_font)
        self.entry_font.pack(side="left", fill="x", expand=True, ipady=3, padx=(0, 6))
        self.btn_browse_font = RoundedButton(row_font, "Browse...", self.browse_font, height=26, radius=10, pad_x=10)
        self.btn_browse_font.pack(side="right")

        # Right Card: GRID & LUMINANCE TUNING
        right_wrap = tk.Frame(self.mid_row)
        right_wrap.grid(row=0, column=1, sticky="nsew", padx=(6, 0))
        self.right_wrap = right_wrap
        self.card_tuning = RoundedCard(right_wrap, "GRID & LUMINANCE TUNING", radius=14, pad_x=12, pad_y=6)
        self.card_tuning.pack(fill="both", expand=True)

        self.tune_grid = tk.Frame(self.card_tuning.inner)
        self.tune_grid.pack(fill="both", expand=True)
        for col_i in range(3):
            self.tune_grid.columnconfigure(col_i, weight=1, uniform="tg")
        for row_i in range(3):
            self.tune_grid.rowconfigure(row_i, weight=1)

        self.tune_labels = []
        self.tune_frames = []
        self.spinboxes = []

        def add_tune(r, c, label_text, widget_fn):
            cell = tk.Frame(self.tune_grid)
            cell.grid(row=r, column=c, sticky="ew", padx=4, pady=2)
            self.tune_frames.append(cell)
            lbl = tk.Label(cell, text=label_text, font=("Segoe UI", 8, "bold"))
            lbl.pack(anchor="w", pady=(0, 1))
            self.tune_labels.append(lbl)
            w = widget_fn(cell)
            w.pack(fill="x", ipady=1)
            return w

        self.spin_cols = add_tune(0, 0, "Columns", lambda p: self._make_spinbox(p, 20, 300, 5, "80"))
        self.spin_char_scale = add_tune(0, 1, "Char Size", lambda p: self._make_spinbox(p, 0.3, 2.5, 0.1, "1.0"))
        self.spin_color = add_tune(0, 2, "Color (0-1)", lambda p: self._make_spinbox(p, 0.0, 1.0, 0.1, "0.0"))
        self.spin_contrast = add_tune(1, 0, "Contrast", lambda p: self._make_spinbox(p, 0.5, 3.0, 0.1, "1.5"))
        self.spin_clahe = add_tune(1, 1, "CLAHE Clip", lambda p: self._make_spinbox(p, 0.0, 10.0, 0.5, "2.0"))
        self.spin_dark = add_tune(1, 2, "Dark Floor", lambda p: self._make_spinbox(p, 0, 100, 2, "12"))
        self.spin_gamma = add_tune(2, 0, "Gamma", lambda p: self._make_spinbox(p, 0.3, 3.0, 0.1, "1.0"))
        self.spin_resolve = add_tune(2, 1, "Resolve Frames", lambda p: self._make_spinbox(p, 1, 50, 1, "5"))
        self.spin_resolve.configure(state="disabled")

        res_cell = tk.Frame(self.tune_grid)
        res_cell.grid(row=2, column=2, sticky="ew", padx=4, pady=2)
        self.tune_frames.append(res_cell)
        self.lbl_res_hdr = tk.Label(res_cell, text="Target Res", font=("Segoe UI", 8, "bold"))
        self.lbl_res_hdr.pack(anchor="w", pady=(0, 1))
        self.tune_labels.append(self.lbl_res_hdr)
        self.combo_res = ttk.Combobox(res_cell, values=RES_PRESETS, state="readonly", width=10)
        self.combo_res.set("Original")
        self.combo_res.pack(fill="x", ipady=1)

        for sb in self.spinboxes:
            sb.bind("<KeyRelease>", lambda _e: self._schedule_preview())

        # ---- Card 4: RENDER & PROGRESS ----
        self.card_render = RoundedCard(self.outer, "RENDER & PROGRESS", radius=14, pad_x=12, pad_y=6)
        self.card_render.pack(fill="x")
        cr = self.card_render.inner

        self.progress_bar = ttk.Progressbar(
            cr, orient="horizontal", mode="determinate", maximum=100, style="Studio.Horizontal.TProgressbar"
        )
        self.progress_bar.pack(fill="x", pady=(0, 4))

        stat_row = tk.Frame(cr)
        stat_row.pack(fill="x")
        self.stat_row = stat_row
        self.lbl_status = tk.Label(stat_row, text="Ready to render.", font=("Segoe UI", 8))
        self.lbl_status.pack(side="left")
        self.lbl_pct = tk.Label(stat_row, text="0%", font=("Segoe UI", 8, "bold"))
        self.lbl_pct.pack(side="right")

        self.lbl_log = tk.Label(cr, text="", font=("Consolas", 8), anchor="w")
        self.lbl_log.pack(fill="x", pady=(1, 4))

        btn_row = tk.Frame(cr)
        btn_row.pack(fill="x")
        self.btn_row = btn_row

        self.btn_cancel = RoundedButton(btn_row, "Cancel", self.cancel_conversion, height=30, radius=12, pad_x=14, state="disabled")
        self.btn_cancel.pack(side="left", padx=(0, 8))

        self.btn_open_folder = RoundedButton(btn_row, "📂 Open Folder", self.open_output_folder, height=30, radius=12, pad_x=14, state="disabled")
        self.btn_open_folder.pack(side="left")

        self.btn_convert = RoundedButton(
            btn_row, "▶  Convert Video", self.start_conversion,
            height=32, radius=14, pad_x=20, font=("Segoe UI", 9, "bold"),
        )
        self.btn_convert.pack(side="right")

    def _make_entry(self, parent):
        return tk.Entry(parent, font=("Segoe UI", 9), relief="flat", highlightthickness=1)

    def _make_spinbox(self, parent, from_, to_, increment, default):
        sb = tk.Spinbox(
            parent,
            from_=from_,
            to=to_,
            increment=increment,
            width=6,
            font=("Segoe UI", 9),
            relief="flat",
            highlightthickness=1,
            command=self._schedule_preview,
        )
        sb.delete(0, tk.END)
        sb.insert(0, default)
        self.spinboxes.append(sb)
        return sb

    # -----------------------------------------------------------------------
    # Theme & Custom Drawing
    # -----------------------------------------------------------------------
    def toggle_theme(self):
        self.theme_name = "light" if self.theme_name == "dark" else "dark"
        self.c = THEMES[self.theme_name]
        self._apply_theme()

    def _draw_logo(self):
        c = self.c
        lc = self.logo_canvas
        lc.configure(bg=c["BG_ROOT"])
        lc.delete("all")
        pts = _rounded_poly_points(2, 2, 36, 36, 11)
        lc.create_polygon(pts, smooth=True, fill=c["BG_CARD"], outline=c["ACCENT"], width=2)
        lc.create_text(19, 13, text="0 1", fill=c["ACCENT"], font=("Consolas", 8, "bold"))
        lc.create_text(19, 25, text="8 9", fill=c["FG_PRIMARY"], font=("Consolas", 8, "bold"))

    def _draw_pill(self):
        c = self.c
        pc = self.pill_canvas
        pc.configure(bg=c["BG_ROOT"])
        pc.delete("all")
        mapping = {
            "ok": (c["PILL_OK_BG"], c["PILL_OK_FG"]),
            "warn": (c["PILL_WARN_BG"], c["PILL_WARN_FG"]),
            "err": (c["PILL_ERR_BG"], c["PILL_ERR_FG"]),
            "idle": (c["PILL_IDLE_BG"], c["PILL_IDLE_FG"]),
        }
        bg, fg = mapping.get(self._pill_kind, mapping["ok"])
        w = max(80, len(self._pill_text) * 7 + 18)
        pc.configure(width=w)
        pts = _rounded_poly_points(1, 1, w - 2, 20, 10)
        pc.create_polygon(pts, smooth=True, fill=bg, outline="")
        pc.create_text(w / 2, 11, text=self._pill_text, fill=fg, font=("Segoe UI", 8, "bold"))

    def _set_status_pill(self, text: str, kind: str):
        self._pill_text = text
        self._pill_kind = kind
        self._draw_pill()

    def _update_wraplengths(self, canvas_width: int):
        wrap = max(320, canvas_width - 80)
        self.lbl_status.configure(wraplength=max(240, wrap - 60))
        self.lbl_log.configure(wraplength=wrap)

    def _apply_theme(self):
        c = self.c
        self.root.configure(bg=c["BG_ROOT"])
        self.canvas.configure(bg=c["BG_ROOT"])
        self.outer.configure(bg=c["BG_ROOT"])
        self.header.configure(bg=c["BG_ROOT"])
        self.title_col.configure(bg=c["BG_ROOT"])
        self.top_title_row.configure(bg=c["BG_ROOT"])
        self.mid_row.configure(bg=c["BG_ROOT"])
        self.left_wrap.configure(bg=c["BG_ROOT"])
        self.right_wrap.configure(bg=c["BG_ROOT"])

        self.lbl_title.configure(bg=c["BG_ROOT"], fg=c["FG_PRIMARY"])
        self.lbl_subtitle.configure(bg=c["BG_ROOT"], fg=c["FG_SECONDARY"])
        self.btn_theme.set_text("🌙 Dark" if self.theme_name == "light" else "☀ Light")
        self.btn_theme.configure_colors(
            c["BG_ROOT"], c["BTN_SEC"], c["BTN_SEC_HOVER"], c["BTN_SEC_DIS"], c["FG_PRIMARY"], c["FG_MUTED"]
        )

        for card in (self.card_source, self.card_style, self.card_tuning, self.card_render):
            card.set_theme(c["BG_ROOT"], c["BG_CARD"], c["BORDER"], c["FG_PRIMARY"])

        for f in (self.src_body, self.paths_col, self.row_in, self.row_out,
                  self.inv_row, self.row_custom, self.row_font, self.tune_grid,
                  self.stat_row, self.btn_row, *self.tune_frames):
            f.configure(bg=c["BG_CARD"])

        for box, lbl, tag in (
            (self.src_preview_box, self.lbl_src_preview, self.lbl_src_tag),
            (self.out_preview_box, self.lbl_out_preview, self.lbl_out_tag),
        ):
            box.configure(bg=c["BG_SEG"], highlightbackground=c["BORDER"])
            lbl.configure(bg=c["BG_SEG"], fg=c["FG_MUTED"])
            tag.configure(bg=c["BG_CARD"], fg=c["FG_PRIMARY"])

        for lbl in (self.lbl_in_hdr, self.lbl_out_hdr, self.lbl_mode_hdr, self.lbl_preset_hdr,
                    self.lbl_invert, self.lbl_custom_hdr, self.lbl_font_hdr, *self.tune_labels):
            lbl.configure(bg=c["BG_CARD"], fg=c["FG_PRIMARY"])

        self.lbl_video_info.configure(bg=c["BG_CARD"], fg=c["FG_SECONDARY"])
        self.lbl_status.configure(bg=c["BG_CARD"], fg=c["FG_SECONDARY"])
        self.lbl_pct.configure(bg=c["BG_CARD"], fg=c["ACCENT"])
        self.lbl_log.configure(bg=c["BG_CARD"], fg=c["FG_MUTED"])

        for ent in (self.entry_input, self.entry_output, self.entry_custom_ramp, self.entry_font):
            ent.configure(
                bg=c["BG_INPUT"], fg=c["FG_PRIMARY"], insertbackground=c["FG_PRIMARY"],
                disabledbackground=c["BG_SEG"], disabledforeground=c["FG_MUTED"],
                highlightbackground=c["BORDER_INPUT"], highlightcolor=c["ACCENT"],
            )

        for sb in self.spinboxes:
            sb.configure(
                bg=c["BG_INPUT"], fg=c["FG_PRIMARY"], insertbackground=c["FG_PRIMARY"],
                buttonbackground=c["BG_INPUT"], disabledbackground=c["BG_SEG"],
                disabledforeground=c["FG_MUTED"], highlightbackground=c["BORDER_INPUT"],
                highlightcolor=c["ACCENT"],
            )

        for btn in (self.btn_browse_in, self.btn_browse_out, self.btn_clear_custom,
                    self.btn_browse_font, self.btn_cancel, self.btn_open_folder):
            btn.configure_colors(
                c["BG_CARD"], c["BTN_SEC"], c["BTN_SEC_HOVER"], c["BTN_SEC_DIS"], c["FG_PRIMARY"], c["FG_MUTED"]
            )

        self.btn_convert.configure_colors(
            c["BG_CARD"], c["ACCENT"], c["ACCENT_HOVER"], c["BTN_SEC_DIS"], "#FFFFFF", c["FG_MUTED"]
        )

        self._style.configure(
            "TCombobox",
            fieldbackground=c["BG_INPUT"], background=c["BTN_SEC"], foreground=c["FG_PRIMARY"],
            bordercolor=c["BORDER_INPUT"], arrowcolor=c["FG_PRIMARY"], padding=4,
        )
        self._style.map(
            "TCombobox",
            fieldbackground=[("readonly", c["BG_INPUT"])],
            foreground=[("readonly", c["FG_PRIMARY"])],
            selectbackground=[("readonly", c["BG_INPUT"])],
            selectforeground=[("readonly", c["FG_PRIMARY"])],
        )
        self.root.option_add("*TCombobox*Listbox.background", c["BG_INPUT"])
        self.root.option_add("*TCombobox*Listbox.foreground", c["FG_PRIMARY"])
        self.root.option_add("*TCombobox*Listbox.selectBackground", c["ACCENT"])
        self.root.option_add("*TCombobox*Listbox.selectForeground", "#FFFFFF")
        for cb in (self.combo_ramp, self.combo_res):
            try:
                pop = cb.tk.call("ttk::combobox::PopdownWindow", cb)
                cb.tk.call(
                    f"{pop}.f.l", "configure",
                    "-background", c["BG_INPUT"],
                    "-foreground", c["FG_PRIMARY"],
                    "-selectbackground", c["ACCENT"],
                    "-selectforeground", "#FFFFFF",
                )
            except Exception:
                pass
        self._style.configure(
            "Studio.Horizontal.TProgressbar",
            troughcolor=c["BG_INPUT"], background=c["ACCENT"], bordercolor=c["BORDER_INPUT"],
            lightcolor=c["ACCENT"], darkcolor=c["ACCENT"], thickness=8,
        )
        self._style.configure(
            "Vertical.TScrollbar",
            background=c["BTN_SEC"], troughcolor=c["BG_ROOT"],
            bordercolor=c["BG_ROOT"], arrowcolor=c["FG_SECONDARY"],
        )

        self.seg_frame.configure(bg=c["BG_SEG"], highlightbackground=c["BORDER"], highlightthickness=1)
        self._refresh_mode_buttons()
        self._draw_switch()
        self._draw_logo()
        self._draw_pill()
        self._apply_windows_titlebar_theme()

    def _apply_windows_titlebar_theme(self):
        if os.name != "nt":
            return
        try:
            import ctypes
            self.root.update_idletasks()
            hwnd = ctypes.windll.user32.GetParent(self.root.winfo_id())
            val = ctypes.c_int(1 if self.theme_name == "dark" else 0)
            res = ctypes.windll.dwmapi.DwmSetWindowAttribute(hwnd, 20, ctypes.byref(val), ctypes.sizeof(val))
            if res != 0:
                ctypes.windll.dwmapi.DwmSetWindowAttribute(hwnd, 19, ctypes.byref(val), ctypes.sizeof(val))
        except Exception:
            pass

    # -----------------------------------------------------------------------
    # Interactive Controls & Dual Live Previews
    # -----------------------------------------------------------------------
    def _set_mode(self, mode: str):
        self.mode_var.set(mode)
        self.spin_resolve.configure(state="normal" if mode == "matrix-resolve" else "disabled")
        self._refresh_mode_buttons()

    def _refresh_mode_buttons(self):
        c = self.c
        active = self.mode_var.get()
        for btn, val in ((self.btn_mode_digits, "digits"), (self.btn_mode_resolve, "matrix-resolve")):
            if active == val:
                btn.configure(bg=c["ACCENT_SOFT"], fg=c["FG_PRIMARY"], activebackground=c["ACCENT_SOFT"])
            else:
                btn.configure(bg=c["BG_SEG"], fg=c["FG_SECONDARY"], activebackground=c["BTN_SEC"])

    def _toggle_invert(self):
        self.invert_var.set(not self.invert_var.get())
        self._draw_switch()
        self._schedule_preview()

    def _draw_switch(self):
        c = self.c
        on = self.invert_var.get()
        self.switch_canvas.configure(bg=c["BG_CARD"])
        self.switch_canvas.delete("all")
        track_col = c["ACCENT"] if on else c["BG_INPUT"]
        self.switch_canvas.create_rectangle(2, 2, 36, 18, fill=track_col, outline=c["BORDER_INPUT"], width=1)
        kx = 20 if on else 4
        self.switch_canvas.create_oval(kx, 4, kx + 12, 16, fill="#FFFFFF", outline="")

    def _on_ramp_select(self, _event=None):
        is_custom = self.combo_ramp.get() == "Custom"
        self.entry_custom_ramp.configure(state="normal" if is_custom else "disabled")
        self.btn_clear_custom.set_state("normal" if is_custom else "disabled")
        if is_custom:
            self.entry_custom_ramp.focus_set()
        self._schedule_preview()

    def _clear_custom_chars(self):
        self.entry_custom_ramp.delete(0, tk.END)
        self._schedule_preview()

    def _schedule_preview(self):
        if self._preview_job is not None:
            self.root.after_cancel(self._preview_job)
        self._preview_job = self.root.after(180, self._update_live_preview)

    def _update_live_preview(self):
        self._preview_job = None
        if self.sample_frame_bgr is None:
            return
        try:
            pw, ph = 170, 96
            src_resized = cv2.resize(self.sample_frame_bgr, (pw, ph), interpolation=cv2.INTER_AREA)
            orig_rgb = cv2.cvtColor(src_resized, cv2.COLOR_BGR2RGB)
            self.src_preview_photo = ImageTk.PhotoImage(Image.fromarray(orig_rgb))
            self.lbl_src_preview.configure(image=self.src_preview_photo, text="")

            if self.combo_ramp.get() == "Custom":
                ramp_val = self.entry_custom_ramp.get() or "0123456789"
            else:
                ramp_val = self.combo_ramp.get()
            ramp_val = RAMPS.get(ramp_val.lower(), ramp_val)

            cols = max(20, min(300, int(self.spin_cols.get())))
            char_scale = float(self.spin_char_scale.get())
            color_amount = float(self.spin_color.get())
            contrast = float(self.spin_contrast.get())
            clahe = float(self.spin_clahe.get())
            dark_t = int(self.spin_dark.get())
            gamma = float(self.spin_gamma.get())
            font_path = self.entry_font.get().strip()

            prev_cols = max(14, int(cols * 0.42))
            atlas = GlyphAtlas(pw, ph, prev_cols, ramp_val, font_path=font_path, char_scale=char_scale)
            rendered_rgb = atlas.render(
                src_resized,
                contrast_boost=contrast,
                clahe_clip=clahe,
                dark_threshold=dark_t,
                gamma=gamma,
                invert=self.invert_var.get(),
                color_amount=color_amount,
            )
            self.out_preview_photo = ImageTk.PhotoImage(Image.fromarray(rendered_rgb))
            self.lbl_out_preview.configure(image=self.out_preview_photo, text="")
        except Exception:
            pass

    # -----------------------------------------------------------------------
    # File Browsers & Metadata
    # -----------------------------------------------------------------------
    def browse_input(self):
        path = filedialog.askopenfilename(
            title="Select input video",
            filetypes=[("Video files", "*.mp4 *.mov *.mkv *.avi *.webm"), ("All files", "*.*")],
        )
        if not path:
            return
        self.entry_input.delete(0, tk.END)
        self.entry_input.insert(0, path)

        base, _ = os.path.splitext(path)
        self.entry_output.delete(0, tk.END)
        self.entry_output.insert(0, f"{base}_NV.mp4")

        self._inspect_video(path)

    def _inspect_video(self, path: str):
        try:
            cap = cv2.VideoCapture(path)
            if cap.isOpened():
                w = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH))
                h = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
                fps = cap.get(cv2.CAP_PROP_FPS) or 30.0
                frames = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))
                dur = frames / fps if fps > 0 else 0.0
                cap.set(cv2.CAP_PROP_POS_FRAMES, max(0, frames // 3))
                ok, frame = cap.read()
                cap.release()
                self.lbl_video_info.configure(text=f"{w}×{h}  •  {fps:.2f} fps  •  {dur:.1f}s ({frames} frames)")
                if ok:
                    self.sample_frame_bgr = frame
                    self._update_live_preview()
                return
        except Exception:
            pass
        self.lbl_video_info.configure(text="Could not read video metadata")

    def browse_output(self):
        path = filedialog.asksaveasfilename(
            title="Export number video as",
            defaultextension=".mp4",
            filetypes=[("MP4 files", "*.mp4"), ("All files", "*.*")],
        )
        if path:
            self.entry_output.delete(0, tk.END)
            self.entry_output.insert(0, path)

    def browse_font(self):
        path = filedialog.askopenfilename(
            title="Select TTF Font",
            filetypes=[("TTF/OTF fonts", "*.ttf *.otf"), ("All files", "*.*")],
        )
        if path:
            self.entry_font.delete(0, tk.END)
            self.entry_font.insert(0, path)
            self._schedule_preview()

    def open_output_folder(self):
        if self.last_output_path and os.path.exists(self.last_output_path):
            os.startfile(os.path.dirname(os.path.abspath(self.last_output_path)))

    # -----------------------------------------------------------------------
    # Conversion Worker
    # -----------------------------------------------------------------------
    def start_conversion(self):
        input_path = self.entry_input.get().strip()
        output_path = self.entry_output.get().strip()

        if not input_path or not os.path.exists(input_path):
            messagebox.showerror("Error", "Input video file not found!")
            return

        if not output_path:
            base, _ = os.path.splitext(input_path)
            output_path = f"{base}_NV.mp4"
            self.entry_output.insert(0, output_path)

        selected_preset = self.combo_ramp.get()
        if selected_preset == "Custom":
            custom_ramp = self.entry_custom_ramp.get()
            if not custom_ramp:
                messagebox.showerror("Error", "Please enter character(s) or emojis in 'Custom Chars'.")
                return
            ramp_value = custom_ramp
        else:
            ramp_value = selected_preset

        target_res = self.combo_res.get().strip()
        if not target_res or target_res.lower() == "original":
            target_res = None

        self.is_cancelled = False
        self.start_time = time.time()
        self.last_output_path = output_path

        self.btn_convert.set_state("disabled")
        self.btn_convert.set_text("Rendering...")
        self.btn_cancel.set_state("normal")
        self.btn_open_folder.set_state("disabled")
        self.progress_bar["value"] = 0
        self.lbl_pct.configure(text="0%")
        self._set_status_pill("• RENDERING 0%", "warn")
        self.lbl_status.configure(text="Initializing encoder & glyph atlas...")
        self.lbl_log.configure(text="")

        params = {
            "input_path": input_path,
            "output_path": output_path,
            "cols": int(self.spin_cols.get()),
            "char_scale": float(self.spin_char_scale.get()),
            "color_amount": float(self.spin_color.get()),
            "mode": self.mode_var.get(),
            "ramp": ramp_value,
            "contrast": float(self.spin_contrast.get()),
            "clahe_clip": float(self.spin_clahe.get()),
            "dark_threshold": int(self.spin_dark.get()),
            "gamma": float(self.spin_gamma.get()),
            "invert": self.invert_var.get(),
            "resolve_frames": int(self.spin_resolve.get()),
            "target_res": target_res,
            "font_path": self.entry_font.get().strip(),
        }

        threading.Thread(target=self._run_worker, args=(params,), daemon=True).start()

    def _run_worker(self, p: dict):
        base_dir = os.path.dirname(os.path.abspath(__file__))
        venv_python = os.path.join(base_dir, "venv", "Scripts", "python.exe")
        python_exe = venv_python if os.path.exists(venv_python) else sys.executable
        script_path = os.path.join(base_dir, "video_to_number_video.py")

        cmd = [
            python_exe,
            script_path,
            p["input_path"],
            p["output_path"],
            "--cols", str(p["cols"]),
            "--char-scale", str(p["char_scale"]),
            "--color-amount", str(p["color_amount"]),
            "--mode", p["mode"],
            "--ramp", p["ramp"],
            "--contrast", str(p["contrast"]),
            "--clahe-clip", str(p["clahe_clip"]),
            "--dark-threshold", str(p["dark_threshold"]),
            "--gamma", str(p["gamma"]),
            "--resolve-frames", str(p["resolve_frames"]),
        ]
        if p["invert"]:
            cmd.append("--invert")
        if p["target_res"]:
            cmd.extend(["--target-res", p["target_res"]])
        if p["font_path"]:
            cmd.extend(["--font", p["font_path"]])

        env = os.environ.copy()
        env["PYTHONIOENCODING"] = "utf-8"

        log_tail = deque(maxlen=25)
        try:
            creationflags = subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0
            self.current_process = subprocess.Popen(
                cmd,
                cwd=base_dir,
                stdin=subprocess.DEVNULL,
                stdout=subprocess.PIPE,
                stderr=subprocess.STDOUT,
                text=True,
                encoding="utf-8",
                errors="replace",
                bufsize=1,
                creationflags=creationflags,
                env=env,
            )

            for raw_line in self.current_process.stdout:
                line = raw_line.strip()
                if not line:
                    continue
                if line.startswith("PROGRESS:"):
                    parts = line.split(":", 1)[1].split("/")
                    if len(parts) == 2:
                        cur, tot = int(parts[0]), max(1, int(parts[1]))
                        self.root.after(0, self._update_progress_bar, cur, tot)
                else:
                    log_tail.append(line)
                    self.root.after(0, lambda msg=line: self.lbl_log.configure(text=f"Log: {msg}"))

            ret = self.current_process.wait()
            err_summary = "\n".join(log_tail)

            if self.is_cancelled:
                self.root.after(0, self._on_done, "cancelled", p["output_path"], "")
            elif ret == 0:
                self.root.after(0, self._on_done, "complete", p["output_path"], err_summary)
            else:
                self.root.after(0, self._on_done, "error", p["output_path"], err_summary)
        except Exception as exc:
            status = "cancelled" if self.is_cancelled else "error"
            self.root.after(0, self._on_done, status, p["output_path"], str(exc))
        finally:
            self.current_process = None

    def _update_progress_bar(self, cur: int, tot: int):
        pct = min(100.0, (cur / tot) * 100.0)
        elapsed = max(0.01, time.time() - self.start_time)
        fps = cur / elapsed
        eta = (tot - cur) / fps if fps > 0 else 0.0
        pct_int = int(round(pct))
        self.progress_bar["value"] = pct
        self.lbl_pct.configure(text=f"{pct_int}%")
        self._set_status_pill(f"• RENDERING {pct_int}%", "warn")
        self.lbl_status.configure(
            text=f"Rendering frame {cur} of {tot} • {pct_int}% • {fps:.1f} fps • ETA: {eta:.1f}s"
        )

    def cancel_conversion(self):
        self.is_cancelled = True
        if self.current_process:
            try:
                self.current_process.terminate()
            except Exception:
                pass
        self.lbl_status.configure(text="Cancelling...")
        self._set_status_pill("• CANCELLING", "err")

    def _on_done(self, status: str, output_file: str, stderr_text: str):
        self.btn_convert.set_state("normal")
        self.btn_convert.set_text("▶  Convert Video")
        self.btn_cancel.set_state("disabled")

        if status == "complete":
            elapsed = time.time() - self.start_time
            self.progress_bar["value"] = 100
            self.lbl_pct.configure(text="100%")
            self._set_status_pill("• READY", "ok")
            self.lbl_status.configure(text=f"Done in {elapsed:.1f}s!")
            if os.path.exists(output_file):
                self.btn_open_folder.set_state("normal")
                messagebox.showinfo("Success", f"Conversion complete in {elapsed:.1f}s!\n\nSaved to:\n{output_file}")
            else:
                messagebox.showwarning("Warning", "Conversion finished but output file not found.")
        elif status == "cancelled":
            self.progress_bar["value"] = 0
            self.lbl_pct.configure(text="0%")
            self._set_status_pill("• READY", "ok")
            self.lbl_status.configure(text="Conversion cancelled.")
        else:
            self.progress_bar["value"] = 0
            self.lbl_pct.configure(text="0%")
            self._set_status_pill("• ERROR", "err")
            self.lbl_status.configure(text="Render failed.")
            messagebox.showerror("Error", f"Conversion failed:\n{stderr_text or 'Unknown error'}")


def main():
    root = tk.Tk()
    NumberVideoApp(root)
    root.mainloop()


if __name__ == "__main__":
    main()
