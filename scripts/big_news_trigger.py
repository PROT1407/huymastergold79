#!/usr/bin/env python3
"""Chạy thêm bảng tin vĩ mô ngay sau tin đỏ Mỹ và FOMC (Fed, dot plot, họp báo).

Chạy bởi .github/workflows/big-news-trigger.yml. GitHub hầu như không chạy cron */10 của repo này
(và red-news-alert */5 chỉ 1–3 lần/ngày), nên job là một "watcher": khi được gọi, nó giữ job
(tối đa BUDGET phút) tới từng mốc trong WATCH_MAX phút tới, gọi bảng đúng mốc, hết giờ thì tự gọi một
watcher mới (workflow_dispatch). Người khởi động watcher: `--kick` ở cuối mỗi lượt h79-publish và
đầu/cuối red-news-alert (các job GitHub thực sự chạy); --kick không ngủ, chỉ gọi watcher khi có mốc
sắp tới/vừa qua và chưa có watcher đang chạy. Đọc data/calendar-us.json
(tin impact High có time_utc) và data/macro-news.json fomc.meetings (giờ công bố quyết định).
Với mỗi tin lớn lúc T, gọi h79-publish (task=macro) ở các mốc:
  - mọi tin đỏ: T+50 và T+95 phút (bỏ T+20 vì báo thường chưa có đủ nội dung)
  - FOMC: T+50 (quyết định, dot plot, họp báo bắt đầu T+30), T+95 (tóm tắt họp báo đầy đủ hơn)
  - phát biểu của quan chức Fed (feed speeches.xml) về chính sách tiền tệ, kinh tế, lạm phát,
    lãi suất: T+50 và T+95 tính từ pubDate. Phát biểu thuần giám sát ngân hàng, thanh toán,
    AI... thì bỏ qua (lọc theo tiêu đề).
post_event_context() cho h79_publish biết bảng đang ở "sau tin" (sự kiện đã công bố trong
POST_WINDOW_H giờ trước) để máy viết tóm tắt nội dung đã công bố thay vì dự đoán trước tin.
Mốc đã qua tối đa LATE_MAX phút vẫn gọi. Trễ hơn nữa thì h79-publish chạy lịch tự bù (chế độ sau
tin, gọi máy viết dù precheck không thấy bài mới nếu bảng chưa cập nhật sau tin). Chống trùng: bỏ qua nếu đã có lượt h79-publish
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
# Red US data (CPI, NFP, PPI...) no longer triggers extra board runs (anh Huy, Dec 10 2026):
# only FOMC and Fed policy speeches do.
REGULAR_OFFSETS = ()
FOMC_OFFSETS = (50, 95)
LATE_MAX = float(os.environ.get('LATE_MAX_MIN', '30'))
HOLD_MAX = float(os.environ.get('HOLD_MAX_MIN', '12'))
WORKFLOW = 'h79-publish.yml'
SELF = 'big-news-trigger.yml'
# Tóm tắt sau tin số liệu Mỹ CHỜ DUYỆT (scripts/data_summary_draft.py), chỉ khi features.json
# dataSummaryReview = true: gọi macro-data-draft.yml (không phải h79-publish) ở T+40 và T+90.
DRAFT_WORKFLOW = 'macro-data-draft.yml'
DRAFT_FEATURE = 'dataSummaryReview'
DRAFT_OFFSETS = (40, 90)
# Watcher job: holds up to BUDGET min (job timeout 355) for targets within WATCH_MAX min.
WATCH_MAX = float(os.environ.get('WATCH_MAX_MIN', '330'))
BUDGET = float(os.environ.get('JOB_BUDGET_MIN', '340'))
STEP_MAX = float(os.environ.get('STEP_MAX_MIN', '10'))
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
FED_WORD_RE = re.compile(r'\bFed\b')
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
    """Return {release time: is_fomc} for High-impact US events and FOMC decisions.
    Non-Fed releases are included with False; targets() ignores them (no extra run after CPI etc.)."""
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
        if not fomc:
            continue  # red US data (CPI, NFP, PPI...) gets no extra run
        for offset in FOMC_OFFSETS:
            found.add(when + timedelta(minutes=offset))
    for speech in speeches or ():
        for offset in SPEECH_OFFSETS:
            found.add(speech['time'] + timedelta(minutes=offset))
    return sorted(found)


DATA_FED_RE = re.compile(r'FOMC|Federal Funds|\bFed\b')


def data_events(calendar):
    """High-impact US data releases that are not Fed/FOMC (CPI, core CPI, NFP, PPI, PCE...),
    grouped by release time: [{'time', 'titles'}], oldest first."""
    grouped = {}
    for event in (calendar or {}).get('events', []):
        if event.get('impact') != 'High':
            continue
        when = parse_utc(event.get('time_utc'))
        title = str(event.get('title') or '').strip()
        if not when or not title:
            continue
        grouped.setdefault(when, []).append(title)
    return [{'time': when, 'titles': titles[:6]} for when, titles in sorted(grouped.items())
            if not any(DATA_FED_RE.search(t) for t in titles)]


def draft_targets(calendar, features):
    """T+40 and T+90 after each US data release, only while dataSummaryReview is on."""
    if (features or {}).get(DRAFT_FEATURE) is not True:
        return []
    return sorted({e['time'] + timedelta(minutes=m) for e in data_events(calendar) for m in DRAFT_OFFSETS})


def et_label(t):
    """New York time, the international board's standard (EST/EDT handled by zoneinfo)."""
    from zoneinfo import ZoneInfo
    local = t.astimezone(ZoneInfo('America/New_York'))
    return local.strftime('%-I:%M %p ET %b %-d, %Y')


def post_event_context(calendar, macro, now, speeches=(), window_h=None):
    """The newest big release already out within window_h hours before now, or None.

    kind: 'fomc' (Fed decision, statement, dot plot, Chair press conference) or 'speech'
    (policy speech by a Fed official). Red US data such as CPI/NFP/PPI never counts: it gets no
    post-event summary. Titles only, no figures: the generator takes every number from its own sources.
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
        fed_speech = any(FED_WORD_RE.search(t) for t in titles)
        if fed or fed_speech:
            events.append({'kind': 'fomc' if fed else 'speech', 'time': when, 'titles': [t for t in titles if t][:6], 'sep': False})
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


ACTIVE = ('queued', 'in_progress', 'waiting', 'pending', 'requested')


def all_targets(now, speeches=None):
    releases = release_times(read_json(ROOT / 'data' / 'calendar-us.json', {}), read_json(ROOT / 'data' / 'macro-news.json', {}))
    return sorted(target_kinds(now, speeches, releases))


def target_kinds(now, speeches=None, releases=None):
    """{target time: {'macro'} | {'draft'} | both}. 'macro' = h79-publish post-event run (Fed only),
    'draft' = data-summary draft for admin review (only while dataSummaryReview is on)."""
    calendar = read_json(ROOT / 'data' / 'calendar-us.json', {})
    if releases is None:
        releases = release_times(calendar, read_json(ROOT / 'data' / 'macro-news.json', {}))
    if speeches is None:
        speeches = fetch_speeches()
    fresh = [s for s in speeches if timedelta(0) <= now - s['time'] <= timedelta(hours=3)]
    if fresh:
        print('policy speech: ' + '; '.join(f"{s['title'][:80]} ({vn_label(s['time'])})" for s in fresh[:3]))
    out = {}
    for t in targets(releases, speeches):
        out.setdefault(t, set()).add('macro')
    for t in draft_targets(calendar, read_json(ROOT / 'data' / 'features.json', {})):
        out.setdefault(t, set()).add('draft')
    return out


def next_target(found, now, horizon_min=None):
    horizon = timedelta(minutes=WATCH_MAX if horizon_min is None else horizon_min)
    soon = [t for t in found if timedelta(0) < t - now <= horizon]
    return soon[0] if soon else None


def watch_step(found, now, started, handled, budget_min=None):
    """One decision of the watcher job.

    ('dispatch', t): target t passed at most LATE_MAX min ago and this job has not handled it.
    ('sleep', seconds): next target is inside this job's time budget; sleep (max STEP_MAX min,
    so new Fed speeches are picked up while waiting).
    ('chain', t): next target is beyond this job's budget but within WATCH_MAX; start a fresh
    watcher run (workflow_dispatch) and end this one.
    ('done', None): nothing within WATCH_MAX.
    """
    budget = timedelta(minutes=BUDGET if budget_min is None else budget_min)
    due = [t for t in found if timedelta(0) <= now - t <= timedelta(minutes=LATE_MAX) and t not in handled]
    if due:
        return 'dispatch', due[-1]
    nxt = next_target(found, now)
    if nxt is None:
        return 'done', None
    remaining = (started + budget - now).total_seconds()
    wait = (nxt - now).total_seconds()
    if wait > remaining:
        return 'chain', nxt
    return 'sleep', max(1, min(wait, STEP_MAX * 60))


def dispatch_macro(target):
    if already_dispatched(target):
        print(f'macro already dispatched for {vn_label(target)}')
        return
    # post_event=1 marks this run as watcher-started: only such runs may use post-event mode.
    api(f'actions/workflows/{WORKFLOW}/dispatches', 'POST', {'ref': 'main', 'inputs': {'task': 'macro', 'post_event': '1'}})
    print(f'dispatched macro for {vn_label(target)}')


def dispatch_draft(target):
    since = (target - timedelta(minutes=2)).strftime('%Y-%m-%dT%H:%M:%SZ')
    data = api(f'actions/workflows/{DRAFT_WORKFLOW}/runs?event=workflow_dispatch&created=%3E%3D{since}&per_page=5')
    if data.get('workflow_runs'):
        print(f'data draft already dispatched for {vn_label(target)}')
        return
    api(f'actions/workflows/{DRAFT_WORKFLOW}/dispatches', 'POST', {'ref': 'main', 'inputs': {'mode': 'draft'}})
    print(f'dispatched data draft for {vn_label(target)}')


def watcher_active():
    data = api(f'actions/workflows/{SELF}/runs?per_page=10')
    return any(run.get('status') in ACTIVE for run in data.get('workflow_runs') or [])


def kick(now, found):
    """Called by jobs that GitHub really runs (h79-publish, red-news-alert). Starts the watcher
    when a T+50/T+95 target is coming within WATCH_MAX and no watcher run is active.
    Cheap: no sleeping, never dispatches h79-publish itself (a target already passed is
    covered by the calling h79-publish run or its post-event catch-up)."""
    nxt = next_target(found, now)
    if nxt is None:
        print('kick: no big-news target within watch window')
        return 0
    if os.environ.get('DRY_RUN') == '1':
        print(f'kick dry run: would start watcher for {vn_label(nxt)}')
        return 0
    if watcher_active():
        print(f'kick: watcher already active (next {vn_label(nxt)})')
        return 0
    api(f'actions/workflows/{SELF}/dispatches', 'POST', {'ref': 'main'})
    print(f'kick: started watcher for {vn_label(nxt)}')
    return 0


def watch(now_fn=None, sleep=time.sleep):
    now_fn = now_fn or (lambda: parse_utc(os.environ.get('NOW_UTC')) or datetime.now(timezone.utc))
    dry = os.environ.get('DRY_RUN') == '1'
    started = now_fn()
    handled = set()
    while True:
        now = now_fn()
        kinds = target_kinds(now)
        found = sorted(kinds)
        action, value = watch_step(found, now, started, handled)
        if action == 'dispatch':
            due = [t for t in found if t <= now and t not in handled and now - t <= timedelta(minutes=LATE_MAX)]
            todo = set().union(*(kinds[t] for t in due)) if due else kinds.get(value, {'macro'})
            handled.update(t for t in found if t <= now)
            for kind in sorted(todo):
                if dry:
                    print(f'dry run: would dispatch {kind} for {vn_label(value)}')
                elif kind == 'draft':
                    dispatch_draft(value)
                else:
                    dispatch_macro(value)
            continue
        if action == 'done':
            print('no big-news target within watch window')
            return 0
        if action == 'chain':
            if dry:
                print(f'dry run: would start a fresh watcher for {vn_label(value)}')
            else:
                api(f'actions/workflows/{SELF}/dispatches', 'POST', {'ref': 'main'})
                print(f'budget used, started a fresh watcher for {vn_label(value)}')
            return 0
        nxt = next_target(found, now)
        print(f'wait {int(value)}s (next target {vn_label(nxt)})'); sys.stdout.flush()
        if dry:
            print('dry run: not sleeping')
            return 0
        sleep(value)


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    if argv and argv[0] == '--kick':
        now = parse_utc(os.environ.get('NOW_UTC')) or datetime.now(timezone.utc)
        return kick(now, all_targets(now))
    return watch()


if __name__ == '__main__':
    try:
        sys.exit(main())
    except Exception as exc:  # never print tokens or URLs with credentials
        print(f'big-news trigger failed: {exc.__class__.__name__}')
        sys.exit(1)
