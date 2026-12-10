#!/usr/bin/env python3
"""Chạy thêm bảng tin vĩ mô ngay sau tin đỏ Mỹ và FOMC (Fed, dot plot, họp báo).

Chạy bởi .github/workflows/big-news-trigger.yml mỗi 10 phút. Đọc data/calendar-us.json
(tin impact High có time_utc) và data/macro-news.json fomc.meetings (giờ công bố quyết định).
Với mỗi tin lớn lúc T, gọi h79-publish (task=macro) ở các mốc:
  - mọi tin đỏ: T+20 và T+50 phút
  - FOMC: T+20 (quyết định + dot plot), T+50 (họp báo bắt đầu T+30), T+95 (tóm tắt họp báo)
Cron GitHub hay trễ nên: mốc đã qua tối đa LATE_MAX phút vẫn gọi; mốc sắp tới trong HOLD_MAX
phút thì giữ job ngủ tới đúng mốc rồi gọi. Chống trùng: bỏ qua nếu đã có lượt h79-publish
workflow_dispatch tạo sau (mốc - 2 phút). h79-publish vẫn tự kiểm tra trước: không có bài mới
thì không đánh thức Render, không commit. Không in token.
Env: GH_TOKEN (GITHUB_TOKEN của workflow), GITHUB_REPOSITORY, NOW_UTC (test), DRY_RUN=1.
"""
import json
import os
import sys
import time
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
REGULAR_OFFSETS = (20, 50)
FOMC_OFFSETS = (20, 50, 95)
LATE_MAX = float(os.environ.get('LATE_MAX_MIN', '30'))
HOLD_MAX = float(os.environ.get('HOLD_MAX_MIN', '12'))
WORKFLOW = 'h79-publish.yml'


def parse_utc(value):
    try:
        return datetime.fromisoformat(str(value).replace('Z', '+00:00')).astimezone(timezone.utc)
    except (TypeError, ValueError):
        return None


def read_json(path, default):
    try:
        return json.loads(Path(path).read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return default


def release_times(calendar, macro):
    """Return {release time: is_fomc} for High-impact US events and FOMC decisions."""
    out = {}
    for event in (calendar or {}).get('events', []):
        if event.get('impact') != 'High':
            continue
        when = parse_utc(event.get('time_utc'))
        if not when:
            continue
        title = f"{event.get('title', '')} {event.get('title_vi', '')}"
        fomc = any(word in title for word in ('Federal Funds', 'FOMC', 'Fed'))
        out[when] = out.get(when, False) or fomc
    for meeting in ((macro or {}).get('fomc') or {}).get('meetings', []):
        when = parse_utc(meeting.get('decision'))
        if when:
            out[when] = True
    return out


def targets(releases):
    found = set()
    for when, fomc in releases.items():
        for offset in (FOMC_OFFSETS if fomc else REGULAR_OFFSETS):
            found.add(when + timedelta(minutes=offset))
    return sorted(found)


def pick_target(all_targets, now):
    """('now', t) when a target passed at most LATE_MAX min ago, ('hold', t) when one is
    due within HOLD_MAX min, else (None, None). The latest passed target wins."""
    due = [t for t in all_targets if timedelta(0) <= now - t <= timedelta(minutes=LATE_MAX)]
    if due:
        return 'now', due[-1]
    soon = [t for t in all_targets if timedelta(0) < t - now <= timedelta(minutes=HOLD_MAX)]
    if soon:
        return 'hold', soon[0]
    return None, None


def api(path, method='GET', body=None):
    token = os.environ.get('GH_TOKEN', '')
    repo = os.environ.get('GITHUB_REPOSITORY', 'PROT1407/huymastergold79')
    req = urllib.request.Request(
        f'https://api.github.com/repos/{repo}/{path}',
        data=json.dumps(body).encode() if body is not None else None,
        method=method,
        headers={'Authorization': f'Bearer {token}', 'Accept': 'application/vnd.github+json', 'X-GitHub-Api-Version': '2022-11-28'},
    )
    with urllib.request.urlopen(req, timeout=30) as res:
        raw = res.read()
        return json.loads(raw) if raw else {}


def already_dispatched(target):
    since = (target - timedelta(minutes=2)).strftime('%Y-%m-%dT%H:%M:%SZ')
    data = api(f'actions/workflows/{WORKFLOW}/runs?event=workflow_dispatch&created=%3E%3D{since}&per_page=5')
    return bool(data.get('workflow_runs'))


def vn_label(t):
    return (t + timedelta(hours=7)).strftime('%H:%M %d/%m giờ VN')


def main():
    now = parse_utc(os.environ.get('NOW_UTC')) or datetime.now(timezone.utc)
    releases = release_times(read_json(ROOT / 'data' / 'calendar-us.json', {}), read_json(ROOT / 'data' / 'macro-news.json', {}))
    action, target = pick_target(targets(releases), now)
    if not action:
        print('no big-news target now')
        return 0
    if action == 'hold':
        wait = (target - now).total_seconds()
        print(f'hold {int(wait)}s until {vn_label(target)}')
        if os.environ.get('DRY_RUN') != '1':
            time.sleep(max(0, wait))
    if os.environ.get('DRY_RUN') == '1':
        print(f'dry run: would dispatch macro for {vn_label(target)}')
        return 0
    if already_dispatched(target):
        print(f'macro already dispatched for {vn_label(target)}')
        return 0
    api(f'actions/workflows/{WORKFLOW}/dispatches', 'POST', {'ref': 'main', 'inputs': {'task': 'macro'}})
    print(f'dispatched macro for {vn_label(target)}')
    return 0


if __name__ == '__main__':
    try:
        sys.exit(main())
    except Exception as exc:  # never print tokens or URLs with credentials
        print(f'big-news trigger failed: {exc.__class__.__name__}')
        sys.exit(1)
