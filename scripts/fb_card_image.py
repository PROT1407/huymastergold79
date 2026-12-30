#!/usr/bin/env python3
"""Tạo ảnh thẻ thương hiệu H79 (1200x630 PNG) nền đen – vàng cho bài Fanpage ngoài lề.

Không dùng ảnh báo có bản quyền: vẽ hoàn toàn bằng Pillow (PIL) theo tông màu
#0b0b0f + vàng ánh kim (#fff1b8 -> #d4a32a -> #8a6212) và biểu tượng H79 giống assets/favicon.svg.
"""
from __future__ import annotations

import datetime as dt
import io
import os
from pathlib import Path
from PIL import Image, ImageDraw, ImageFont

WIDTH = 1200
HEIGHT = 630
VN_TZ = dt.timezone(dt.timedelta(hours=7))

BG_DARK = (11, 11, 15)          # #0b0b0f
BG_PANEL = (18, 17, 23)         # #121117
GOLD_LIGHT = (255, 241, 184)    # #fff1b8
GOLD_MID = (212, 163, 42)       # #d4a32a
GOLD_DARK = (138, 98, 18)       # #8a6212
GOLD_MUTED = (214, 199, 156)    # #d6c79c
BORDER_GOLD = (74, 58, 24)      # #4a3a18
TEXT_WHITE = (247, 244, 235)    # #f7f4eb
TEXT_DIM = (158, 152, 138)      # #9e988a

BOLD_FONT_CANDIDATES = [
    "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
    "/usr/share/fonts/truetype/noto/NotoSans-Bold.ttf",
    "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf",
    "/usr/share/fonts/truetype/sand-box/google/Noto Sans/NotoSans-VariableFont_wdth,wght.ttf",
]

REGULAR_FONT_CANDIDATES = [
    "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
    "/usr/share/fonts/truetype/noto/NotoSans-Regular.ttf",
    "/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf",
    "/usr/share/fonts/truetype/sand-box/google/Noto Sans/NotoSans-VariableFont_wdth,wght.ttf",
]

SERIF_BOLD_CANDIDATES = [
    "/usr/share/fonts/truetype/liberation/LiberationSerif-Bold.ttf",
    "/usr/share/fonts/truetype/dejavu/DejaVuSerif-Bold.ttf",
    "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
]


def _pick_font(candidates: list[str], size: int) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    for path in candidates:
        if os.path.isfile(path):
            try:
                return ImageFont.truetype(path, size=size)
            except OSError:
                continue
    return ImageFont.load_default()


def _lerp_color(c1: tuple[int, int, int], c2: tuple[int, int, int], t: float) -> tuple[int, int, int]:
    t = max(0.0, min(1.0, t))
    return (
        int(c1[0] + (c2[0] - c1[0]) * t),
        int(c1[1] + (c2[1] - c1[1]) * t),
        int(c1[2] + (c2[2] - c1[2]) * t),
    )


def _draw_background(img: Image.Image) -> None:
    draw = ImageDraw.Draw(img)
    # Subtle dark gradient from top-left warm obsidian to bottom-right deep black
    for y in range(HEIGHT):
        t = y / max(1, HEIGHT - 1)
        c = _lerp_color((19, 16, 12), BG_DARK, min(1.0, t * 1.4))
        draw.line([(0, y), (WIDTH, y)], fill=c)

    # Subtle decorative gold accent glow lines in top-right corner
    for i in range(6):
        alpha_t = 1.0 - (i / 6.0)
        col = _lerp_color(BG_DARK, (58, 45, 18), alpha_t * 0.7)
        offset = i * 26
        draw.line([(WIDTH - 340 + offset, 0), (WIDTH, 340 - offset)], fill=col, width=1)

    # Outer sleek gold frame
    draw.rounded_rectangle(
        [(28, 26), (WIDTH - 28, HEIGHT - 26)],
        radius=20,
        outline=BORDER_GOLD,
        width=2,
    )
    # Top gold shimmer bar
    for x in range(64, WIDTH - 64):
        t = (x - 64) / max(1, WIDTH - 128)
        col = _lerp_color(GOLD_DARK, GOLD_LIGHT, 1.0 - abs(2.0 * t - 1.0))
        draw.line([(x, 26), (x, 29)], fill=col)


def _draw_h79_logo(img: Image.Image, x: int, y: int, size: int = 64) -> None:
    """Vẽ đúng biểu tượng thỏi vàng H79 như assets/favicon.svg."""
    draw = ImageDraw.Draw(img)
    # Rounded square badge with gold border
    draw.rounded_rectangle(
        [(x, y), (x + size, y + size)],
        radius=int(size * 0.22),
        fill=BG_DARK,
        outline=GOLD_MID,
        width=2,
    )
    # Gold ingot trapezoid (scaled from 64x64 viewBox: (10,46),(18,24),(46,24),(54,46))
    s = size / 64.0
    poly = [
        (x + int(10 * s), y + int(46 * s)),
        (x + int(18 * s), y + int(24 * s)),
        (x + int(46 * s), y + int(24 * s)),
        (x + int(54 * s), y + int(46 * s)),
    ]
    # Vertical gradient fill inside trapezoid via clipped mask
    mask = Image.new("L", (size, size), 0)
    mdraw = ImageDraw.Draw(mask)
    local_poly = [(px - x, py - y) for px, py in poly]
    mdraw.polygon(local_poly, fill=255)
    grad = Image.new("RGB", (size, size), GOLD_MID)
    gdraw = ImageDraw.Draw(grad)
    y0, y1 = int(24 * s), int(46 * s)
    for gy in range(y0, y1 + 1):
        t = (gy - y0) / max(1, y1 - y0)
        if t < 0.5:
            col = _lerp_color(GOLD_LIGHT, GOLD_MID, t * 2.0)
        else:
            col = _lerp_color(GOLD_MID, GOLD_DARK, (t - 0.5) * 2.0)
        gdraw.line([(0, gy), (size, gy)], fill=col)
    img.paste(grad, (x, y), mask)

    # "H79" text centered on the ingot
    font = _pick_font(SERIF_BOLD_CANDIDATES, max(12, int(16 * s)))
    bbox = draw.textbbox((0, 0), "H79", font=font)
    tw, th = bbox[2] - bbox[0], bbox[3] - bbox[1]
    tx = x + (size - tw) // 2 - bbox[0]
    ty = y + int(35 * s) - th // 2 - bbox[1]
    draw.text((tx, ty), "H79", font=font, fill=BG_DARK)


def _wrap_text(draw: ImageDraw.ImageDraw, text: str, font, max_width: int, max_lines: int) -> list[str]:
    words = (text or "").strip().split()
    if not words:
        return []
    lines: list[str] = []
    cur = words[0]
    for w in words[1:]:
        trial = cur + " " + w
        bbox = draw.textbbox((0, 0), trial, font=font)
        if bbox[2] - bbox[0] <= max_width:
            cur = trial
        else:
            lines.append(cur)
            cur = w
            if len(lines) >= max_lines:
                break
    if len(lines) < max_lines and cur:
        lines.append(cur)
    # If truncated, append ellipsis on last line
    used_words = sum(len(l.split()) for l in lines)
    if used_words < len(words) and lines:
        last = lines[-1].rstrip(" ,;:-.")
        while last and draw.textbbox((0, 0), last + "…", font=font)[2] > max_width:
            parts = last.rsplit(" ", 1)
            last = parts[0] if len(parts) > 1 else last[:-1]
        lines[-1] = (last + "…") if last else "…"
    return lines


def render_card_bytes(
    headline: str,
    subtitle: str = "",
    category: str = "TIN THẾ GIỚI",
    source_name: str = "",
    date_label: str = "",
) -> bytes:
    """Tạo ảnh PNG 1200x630 (bytes) với tiêu đề tiếng Việt và nhận diện H79."""
    img = Image.new("RGB", (WIDTH, HEIGHT), BG_DARK)
    _draw_background(img)
    draw = ImageDraw.Draw(img)

    # Top header: Logo + brand text
    _draw_h79_logo(img, 64, 58, size=64)
    brand_font = _pick_font(BOLD_FONT_CANDIDATES, 26)
    sub_brand_font = _pick_font(REGULAR_FONT_CANDIDATES, 15)
    draw.text((144, 65), "H79GOLD", font=brand_font, fill=GOLD_LIGHT)
    draw.text((144, 98), "BẢN TIN THẾ GIỚI & GÓC NHÌN VÀNG", font=sub_brand_font, fill=TEXT_DIM)

    # Category pill on top-right
    cat_text = (category or "TIN THẾ GIỚI").strip().upper()[:28]
    cat_font = _pick_font(BOLD_FONT_CANDIDATES, 18)
    cb = draw.textbbox((0, 0), cat_text, font=cat_font)
    cw, ch = cb[2] - cb[0], cb[3] - cb[1]
    pad_x, pad_y = 22, 11
    pill_x2 = WIDTH - 64
    pill_x1 = pill_x2 - cw - pad_x * 2
    pill_y1 = 68
    pill_y2 = pill_y1 + ch + pad_y * 2
    draw.rounded_rectangle(
        [(pill_x1, pill_y1), (pill_x2, pill_y2)],
        radius=22,
        fill=(34, 28, 15),
        outline=GOLD_MID,
        width=2,
    )
    draw.text((pill_x1 + pad_x - cb[0], pill_y1 + pad_y - cb[1]), cat_text, font=cat_font, fill=GOLD_LIGHT)

    # Main headline block with left gold accent bar
    content_x = 92
    content_w = WIDTH - content_x - 72
    clean_headline = " ".join((headline or "Tin tức thế giới tác động tới vàng").split())

    # Auto-pick font size so headline fits cleanly in <= 3 lines (or 4 lines if long)
    hl_font = _pick_font(BOLD_FONT_CANDIDATES, 50)
    hl_lines = _wrap_text(draw, clean_headline, hl_font, content_w, max_lines=3)
    if len(clean_headline) > 78 or (hl_lines and hl_lines[-1].endswith("…")):
        hl_font = _pick_font(BOLD_FONT_CANDIDATES, 42)
        hl_lines = _wrap_text(draw, clean_headline, hl_font, content_w, max_lines=4)

    line_h = int(hl_font.size * 1.32) if hasattr(hl_font, "size") else 56
    block_top = 176
    block_h = len(hl_lines) * line_h

    # Gold vertical accent bar beside headline
    draw.rounded_rectangle(
        [(64, block_top + 6), (72, block_top + max(60, block_h - 6))],
        radius=4,
        fill=GOLD_MID,
    )

    y = block_top
    for line in hl_lines:
        draw.text((content_x, y), line, font=hl_font, fill=TEXT_WHITE)
        y += line_h

    # Optional subtitle / gold impact line
    clean_sub = " ".join((subtitle or "").split())
    if clean_sub:
        sub_font = _pick_font(REGULAR_FONT_CANDIDATES, 25)
        sub_lines = _wrap_text(draw, clean_sub, sub_font, content_w, max_lines=2)
        sy = max(y + 22, block_top + 135)
        if sy + len(sub_lines) * 34 < HEIGHT - 125:
            for sline in sub_lines:
                draw.text((content_x, sy), sline, font=sub_font, fill=GOLD_MUTED)
                sy += 35

    # Bottom footer divider + source & site link
    footer_y = HEIGHT - 102
    draw.line([(64, footer_y), (WIDTH - 64, footer_y)], fill=BORDER_GOLD, width=1)

    foot_font = _pick_font(REGULAR_FONT_CANDIDATES, 19)
    site_font = _pick_font(BOLD_FONT_CANDIDATES, 21)

    if not date_label:
        date_label = dt.datetime.now(VN_TZ).strftime("%d/%m/%Y · %H:%M giờ VN")
    left_parts = []
    if source_name:
        left_parts.append(f"Nguồn: {source_name.strip()[:42]}")
    left_parts.append(date_label)
    draw.text((64, footer_y + 22), "  |  ".join(left_parts), font=foot_font, fill=TEXT_DIM)

    site_txt = "h79gold.com"
    sb = draw.textbbox((0, 0), site_txt, font=site_font)
    draw.text((WIDTH - 64 - (sb[2] - sb[0]), footer_y + 20), site_txt, font=site_font, fill=GOLD_MID)

    buf = io.BytesIO()
    img.save(buf, format="PNG", optimize=True)
    return buf.getvalue()


def save_card(path: str | Path, **kwargs) -> Path:
    out = Path(path)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_bytes(render_card_bytes(**kwargs))
    return out
