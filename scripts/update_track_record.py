#!/usr/bin/env python3
"""Hub H79 – lấy số liệu công khai của tài khoản HUYGOLD79 (CPT Markets, cent USC) vào data/track-record.json.

Nguồn:
  * CPT Markets Social Trading (Ratings 1896, tài khoản 2251) – API công khai mà widget trên tai-khoan-follow.html dùng.
  * Myfxbook portfolio 12141090 – chỉ lấy được khi Myfxbook không chặn (Cloudflare thường trả 403 cho máy chủ).
    Nếu không lấy được, giữ nguyên số Myfxbook đã lưu lần trước (kèm thời điểm lấy của lần đó).
Không cần secret. Không gửi Telegram/Facebook. Chỉ ghi data/track-record.json.
"""
import json, os, re, sys, urllib.request
from datetime import datetime, timezone, timedelta

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT = os.path.join(ROOT, 'data', 'track-record.json')
UA = 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124 Safari/537.36'
CPT = 'https://socialrating.cptmarkets.com/api/'
KEY = '?widget_key=Abc123456@'
PROFILE_ID, ACCOUNT_ID = 1896, 2251
MFX = 'https://www.myfxbook.com/portfolio/huymastergold/12141090'
VN = timezone(timedelta(hours=7))


def get(url, timeout=30):
    req = urllib.request.Request(url, headers={'User-Agent': UA, 'Accept': 'application/json,text/html'})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read().decode('utf-8', 'replace')


def r2(x, n=2):
    return None if x is None else round(float(x), n)


def cpt():
    prof = json.loads(get(CPT + f'rating/5/profile/{PROFILE_ID}' + KEY))
    ind = json.loads(get(CPT + f'reports/{ACCOUNT_ID}/indicators' + KEY))
    mon = json.loads(get(CPT + f'history/{ACCOUNT_ID}/monthly' + KEY))
    charts = json.loads(get(CPT + f'history/{ACCOUNT_ID}/charts?detalization=Daily&widget_key=Abc123456@'))
    acc = prof['account']
    if prof.get('profileId') != PROFILE_ID or acc.get('currency') != 'USC':
        raise SystemExit('CPT: dữ liệu không đúng tài khoản/tiền tệ, không ghi')
    if not ind.get('totalClosedTrades'):
        raise SystemExit('CPT: không có số lệnh, không ghi')
    monthly = [{'month': m['month'][:7], 'equity_pct': r2(m.get('returnChange')), 'balance_pct': r2(m.get('returnBalanceChange')),
                'profit_usc': r2(m.get('profit'))} for m in mon if m.get('month')]
    curve = [{'d': c['tp'][:10], 'eq': r2(c.get('ee')), 'bal': r2(c.get('bl')), 'rt': r2(c.get('rt'))}
             for c in charts if c.get('ee')]
    bal, eq = acc.get('balance'), acc.get('equity')
    floating = acc.get('floatingPnL')
    return {
        'source': 'CPT Markets Social Trading (Ratings 1896)',
        'source_url': 'https://socialrating.cptmarkets.com/widgets/ratings/1896?widgetKey=Abc123456@&lang=en&preview=P3U9MTNiMDU3JmE9MjI1MSZwPTE4OTYmdz01',
        'updated_utc': prof.get('updatedUtc'),
        'account_name': prof.get('accountName'),
        'currency': acc.get('currency'),
        'leverage': acc.get('leverage'),
        'server': (prof.get('server') or {}).get('name'),
        'registration': (acc.get('registrationDate') or '')[:10],
        'age_days': prof.get('age'),
        'balance_usc': r2(bal),
        'equity_usc': r2(eq),
        'floating_usc': r2(floating),
        'equity_vs_balance_pct': r2(eq / bal * 100) if bal else None,
        'open_trades': ind.get('currentOpenTrades'),
        'return_all_time_equity_pct': r2(ind.get('returnAllTime')),
        'return_all_time_balance_pct': r2(ind.get('returnAllTimeBalance')),
        'return_half_year_pct': r2(ind.get('returnHalfYear')),
        'return_quarter_pct': r2(ind.get('returnQuarter')),
        'return_month_pct': r2(ind.get('returnMonth')),
        'avg_monthly_return_pct': r2(ind.get('geometricAverageReturnMonthly')),
        'max_drawdown_equity_pct': r2(ind.get('maxDrawdown')),
        'max_drawdown_balance_pct': r2(ind.get('maxDrawdownBalance')),
        'max_drawdown_time': (ind.get('maxDrawdownTime') or '')[:10],
        'sharpe_equity': r2(ind.get('sharpeRatio')),
        'sharpe_balance': r2(ind.get('sharpeRatioBalance')),
        'recovery_factor': r2(ind.get('recoveryFactor')),
        'closed_trades': ind.get('totalClosedTrades'),
        'won_trades': ind.get('wonTrades'),
        'win_rate_pct': r2(prof.get('winRate'), 1),
        'performance_fee_pct': r2(prof.get('extension', {}).get('performanceFeeReq'), 0),
        'followers': prof.get('extension', {}).get('investors'),
        'monthly': monthly,
        'curve': curve,
    }


def num(s):
    s = s.replace(',', '').replace('USC', '').replace('%', '').replace('+', '').strip()
    try:
        return float(s)
    except ValueError:
        return None


def myfxbook():
    try:
        html = get(MFX)
    except Exception as e:  # 403 Cloudflare v.v.
        return None, f'không tải được ({e})'
    text = re.sub(r'<[^>]+>', ' ', html)
    text = re.sub(r'\s+', ' ', text)
    def f(label):
        m = re.search(re.escape(label) + r'\s*:?\s*([^|]{0,40})', text)
        return m.group(1).strip() if m else None
    gain = f('Gain')
    if not gain or 'Cent' not in text:
        return None, 'trang không có số liệu (có thể bị chặn)'
    out = {'source': 'Myfxbook portfolio huymastergold (12141090)', 'source_url': MFX}
    pairs = {'gain_pct': 'Gain', 'abs_gain_pct': 'Abs. Gain', 'monthly_pct': 'Monthly', 'drawdown_pct': 'Drawdown',
             'deposits_usc': 'Deposits', 'withdrawals_usc': 'Withdrawals', 'profit_factor': 'Profit Factor',
             'sharpe': 'Sharpe Ratio', 'trades': 'Trades'}
    for k, lab in pairs.items():
        v = f(lab)
        m = re.search(r'-?[\d,.]+', v or '')
        out[k] = num(m.group(0)) if m else None
    for k, lab in {'avg_win_usc': 'Average Win', 'avg_loss_usc': 'Average Loss'}.items():
        v = f(lab) or ''
        m = re.search(r'USC\s*(-?[\d,.]+)', v)
        out[k] = num(m.group(1)) if m else None
    return out, 'ok'


def main():
    prev = {}
    if os.path.exists(OUT):
        with open(OUT, encoding='utf-8') as fh:
            prev = json.load(fh)
    now = datetime.now(timezone.utc)
    data = dict(prev)
    data['cpt'] = cpt()
    data['fetched_utc'] = now.strftime('%Y-%m-%dT%H:%M:%SZ')
    data['fetched_vn'] = now.astimezone(VN).strftime('%H:%M %d/%m/%Y')
    mfx, msg = myfxbook()
    if mfx:
        mfx['fetched_utc'] = data['fetched_utc']
        mfx['fetched_vn'] = data['fetched_vn']
        data['myfxbook'] = mfx
    data['myfxbook_status'] = msg
    data['links'] = {
        'myfxbook': MFX,
        'cpt_ratings': data['cpt']['source_url'],
        'cpt_register': 'https://portal.cptmarkets.com/user/register?inviteid=CWo5B5Cs6-MT5&inviteType=1',
    }
    tmp = OUT + '.tmp'
    with open(tmp, 'w', encoding='utf-8') as fh:
        json.dump(data, fh, ensure_ascii=False, indent=1)
        fh.write('\n')
    os.replace(tmp, OUT)
    print('CPT ok:', data['cpt']['balance_usc'], 'USC,', data['cpt']['closed_trades'], 'lệnh | Myfxbook:', msg)


if __name__ == '__main__':
    main()
