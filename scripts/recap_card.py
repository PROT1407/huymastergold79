#!/usr/bin/env python3
"""Hub H79 – ảnh thẻ 1200x630 cho báo cáo tuần/tháng, cùng tông đen – vàng với scripts/fb_card_image.py."""
import importlib.util
from pathlib import Path
from PIL import Image, ImageDraw

_spec = importlib.util.spec_from_file_location("fb_card_image_rc", Path(__file__).resolve().parent / "fb_card_image.py")
C = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(C)

UP = (22, 199, 132)
DOWN = (246, 70, 93)


def _vi(x, n=2, sign=False):
    if x is None:
        return "—"
    s = f"{x:,.{n}f}".replace(",", "X").replace(".", ",").replace("X", ".")
    if sign and x > 0:
        s = "+" + s
    return s.replace("-", "−")


def render(rec) -> bytes:
    W, H = C.WIDTH, C.HEIGHT
    img = Image.new("RGB", (W, H), C.BG_DARK)
    C._draw_background(img)
    d = ImageDraw.Draw(img)
    C._draw_h79_logo(img, 64, 50, size=60)
    d.text((140, 54), "H79GOLD", font=C._pick_font(C.BOLD_FONT_CANDIDATES, 26), fill=C.GOLD_LIGHT)
    d.text((140, 88), "HỒ SƠ GIAO DỊCH TÀI KHOẢN THẬT", font=C._pick_font(C.REGULAR_FONT_CANDIDATES, 15), fill=C.TEXT_DIM)
    kind = "BÁO CÁO TUẦN" if rec.get("kind") == "weekly" else "BÁO CÁO THÁNG"
    d.text((64, 150), kind, font=C._pick_font(C.BOLD_FONT_CANDIDATES, 44), fill=C.GOLD_MID)
    d.text((64, 208), rec.get("label", ""), font=C._pick_font(C.REGULAR_FONT_CANDIDATES, 28), fill=C.TEXT_WHITE)

    g = rec.get("gain_pct")
    col = UP if (g or 0) > 0 else (DOWN if (g or 0) < 0 else C.TEXT_WHITE)
    d.text((64, 262), "Kết quả kỳ (equity)", font=C._pick_font(C.REGULAR_FONT_CANDIDATES, 20), fill=C.TEXT_DIM)
    d.text((64, 290), _vi(g, 2, True) + "%", font=C._pick_font(C.BOLD_FONT_CANDIDATES, 84), fill=col)

    cells = [
        ("DD cuối kỳ so với đỉnh", _vi(rec.get("dd_end_pct")) + "%"),
        ("DD sâu nhất trong kỳ", _vi(rec.get("dd_period_max_pct")) + "%"),
        ("Lệnh đóng", _vi(rec.get("trades"), 0)),
        ("Tỷ lệ thắng", _vi(rec.get("win_rate_pct"), 1) + "%"),
        ("Profit factor", _vi(rec.get("profit_factor"))),
        ("Nạp / rút (USC)", _vi(rec.get("deposits_usc"), 0) + " / " + _vi(rec.get("withdrawals_usc"), 0)),
    ]
    x0, y0, cw, ch = 640, 160, 250, 120
    for i, (k, v) in enumerate(cells):
        x = x0 + (i % 2) * (cw + 16)
        y = y0 + (i // 2) * (ch + 14)
        d.rounded_rectangle((x, y, x + cw, y + ch), radius=14, fill=C.BG_PANEL, outline=C.BORDER_GOLD, width=2)
        d.text((x + 18, y + 16), k, font=C._pick_font(C.REGULAR_FONT_CANDIDATES, 18), fill=C.TEXT_DIM)
        size = 36
        font = C._pick_font(C.BOLD_FONT_CANDIDATES, size)
        while size > 16 and d.textlength(v, font=font) > cw - 36:
            size -= 1
            font = C._pick_font(C.BOLD_FONT_CANDIDATES, size)
        d.text((x + 18, y + 50), v, font=font, fill=C.TEXT_WHITE)
    d.text((64, 545), "Nguồn: CPT Ratings · h79gold.com/track-record.html", font=C._pick_font(C.REGULAR_FONT_CANDIDATES, 20), fill=C.GOLD_MUTED)
    d.text((64, 572), "Kết quả quá khứ không bảo đảm kết quả tương lai.", font=C._pick_font(C.REGULAR_FONT_CANDIDATES, 18), fill=C.TEXT_DIM)
    import io
    b = io.BytesIO()
    img.save(b, "PNG")
    return b.getvalue()
