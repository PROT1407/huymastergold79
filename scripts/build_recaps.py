#!/usr/bin/env python3
"""Hub H79 – báo cáo tuần / tháng của tài khoản thật HUYGOLD79 (CPT MT5, cent USC) → data/recaps/.

Nguồn: API công khai CPT Ratings (cùng nguồn với scripts/update_track_record.py), không cần secret.
  * history/2251/charts?detalization=Detailed – equity, balance, chỉ số return theo giờ (giờ máy chủ CPT).
  * trading/2251/positions/public – danh sách lệnh (để đếm lệnh đóng, tỷ lệ thắng, profit factor trong kỳ).
  * history/2251/monthly – % tháng theo equity do CPT tính (dùng cho báo cáo tháng).
  * reports/2251/indicators – max drawdown toàn thời gian.

Cách tính:
  * % kỳ = time-weighted return trên chỉ số return của CPT (đã loại ảnh hưởng nạp/rút). Tuần tự tính;
    tháng lấy số CPT công bố (returnChange) nếu có.
  * DD cuối kỳ = từ đỉnh chỉ số return từ đầu tài khoản tới cuối kỳ. DD sâu nhất trong kỳ = từ đỉnh
    (tính từ đầu kỳ) tới đáy trong kỳ.
  * Nạp/rút: khoản nạp đầu tháng và lần rút lớn thấy trên số dư CPT (balance − lãi đã chốt).
Không gửi Facebook/Telegram. Chỉ ghi data/recaps/.
"""
import json, os, sys, urllib.parse, urllib.request
from datetime import datetime, timedelta, timezone, date

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT_DIR = os.path.join(ROOT, 'data', 'recaps')
UA = 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124 Safari/537.36'
CPT = 'https://socialrating.cptmarkets.com/api/'
KEY = 'widget_key=Abc123456@'
ACCOUNT_ID = 2251
VN = timezone(timedelta(hours=7))
TRACK = 'https://h79gold.com/track-record.html'


def get(url):
    req = urllib.request.Request(url, headers={'User-Agent': UA, 'Accept': 'application/json'})
    with urllib.request.urlopen(req, timeout=60) as r:
        return json.loads(r.read().decode('utf-8', 'replace'))


def ts(s):
    return datetime.fromisoformat(s[:19])


def r2(x):
    return None if x is None else round(float(x), 2)


def vi_num(x, n=2, sign=False):
    if x is None:
        return '—'
    s = f'{x:,.{n}f}'.replace(',', 'X').replace('.', ',').replace('X', '.')
    if sign and x > 0:
        s = '+' + s
    return s.replace('-', '−')


def vi_int(x):
    return f'{int(x):,}'.replace(',', '.')


def dmy(d):
    return d.strftime('%d/%m/%Y')


def load():
    hourly = get(CPT + f'history/{ACCOUNT_ID}/charts?detalization=Detailed&{KEY}')
    hourly = [x for x in hourly if x.get('ee') and 'rt' in x]
    hourly.sort(key=lambda x: x['tp'])
    pos = get(CPT + f'trading/{ACCOUNT_ID}/positions/public?' + urllib.parse.urlencode(
        {'scope': 'Any', '$top': 20000, '$count': 'true', 'widget_key': 'Abc123456@'}))
    items = pos.get('items') or []
    if pos.get('count') and len(items) < pos['count']:
        raise SystemExit('CPT: danh sách lệnh bị cắt, không ghi báo cáo')
    closed = [p for p in items if p.get('closeTime') and p.get('profit') is not None]
    monthly = get(CPT + f'history/{ACCOUNT_ID}/monthly?{KEY}')
    ind = get(CPT + f'reports/{ACCOUNT_ID}/indicators?{KEY}')
    if len(hourly) < 24 or not closed:
        raise SystemExit('CPT: thiếu dữ liệu, không ghi báo cáo')
    return hourly, closed, monthly, ind


def cash_events(hourly):
    """Nạp: khoản dương lúc 01:00 ngày 01 hằng tháng. Rút: khoản âm từ 1.000 USC trở lên."""
    ev, prev = [], None
    for x in hourly:
        v = x['bl'] - x.get('rp', 0)
        if prev is not None:
            diff = v - prev
            t = x['tp']
            if t[8:10] == '01' and t[11:16] == '01:00' and diff > 0:
                ev.append((t, round(diff, 2), 'nap'))
            elif diff <= -1000:
                ev.append((t, round(diff, 2), 'rut'))
        prev = v
    return ev


def value_at(hourly, t):
    """Điểm cuối cùng có tp <= t."""
    best = None
    for x in hourly:
        if ts(x['tp']) <= t:
            best = x
        else:
            break
    return best


def twr(hourly, start, end):
    base = value_at(hourly, start)
    pts = [x for x in hourly if start < ts(x['tp']) <= end]
    if not base or not pts:
        return None
    idx, prev = 1.0, base
    for x in pts:
        p0, p1 = 100 + prev['rt'], 100 + x['rt']
        if p0 > 0:
            idx *= p1 / p0
        prev = x
    return (idx - 1) * 100


def dd_end(hourly, end):
    peak = 0
    cur = None
    for x in hourly:
        if ts(x['tp']) > end:
            break
        v = 100 + x['rt']
        peak = max(peak, v)
        cur = v
    return None if not cur or not peak else (peak - cur) / peak * 100


def dd_period(hourly, start, end):
    base = value_at(hourly, start)
    if not base:
        return None
    peak, m = 100 + base['rt'], 0.0
    for x in hourly:
        t = ts(x['tp'])
        if t <= start:
            continue
        if t > end:
            break
        v = 100 + x['rt']
        peak = max(peak, v)
        m = max(m, (peak - v) / peak * 100)
    return m


def trade_stats(closed, start, end):
    sel = [p for p in closed if start < ts(p['closeTime']) <= end]
    wins = [p['profit'] for p in sel if p['profit'] > 0]
    losses = [p['profit'] for p in sel if p['profit'] < 0]
    gp, gl = sum(wins), -sum(losses)
    return {
        'trades': len(sel),
        'won': len(wins),
        'lost': len(losses),
        'win_rate_pct': r2(len(wins) / len(sel) * 100) if sel else None,
        'profit_factor': r2(gp / gl) if gl > 0 else None,
        'closed_profit_usc': r2(sum(p['profit'] for p in sel)),
    }


def comment(kind, gain, dd_end_v, dd_per, st, dep, wd):
    ky = 'Tuần' if kind == 'weekly' else 'Tháng'
    parts = []
    if st['trades'] == 0:
        parts.append(f'{ky} này không có lệnh nào đóng.')
    elif gain is None:
        parts.append(f'{ky} này chưa đủ dữ liệu để tính kết quả.')
    elif gain > 0.05:
        parts.append(f'{ky} tăng {vi_num(gain)}% tính trên equity.')
    elif gain < -0.05:
        parts.append(f'{ky} giảm {vi_num(abs(gain))}% tính trên equity.')
    else:
        parts.append(f'{ky} gần như đi ngang.')
    if st['trades']:
        s = f'Có {vi_int(st["trades"])} lệnh đóng'
        if st['win_rate_pct'] is not None:
            s += f', thắng {vi_num(st["win_rate_pct"], 1)}%'
        if st['profit_factor'] is not None:
            s += f', profit factor {vi_num(st["profit_factor"])}'
            if st['profit_factor'] < 1:
                s += ' (tổng lệnh lỗ lớn hơn tổng lệnh thắng)'
        parts.append(s + '.')
    if dd_per is not None and dd_end_v is not None:
        parts.append(f'Trong kỳ, mức sụt giảm sâu nhất so với đỉnh là {vi_num(dd_per)}%; cuối kỳ tài khoản còn thấp hơn đỉnh từ đầu {vi_num(dd_end_v)}%.')
    if dep or wd:
        bits = []
        if dep:
            bits.append(f'nạp {vi_int(round(dep))} USC')
        if wd:
            bits.append(f'rút {vi_int(round(wd))} USC')
        parts.append('Trong kỳ có ' + ' và '.join(bits) + '; % ở trên đã loại ảnh hưởng của việc nạp/rút.')
    if gain is not None and gain < -0.05:
        parts.append('Kỳ lỗ cũng được đăng như kỳ lãi, để người xem thấy đủ cả hai chiều.')
    return ' '.join(parts)


def build(kind, start, end, hourly, closed, cash, monthly_map, max_dd_all, now_vn):
    last = value_at(hourly, end)
    base = value_at(hourly, start)
    if not last or not base:
        return None
    gain = twr(hourly, start, end)
    gain_src = 'Tự tính từ chỉ số return theo giờ của CPT Ratings'
    if kind == 'monthly':
        m = monthly_map.get(start.strftime('%Y-%m'))
        if m is not None:
            gain, gain_src = m, 'CPT Ratings, % tháng theo equity'
    dep = sum(v for t, v, k in cash if k == 'nap' and start < ts(t) <= end)
    wd = -sum(v for t, v, k in cash if k == 'rut' and start < ts(t) <= end)
    st = trade_stats(closed, start, end)
    d_end, d_per = dd_end(hourly, end), dd_period(hourly, start, end)
    sd, ed = start.date(), (end - timedelta(days=1)).date()
    if kind == 'weekly':
        rid = f'weekly-{sd.isoformat()}'
        label = f'Tuần {sd.strftime("%d/%m")} – {dmy(ed)}'
    else:
        rid = f'monthly-{sd.strftime("%Y-%m")}'
        label = f'Tháng {sd.strftime("%m/%Y")}'
    rec = {
        'id': rid,
        'kind': kind,
        'label': label,
        'period_start': sd.isoformat(),
        'period_end': ed.isoformat(),
        'gain_pct': r2(gain),
        'gain_source': gain_src,
        'balance_change_pct': r2(twr_balance(hourly, start, end)),
        'dd_end_pct': r2(d_end),
        'dd_period_max_pct': r2(d_per),
        'max_dd_all_time_pct': r2(max_dd_all),
        **st,
        'deposits_usc': r2(dep),
        'withdrawals_usc': r2(wd),
        'equity_end_usc': r2(last['ee']),
        'balance_end_usc': r2(last['bl']),
        'open_note': 'Số cuối kỳ theo giờ máy chủ CPT.',
        'source': 'CPT Markets Social Trading (Ratings 1896), tài khoản HUYGOLD79, cent USC',
        'track_record_url': TRACK,
        'generated_vn': now_vn.strftime('%H:%M %d/%m/%Y'),
    }
    rec['comment'] = comment(kind, rec['gain_pct'], rec['dd_end_pct'], rec['dd_period_max_pct'], st, dep, wd)
    rec['post_vi'] = post_text(rec)
    return rec


def twr_balance(hourly, start, end):
    base = value_at(hourly, start)
    pts = [x for x in hourly if start < ts(x['tp']) <= end]
    if not base or not pts:
        return None
    idx, prev = 1.0, base
    for x in pts:
        p0, p1 = 100 + prev.get('rt_bl', prev['rt']), 100 + x.get('rt_bl', x['rt'])
        if p0 > 0:
            idx *= p1 / p0
        prev = x
    return (idx - 1) * 100


def post_text(r):
    ky = 'tuần' if r['kind'] == 'weekly' else 'tháng'
    L = [f'📊 Báo cáo {ky} H79 – {r["label"]}',
         'Tài khoản thật HUYGOLD79 (CPT Markets, MT5, cent USC)',
         '',
         f'• Kết quả kỳ (equity): {vi_num(r["gain_pct"], 2, True)}%',
         f'• Drawdown cuối kỳ so với đỉnh: {vi_num(r["dd_end_pct"])}% · sâu nhất trong kỳ: {vi_num(r["dd_period_max_pct"])}%',
         f'• Drawdown lớn nhất từ đầu tài khoản: {vi_num(r["max_dd_all_time_pct"])}%',
         f'• Lệnh đóng: {vi_int(r["trades"])} · tỷ lệ thắng: {vi_num(r["win_rate_pct"], 1)}% · profit factor: {vi_num(r["profit_factor"])}',
         f'• Nạp: {vi_int(round(r["deposits_usc"] or 0))} USC · Rút: {vi_int(round(r["withdrawals_usc"] or 0))} USC',
         '',
         r['comment'],
         '',
         f'Xem hồ sơ đầy đủ: {TRACK}',
         'Kết quả quá khứ không bảo đảm kết quả tương lai. Không phải lời khuyên đầu tư.']
    return '\n'.join(L)


def periods(hourly, now_srv_date, sunday_evening=False):
    first = ts(hourly[0]['tp']).date()
    today = now_srv_date
    # tuần: thứ Hai → Chủ nhật, chỉ tuần đã kết thúc (Chủ nhật < hôm nay)
    monday = today - timedelta(days=today.weekday())
    weeks = []
    m = first - timedelta(days=first.weekday())
    while m + timedelta(days=6) < today or (sunday_evening and m + timedelta(days=6) == today):
        weeks.append((datetime.combine(m, datetime.min.time()), datetime.combine(m + timedelta(days=7), datetime.min.time())))
        m += timedelta(days=7)
    months = []
    y, mo = first.year, first.month
    while date(y, mo, 1) < date(today.year, today.month, 1):
        s = date(y, mo, 1)
        ny, nm = (y + 1, 1) if mo == 12 else (y, mo + 1)
        months.append((datetime.combine(s, datetime.min.time()), datetime.combine(date(ny, nm, 1), datetime.min.time())))
        y, mo = ny, nm
    return weeks, months


def main():
    hourly, closed, monthly, ind = load()
    now_utc = datetime.now(timezone.utc)
    now_vn = now_utc.astimezone(VN)
    # Giờ máy chủ CPT: điểm cuối cùng của dữ liệu. Lấy ngày theo điểm cuối + 1 giờ.
    last_t = ts(hourly[-1]['tp'])
    today = last_t.date()
    cash = cash_events(hourly)
    mmap = {m['month'][:7]: m.get('returnChange') for m in monthly if m.get('month')}
    max_dd_all = ind.get('maxDrawdown')
    weeks, months = periods(hourly, today, now_vn.weekday() == 6 and now_vn.hour >= 18)
    os.makedirs(OUT_DIR, exist_ok=True)
    index = {'updated_vn': now_vn.strftime('%H:%M %d/%m/%Y'), 'weekly': [], 'monthly': []}
    for kind, plist in (('weekly', weeks), ('monthly', months)):
        for s, e in plist:
            rec = build(kind, s, e, hourly, closed, cash, mmap, max_dd_all, now_vn)
            if not rec:
                continue
            path = os.path.join(OUT_DIR, rec['id'] + '.json')
            old = None
            if os.path.exists(path):
                with open(path, encoding='utf-8') as fh:
                    old = json.load(fh)
            if old:
                a = {k: v for k, v in old.items() if k != 'generated_vn'}
                b = {k: v for k, v in rec.items() if k != 'generated_vn'}
                if a == b:
                    rec = old
            with open(path, 'w', encoding='utf-8') as fh:
                json.dump(rec, fh, ensure_ascii=False, indent=1)
                fh.write('\n')
            index[kind].append({'id': rec['id'], 'label': rec['label'], 'gain_pct': rec['gain_pct']})
    index['weekly'].reverse()
    index['monthly'].reverse()
    with open(os.path.join(OUT_DIR, 'index.json'), 'w', encoding='utf-8') as fh:
        json.dump(index, fh, ensure_ascii=False, indent=1)
        fh.write('\n')
    print('Báo cáo tuần:', len(index['weekly']), '| tháng:', len(index['monthly']),
          '| mới nhất:', index['weekly'][0]['id'] if index['weekly'] else '-', index['monthly'][0]['id'] if index['monthly'] else '-')


if __name__ == '__main__':
    main()
