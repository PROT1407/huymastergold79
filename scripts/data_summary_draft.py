#!/usr/bin/env python3
"""Bản tóm tắt sau tin số liệu Mỹ (CPI, CPI lõi, Nonfarm, PPI, PCE lõi... tin đỏ không phải Fed), CHỜ DUYỆT.

Phần mở rộng, không đụng bảng tin vĩ mô theo giờ (h79_publish.py giữ nguyên). Công tắc:
data/features.json "dataSummaryReview" (mặc định false). Tắt = không tạo gì, không hiện gì công khai.

Chạy tự động, không cần ai bấm:
  - big_news_trigger.py (watcher, được h79-publish và red-news-alert khởi động) gọi workflow
    macro-data-draft.yml (mode=draft) ở T+40 và T+90 phút sau giờ công bố.
  - `--kick` ở cuối mỗi lượt h79-publish: nếu tin đã ra mà chưa có bản nháp (watcher bị lỡ), gọi bù.
mode draft: máy Render viết bản tóm tắt (post_event kind=data) → lưu vào data/macro-pending.json
  status=pending. Không ghi data/macro-news.json. Lần T+90 viết lại bản nháp nếu anh chưa sửa/duyệt.
mode apply (khi anh bấm Đăng trong h79-admin, file macro-pending.json đổi → workflow chạy): mục
  status=approved được thêm lên ĐẦU data/macro-news.json (tin cũ giữ nguyên), rồi status=published.
Không gửi Telegram. Không in token.
"""
from __future__ import annotations

import json
import os
import re
import subprocess
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

HERE = Path(__file__).resolve().parent
if str(HERE) not in sys.path:
    sys.path.insert(0, str(HERE))
import big_news_trigger as bnt  # noqa: E402
import h79_publish as pub  # noqa: E402

ROOT = HERE.parent
PENDING = 'data/macro-pending.json'
FEATURE = 'dataSummaryReview'
WORKFLOW = 'macro-data-draft.yml'
DRAFT_OFFSETS = bnt.DRAFT_OFFSETS  # (40, 90) phút sau giờ công bố
FIRST_MIN = 25                 # sớm nhất được viết bản nháp đầu
REFRESH_MIN = 80               # bản nháp viết trước mốc này được viết lại một lần ở lượt sau
WINDOW_H = 8                   # quá 8 giờ sau tin thì thôi
KEEP_DAYS = 30
VN_EN_RE = re.compile(r'Vietnam|Việt Nam|\bVN\b|giờ VN|ICT|UTC\+7|GMT\+7', re.I)
EN_FIELDS = ('title_en', 'summary_en', 'reason_en')
EDIT_FIELDS = ('title', 'summary', 'reason', 'title_en', 'summary_en', 'reason_en', 'impact', 'category')


def utc_now():
    return bnt.parse_utc(os.environ.get('NOW_UTC')) or datetime.now(timezone.utc)


def read_json(path, default):
    return bnt.read_json(path, default)


def write_json(path, data):
    Path(path).write_text(json.dumps(data, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')


def feature_on(root=ROOT):
    return read_json(Path(root) / 'data' / 'features.json', {}).get(FEATURE) is True


def data_events(calendar):
    return bnt.data_events(calendar)


def draft_targets(calendar, root=ROOT):
    """Watcher targets (T+40, T+90) for data releases; [] while the switch is off."""
    return bnt.draft_targets(calendar, read_json(Path(root) / 'data' / 'features.json', {}))


def draft_id(event):
    return 'data-' + event['time'].strftime('%Y%m%d-%H%M')


def event_context(event):
    return {
        'kind': 'data',
        'time_utc': event['time'].strftime('%Y-%m-%dT%H:%M:%SZ'),
        'time_vn': bnt.vn_label(event['time']),
        'time_et': bnt.et_label(event['time']),
        'titles': event['titles'],
        'sep': False,
    }


def find(pend, did):
    for it in pend.get('items', []):
        if it.get('id') == did:
            return it
    return None


def needs_write(entry, event, now):
    """None = nothing to do; 'first' or 'refresh' otherwise."""
    age = (now - event['time']).total_seconds() / 60
    if age < FIRST_MIN or age > WINDOW_H * 60:
        return None
    if entry is None:
        return 'first'
    if entry.get('status') != 'pending' or entry.get('edited'):
        return None
    made = bnt.parse_utc(entry.get('drafted_utc'))
    if made and (made - event['time']).total_seconds() / 60 < REFRESH_MIN and age >= REFRESH_MIN + 5 and int(entry.get('version') or 1) < 2:
        return 'refresh'
    return None


def due_event(calendar, pend, now):
    """The newest data release that needs a first draft or its one refresh, else (None, None)."""
    for event in reversed(data_events(calendar)):
        need = needs_write(find(pend, draft_id(event)), event, now)
        if need:
            return event, need
    return None, None


def clean_en(item):
    """EN never mentions Vietnam or Vietnam time: drop such sentences."""
    for key in EN_FIELDS:
        text = item.get(key) or ''
        if VN_EN_RE.search(text):
            parts = re.split(r'(?<=[.!?])\s+', text)
            item[key] = ' '.join(p for p in parts if not VN_EN_RE.search(p)).strip()
    return item


# Anh Huy, 00:07 VN Dec 11, 2026: the data-release summary must only be about that release, its
# components, and the market reaction to it. Side notes such as SPDR Gold Trust holdings are dropped
# (VI and EN). Mirrors focusDataSummary in h79-ai-server/src/post-event.js. The scheduled macro
# board (h79_publish.py) is not touched.
SIDE_NOTE_RE = re.compile(
    r'\bSPDR\b|\bGLD\b|gold[- ]backed etfs?|etf vàng|central banks? (?:gold )?(?:buying|purchases)'
    r'|ngân hàng trung ương (?:mua|gom) vàng|bitcoin|crypto|tiền (?:số|điện tử)', re.I)
TOPIC_GROUPS = (
    (r'\bcpi\b|consumer price|giá tiêu dùng',
     r'\bcpi\b|consumer price|giá tiêu dùng|\binflation|lạm phát|energy|năng lượng|gasoline|xăng|\bfood\b|thực phẩm'
     r'|shelter|nhà ở|\brent|tiền thuê|services|dịch vụ|\bgoods\b|hàng hóa|core|lõi|cơ bản'),
    (r'\bppi\b|producer price|giá sản xuất',
     r'\bppi\b|producer price|giá sản xuất|\binflation|lạm phát|energy|năng lượng|\bfood\b|thực phẩm|\bgoods\b|hàng hóa'
     r'|services|dịch vụ|core|lõi|cơ bản'),
    (r'\bpce\b', r'\bpce\b|personal (?:income|spending|consumption)|thu nhập cá nhân|chi tiêu|\binflation|lạm phát|core|lõi|cơ bản'),
    (r'nonfarm|non-farm|payroll|employment|unemployment|jobless|claims|wage|earnings|jolts|việc làm|thất nghiệp',
     r'nonfarm|non-farm|payroll|bảng lương|việc làm|employment|unemploy|thất nghiệp|jobless|claims|trợ cấp|jolts|wage|lương'
     r'|earnings|thu nhập|labor|labour|lao động|hiring|tuyển dụng|jobs?\b'),
    (r'\bgdp\b', r'\bgdp\b|growth|tăng trưởng|kinh tế|economy'),
    (r'retail sales|bán lẻ', r'retail|bán lẻ|tiêu dùng|consumer spending|chi tiêu'),
    (r'\bpmi\b|ism', r'\bpmi\b|\bism\b|manufactur|sản xuất|services|dịch vụ'),
)
GENERAL_RELEASE_RE = re.compile(
    r'\bdata\b|dữ liệu|số liệu|báo cáo|\breport\b|release|công bố|bộ lao động|labor department|labour department'
    r'|bureau|bea\b|census', re.I)
REACTION_RE = re.compile(
    r'vàng|\bgold\b|\bxau\b|bạc|\bsilver\b|\busd\b|dollar|đô la|dxy|\byields?\b|lợi suất|treasur|trái phiếu|\bfed\b'
    r'|federal reserve|cục dự trữ|lãi suất|interest rates?|rate (?:hike|cut)s?|tăng lãi suất|giảm lãi suất|thắt chặt'
    r'|nới lỏng|hawkish|dovish|thị trường|markets?\b|nhà đầu tư|investors?|traders?', re.I)
SENTENCE_SPLIT_RE = re.compile(r'(?<=[.!?])\s+(?=[A-ZÀ-Ỹ0-9"“(])')
FOCUS_FIELDS = ('summary', 'reason', 'summary_en', 'reason_en')


def on_topic_data(sentence, titles):
    text = str(sentence or '')
    if SIDE_NOTE_RE.search(text):
        return False
    if REACTION_RE.search(text) or GENERAL_RELEASE_RE.search(text):
        return True
    joined = ' ; '.join(str(t) for t in (titles or []))
    groups = [words for title, words in TOPIC_GROUPS if re.search(title, joined, re.I)]
    if any(re.search(words, text, re.I) for words in groups):
        return True
    return not groups  # unknown release type: do not guess, keep the sentence


def focus_data_item(item, titles):
    """Drop off-topic sentences from a data-summary draft item. Never empties a field."""
    if not isinstance(item, dict):
        return item
    for key in FOCUS_FIELDS:
        text = item.get(key)
        if not isinstance(text, str) or not text.strip():
            continue
        lines = []
        for line in re.split(r'\n+', text):
            kept = [x.strip() for x in SENTENCE_SPLIT_RE.split(line) if x.strip() and on_topic_data(x, titles)]
            if kept:
                lines.append(' '.join(kept))
        cleaned = '\n'.join(lines).strip()
        if cleaned:
            item[key] = cleaned
    return item


def item_from_payload(payload):
    """First story of the generator board, shaped like a macro-news.json item."""
    scratch = {'items': []}
    first = dict(payload)
    first['board'] = dict(payload.get('board') or {})
    first['board']['items'] = (payload.get('board') or {}).get('items', [])[:1]
    if not pub.apply_macro(scratch, first):
        return None
    item = scratch['items'][0]
    if not item.get('title') or not item.get('summary'):
        return None
    return clean_en(item)


def upsert(pend, event, item, now, need):
    did = draft_id(event)
    entry = find(pend, did)
    if entry is None:
        entry = {'id': did, 'status': 'pending', 'version': 0}
        pend.setdefault('items', []).insert(0, entry)
    entry.update({
        'kind': 'data',
        'event': {'time_utc': event['time'].strftime('%Y-%m-%dT%H:%M:%SZ'), 'time_vn': bnt.vn_label(event['time']),
                  'time_et': bnt.et_label(event['time']), 'titles': event['titles']},
        'item': item,
        'version': int(entry.get('version') or 0) + 1,
        'stage': need,
        'drafted_utc': now.strftime('%Y-%m-%dT%H:%M:%SZ'),
        'drafted_vn': pub.vn_now(now.astimezone(pub.VN))[0],
    })
    return entry


def prune(pend, now):
    cut = now - timedelta(days=KEEP_DAYS)
    keep = [it for it in pend.get('items', []) if (bnt.parse_utc(it.get('drafted_utc')) or now) >= cut]
    changed = len(keep) != len(pend.get('items', []))
    pend['items'] = keep
    return changed


def approve(pend, macro, now):
    """Approved drafts go on top of macro-news.json as new items; older items are untouched."""
    now_vn = now.astimezone(pub.VN)
    stamp, date = pub.vn_now(now_vn)
    added = 0
    for entry in pend.get('items', []):
        if entry.get('status') != 'approved' or not isinstance(entry.get('item'), dict):
            continue
        item = dict(entry['item'])
        focus_data_item(item, (entry.get('event') or {}).get('titles'))
        if not item.get('title') or not item.get('summary') or not (item.get('source') or {}).get('url'):
            entry['status'] = 'pending'
            entry['error'] = 'thiếu tiêu đề, nội dung hoặc nguồn'
            continue
        clean_en(item)
        if item.get('impact') not in ('tăng', 'giảm', 'trung lập'):
            item['impact'] = 'trung lập'
        item['slot'] = pub.macro_slot(now_vn) or 'dem'
        item['published_vn'] = stamp
        item.pop('slug', None)
        item.pop('slug_en', None)
        macro.setdefault('items', []).insert(added, item)
        added += 1
        entry['status'] = 'published'
        entry['published_vn'] = stamp
        entry.pop('error', None)
    if added:
        macro['updated'] = max(str(macro.get('updated') or ''), date)
    return added


def git(*args, check=True):
    return subprocess.run(['git', *args], cwd=ROOT, check=check)


def push(files, message, redo):
    """Commit and push; on a race with another job, reset to origin/main, redo, retry (max 3)."""
    if os.environ.get('GITHUB_ACTIONS') != 'true' and os.environ.get('H79_PUSH') != '1':
        print('local run: not committing')
        return True
    for attempt in range(3):
        if attempt:
            git('fetch', 'origin', 'main')
            git('reset', '--hard', 'origin/main')
            if not redo():
                return True
        git('add', '--', *files)
        if git('diff', '--cached', '--quiet', check=False).returncode == 0:
            return True
        git('-c', 'user.name=PROT1407', '-c', 'user.email=201034500+PROT1407@users.noreply.github.com', 'commit', '-m', message)
        if git('pull', '--rebase', 'origin', 'main', check=False).returncode != 0:
            git('rebase', '--abort', check=False)
            continue
        if git('push', 'origin', 'HEAD:main', check=False).returncode == 0:
            return True
    print('push failed after retries')
    return False


def run_draft(now=None, poster=None, waker=None, root=ROOT):
    now = now or utc_now()
    root = Path(root)
    if not feature_on(root):
        print(f'{FEATURE} is off: no draft')
        return 0
    if not pub.render_auto_on(root):
        print(pub.RENDER_PAUSE_MSG)
        return 0
    calendar = read_json(root / 'data' / 'calendar-us.json', {})
    pend = read_json(root / PENDING, {'items': []})
    event, need = due_event(calendar, pend, now)
    if not event:
        print('no US data release needs a draft now')
        return 0
    ctx = event_context(event)
    print(f"data draft ({need}): {'; '.join(event['titles'])} at {ctx['time_vn']}")
    datetime_vn = pub.vn_now(now.astimezone(pub.VN))[0]
    try:
        (waker or pub.wake)(pub.api_base())
        payload = (poster or pub.post_board)(pub.api_base(), 'macro', datetime_vn, event=ctx)
    except SystemExit as exc:
        print(f'generator gave no draft ({exc.code if isinstance(exc.code, str) else "error"})')
        return 0 if exc.code == 'no articles' else 1
    item = item_from_payload(payload)
    if not item:
        print('generator board had no usable first story: no draft')
        return 0
    focus_data_item(item, event['titles'])

    def redo():
        fresh = read_json(root / PENDING, {'items': []})
        if needs_write(find(fresh, draft_id(event)), event, now) is None:
            return False
        upsert(fresh, event, item, now, need)
        prune(fresh, now)
        write_json(root / PENDING, fresh)
        return True

    redo()
    push([PENDING], f'H79 bản tóm tắt chờ duyệt {draft_id(event)}', redo)
    print(f'saved pending draft {draft_id(event)}')
    return 0


def run_apply(now=None, root=ROOT):
    now = now or utc_now()
    root = Path(root)

    def redo():
        pend = read_json(root / PENDING, {'items': []})
        before = json.dumps(pend, sort_keys=True)
        macro = read_json(root / 'data' / 'macro-news.json', {'items': []})
        if not approve(pend, macro, now):
            if json.dumps(pend, sort_keys=True) != before:
                write_json(root / PENDING, pend)  # an approved draft missing a field goes back to pending with a note
                return True
            return False
        write_json(root / 'data' / 'macro-news.json', macro)
        write_json(root / PENDING, pend)
        if os.environ.get('SKIP_SEO') != '1':
            subprocess.run([sys.executable, str(root / 'scripts' / 'build-seo.py')], cwd=root, check=True)
        return True

    if not redo():
        print('no approved draft')
        return 0
    files = [PENDING, 'data/macro-news.json', 'tin', 'en/stories', 'bai', 'en/posts', 'sitemap.xml', 'robots.txt', 'index.html', 'tin-tuc.html', 'en/news.html']
    files = [f for f in files if (root / f).exists()]
    ok = push(files, 'H79 đăng bản tóm tắt sau tin đã duyệt', redo)
    print('published approved draft' if ok else 'approved draft not pushed')
    return 0 if ok else 1


def kick(now=None, root=ROOT):
    """Cheap catch-up from h79-publish: start the draft workflow when a release needs a draft
    and no draft run is active. Never calls Render itself."""
    now = now or utc_now()
    if not feature_on(root):
        return 0
    if not pub.render_auto_on(root):
        print(pub.RENDER_PAUSE_MSG)
        return 0
    event, need = due_event(read_json(Path(root) / 'data' / 'calendar-us.json', {}), read_json(Path(root) / PENDING, {'items': []}), now)
    if not event:
        print('draft kick: nothing due')
        return 0
    if os.environ.get('DRY_RUN') == '1':
        print(f'draft kick dry run: would start {WORKFLOW} ({need})')
        return 0
    runs = bnt.api(f'actions/workflows/{WORKFLOW}/runs?per_page=5').get('workflow_runs') or []
    if any(r.get('status') in bnt.ACTIVE for r in runs):
        print('draft kick: a draft run is already active')
        return 0
    bnt.api(f'actions/workflows/{WORKFLOW}/dispatches', 'POST', {'ref': 'main', 'inputs': {'mode': 'draft'}})
    print(f'draft kick: started {WORKFLOW} ({need})')
    return 0


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    mode = argv[0] if argv else 'draft'
    if mode == 'apply':
        return run_apply()
    if mode == '--kick':
        return kick()
    return run_draft()


if __name__ == '__main__':
    try:
        sys.exit(main())
    except SystemExit:
        raise
    except Exception as exc:  # never print tokens
        print(f'data draft failed: {exc.__class__.__name__}')
        sys.exit(1)
