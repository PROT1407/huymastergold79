#!/usr/bin/env python3
"""Turn the master switch h79RenderAuto back on from 01/01/2027 (Vietnam time).

Anh Huy paused every automatic call to the Render AI server on 25/12/2026 to save the
free Render hours of December, and asked for it to come back on at the start of next month.
Run by .github/workflows/h79-render-resume.yml. It acts only inside the window
2027-01-01 07:15 VN .. 2027-01-04 00:00 VN, and only while the switch is still false,
and only once: after acting (or seeing the switch already on) it writes the marker
data/h79-render-resumed.json, so a later manual "off" is never undone. It only edits data/features.json and never calls Render.
"""
from __future__ import annotations

import json
import sys
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

ROOT = Path(__file__).resolve().parents[1]
VN = ZoneInfo('Asia/Ho_Chi_Minh')
RESUME_AT = datetime(2027, 1, 1, 7, 15, tzinfo=VN)
RESUME_UNTIL = datetime(2027, 1, 4, 0, 0, tzinfo=VN)
KEY = 'h79RenderAuto'
MARKER = 'data/h79-render-resumed.json'


def decide(features, now):
    now = now.astimezone(VN)
    if now < RESUME_AT:
        return False, 'chưa tới 01/01/2027 (giờ VN) – giữ nguyên'
    if now >= RESUME_UNTIL:
        return False, 'đã qua cửa sổ tự bật đầu tháng 01/2027 – giữ nguyên'
    if not isinstance(features, dict) or features.get(KEY) is not False:
        return False, f'{KEY} đã bật – không đổi'
    return True, f'bật lại {KEY} từ 01/01/2027'


def main(now=None, root=ROOT):
    root = Path(root)
    now = now or datetime.now(VN)
    marker = root / MARKER
    if marker.exists():
        print('đã tự bật lại trước đó – giữ nguyên')
        return 0
    path = root / 'data' / 'features.json'
    features = json.loads(path.read_text(encoding='utf-8'))
    change, why = decide(features, now)
    print(why)
    local = now.astimezone(VN)
    if RESUME_AT <= local < RESUME_UNTIL:
        if change:
            features[KEY] = True
            path.write_text(json.dumps(features, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
        marker.write_text(json.dumps({'resumed_vn': local.strftime('%Y-%m-%d %H:%M'), 'changed': change}, ensure_ascii=False) + '\n', encoding='utf-8')
    return 0


if __name__ == '__main__':
    sys.exit(main())
