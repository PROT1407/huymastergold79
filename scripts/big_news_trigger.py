#!/usr/bin/env python3
"""Chạy thêm bảng tin vĩ mô ngay sau tin đỏ Mỹ và FOMC (Fed, dot plot, họp báo).

Chạy bởi .github/workflows/big-news-trigger.yml mỗi 10 phút. Đọc data/calendar-us.json
(tin impact High có time_utc) và data/macro-news.json fomc.meetings (giờ công bố quyết định).
Với mỗi tin lớn lúc T, gọi h79-publish (task=macro) ở các mốc:
  - mọi tin đỏ: T+50 và T+95 phút (bỏ T+20 vì báo thường chưa có đủ nội dung)
  - FOMC: T+50 (quyết định, dot plot, họp báo bắt đầu T+30), T+95 (tóm tắt họp báo đầy đủ hơn)
  - phát biểu của quan chức Fed (feed speeches.xml) về chính sách tiền tệ, kinh tế, lạm phát,
    lãi suất: T+50 và T+95 tính từ pubDate. Phát biểu thuần giám sát ngân hàng, thanh toán,
    AI... thì bỏ qua (lọc theo tiêu đề).
post_event_context() cho h79_publish biết bảng đang ở "sau tin" (sự kiện đã công bố trong
POST_WINDOW_H giờ trước) để máy viết tóm tắt nội dung đã công bố thay vì dự đoán trước tin.
Cron GitHub hay trễ nên: mốc đã qua tối đa LATE_MAX phút vẫn gọi; mốc sắp tới trong HOLD_MAX
phút thì giữ job ngủ tới đúng mốc rồi gọi. Chống trùng: bỏ qua nếu đã có lượt h79-publish
workflow_dispatch tạo sau (mốc - 2 phút). h79-publish vẫn tự kiểm tra trước: không có bài mới
thì không đánh thức Render, không commit. Không in token.
Env: GH_TOKEN (GITHUB_TOKEN của workflow), GITHUB_REPOSITORY, NOW_UTC (test), DRY_RUN=1.
"""
import json
import os
import re
import sys
import time
import urllib.request
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
REGULAR_OFFSETS = (50, 95)
FOMC_OFFSETS = (50, 95)
LATE_MAX = float(os.environ.get('LATE_MAX_MIN', '30'))
HOLD_MAX = float(os.environ.get('HOLD_MAX_MIN', '12'))
WORKFLOW = 'h79-publish.yml'
SPEECH_OFFSETS = (50, 95)
SPEECH_FEED = 'https://www.federalreserve.gov/feeds/speeches.xml'
POST_WINDOW_H = float(os.environ.get('POST_WINDOW_H', '12'))
UA = 'Mozilla/5.0 (compatible; H79BoardBot/1.0; +https://h79gold.com/)'
# Phát biểu đáng chạy bảng: tiêu đề nói về chính sách tiền tệ, kinh tế, lạm phát, lãi suất.
# Chủ tịch Fed (Powell/Warsh/Hassett) luôn tính, trừ lời chào mở đầu. Còn lại (giám sát ngân hàng, thanh toán, AI, cộng đồng,
# lời chào mừng...) thì không kích hoạt.
POLICY_RE = re.compile(
    r'monetary|policy|econom|outlook|inflation|interest rate|\brates?\b|labor|labour|employment|jobs|'
    r'prices?\b|price stability|growth|productivity|financial conditions|balance sheet|tariff|recession|'
    r'demand|supply|consumer|neutral|r-star|dual mandate|central bank', re.I)
CHAIR_RE = re.compile(r'^\s*(chair|powell|warsh|hassett)\b', re.I)
REMARKS_ONLY_RE = re.compile(r'^\s*(opening|welcoming|closing|introductory|brief)\s+(remarks|comments)\s*$', re.I)
ITEM_RE = re.compile(r'<item\b[^>]*>(.*?)</item>', re.I | re.S)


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


def _tag(block, name):
    match = re.search(rf'<{name}\b[^>]*>(?:\s*<!\[CDATA\[)?(.*?)(?:\]\]>\s*)?</{name}>', block, re.I | re.S)
    if not match:
        return ''
    text = re.sub(r'<[^>]+>', ' ', match.group(1))
    text = text.replace('&amp;', '&').replace('&#39;', "'").replace('&quot;', '"')
    return re.sub(r'\s+', ' ', text).strip()


def parse_speeches(xml):
    """Items of the Fed speeches RSS: [{'title', 'speaker', 'url', 'time'}], newest first."""
    out = []
    for block in ITEM_RE.findall(xml or ''):
        title = _tag(block, 'title')
        url = _tag(block, 'link')
        try:
            when = parsedate_to_datetime(_tag(block, 'pubDate')).astimezone(timezone.utc)
        except (TypeError, ValueError, IndexError):
            continue
        if not title or not url.startswith('https://www.federalreserve.gov/newsevents/speech/'):
            continue
        speaker = title.split(',', 1)[0].strip() if ',' in title else ''
        out.append({'title': title, 'speaker': speaker, 'url': url, 'time': when, 'description': _tag(block, 'description')})
    out.sort(key=lambda item: item['time'], reverse=True)
    return out


def policy_speech(speech):
    title = speech.get('title', '')
    topic = title.split(',', 1)[1] if ',' in title else title
    if CHAIR_RE.search(title) and not REMARKS_ONLY_RE.search(topic):
        return True
    return bool(POLICY_RE.search(topic))


def fetch_speeches(open_url=None, timeout=10):
    """Policy-relevant Fed speeches from the public RSS. Any failure returns []."""
    opener = open_url or urllib.request.urlopen
    try:
        req = urllib.request.Request(SPEECH_FEED, headers={'User-Agent': UA, 'Accept': 'application/rss+xml,application/xml;q=0.9,*/*;q=0.8'})
        with opener(req, timeout=timeout) as res:
            raw = res.read(400000)
        if isinstance(raw, bytes):
            raw = raw.decode('utf-8', 'replace')
    except Exception:
        return []
    return [item for item in parse_speeches(raw) if policy_speech(item)]


def targets(releases, speeches=()):
    found = set()
    for when, fomc in releases.items():
        for offset in (FOMC_OFFSETS if fomc else REGULAR_OFFSETS):
            found.add(when + timedelta(minutes=offset))
    for speech in speeches or ():
        for offset in SPEECH_OFFSETS:
            found.add(speech['time'] + timedelta(minutes=offset))
    return sorted(found)


def et_label(t):
    """New York time, the international board's standard (EST/EDT handled by zoneinfo)."""
    from zoneinfo import ZoneInfo
    local = t.astimezone(ZoneInfo('America/New_York'))
    return local.strftime('%-I:%M %p ET %b %-d, %Y')


def post_event_context(calendar, macro, now, speeches=(), window_h=None):
    """The newest big release already out within window_h hours before now, or None.

    kind: 'fomc' (Fed decision, statement, dot plot, Chair press conference), 'data' (red US
    data such as CPI) or 'speech' (policy speech by a Fed official). Titles only, no figures:
    the generator takes every number from its own sources.
    """
    window = timedelta(hours=POST_WINDOW_H if window_h is None else window_h)
    events = []
    fomc_times = {}
    for meeting in ((macro or {}).get('fomc') or {}).get('meetings', []):
        when = parse_utc(meeting.get('decision'))
        if when:
            fomc_times[when] = bool(meeting.get('sep'))
    grouped = {}
    for event in (calendar or {}).get('events', []):
        if event.get('impact') != 'High':
            continue
        when = parse_utc(event.get('time_utc'))
        if not when:
            continue
        grouped.setdefault(when, []).append(str(event.get('title') or '').strip())
    # FOMC: decision time plus the press conference 30 min later belong to one event.
    for when, sep in fomc_times.items():
        titles = ['Federal Funds Rate', 'FOMC Statement'] + (['FOMC Economic Projections (dot plot)'] if sep else []) + ['FOMC Press Conference']
        for extra in (when, when + timedelta(minutes=30)):
            for title in grouped.pop(extra, []):
                if title and title not in titles and not title.startswith('FOMC') and title != 'Federal Funds Rate':
                    titles.append(title)
        events.append({'kind': 'fomc', 'time': when, 'titles': titles, 'sep': sep})
    for when, titles in grouped.items():
        fed = any(('FOMC' in t or 'Federal Funds' in t) for t in titles)
        events.append({'kind': 'fomc' if fed else 'data', 'time': when, 'titles': [t for t in titles if t][:6], 'sep': False})
    for speech in speeches or ():
        events.append({'kind': 'speech', 'time': speech['time'], 'titles': [speech['title']], 'speaker': speech.get('speaker', ''), 'url': speech.get('url', '')})
    recent = [e for e in events if timedelta(0) <= now - e['time'] <= window]
    if not recent:
        return None
    recent.sort(key=lambda e: e['time'], reverse=True)
    primary = recent[0]
    out = {
        'kind': primary['kind'],
        'time_utc': primary['time'].strftime('%Y-%m-%dT%H:%M:%SZ'),
        'time_vn': vn_label(primary['time']),
        'time_et': et_label(primary['time']),
        'titles': primary['titles'],
        'sep': bool(primary.get('sep')),
    }
    if primary.get('speaker'):
        out['speaker'] = primary['speaker']
    if primary.get('url'):
        out['url'] = primary['url']
    others = [{'kind': e['kind'], 'time_utc': e['time'].strftime('%Y-%m-%dT%H:%M:%SZ'), 'titles': e['titles'][:3]} for e in recent[1:4]]
    if others:
        out['earlier'] = others
    return out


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
    speeches = fetch_speeches()
    fresh = [s for s in speeches if timedelta(0) <= now - s['time'] <= timedelta(hours=3)]
    if fresh:
        print('policy speech: ' + '; '.join(f"{s['title'][:80]} ({vn_label(s['time'])})" for s in fresh[:3]))
    action, target = pick_target(targets(releases, speeches), now)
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
