/* Lấp khoảng trống: ô "Lệnh H79 đang theo dõi" (trang chủ) + thẻ giá nhanh / nhận định mới nhất ở cột phải trang tin tức.
   Chỉ hiển thị điều suy ra được từ dữ liệu: ngày/vùng/SL/TP của nhận định và so giá spot hiện tại với vùng (không nói đã khớp/lãi). */
(function () {
  'use strict';
  /* Công tắc từng mục: data/features.json = { "<mục>": true|false, ... }. Mục nào true -> thêm class "fg-<mục>" vào <html>, CSS/JS của mục đó mới chạy.
     Mục mới thêm sau này mặc định false. Xem thử riêng: ?h79preview=1 (lưu localStorage) bật TẤT CẢ mục kể cả mục đang tắt; ?h79preview=0 xoá.
     Không mục nào bật -> file này không thêm class nào, trang giữ nguyên như cũ. Trang quản lý: h79-admin.html. */
  const KEY = 'h79_preview', qs = new URLSearchParams(location.search), pv = qs.get('h79preview');
  const KNOWN = ['homeOrders', 'homeOrdersEn', 'cptCard', 'newsSidebar', 'stickyCard', 'mobileLayout'];
  try {
    if (pv === '1') localStorage.setItem(KEY, '1'); else if (pv === '0') localStorage.removeItem(KEY);
    if (pv === '0' || pv === '1') { qs.delete('h79preview'); const q = qs.toString(); history.replaceState(null, '', location.pathname + (q ? '?' + q : '') + location.hash); }
  } catch (e) { }
  const localOn = () => { try { return localStorage.getItem(KEY) === '1'; } catch (e) { return false; } };
  const HM = window.HMG;
  if (!HM) return;
  const allOn = j => { const o = {}; KNOWN.concat(Object.keys(j || {})).forEach(k => { if (/^[A-Za-z0-9_]+$/.test(k) && typeof (j||{})[k] !== 'string') o[k] = true; }); return o; };
  let started = false;
  function apply(flags) {
    const on = Object.keys(flags || {}).filter(k => flags[k] === true && /^[A-Za-z0-9_]+$/.test(k));
    if (!on.length) return;
    const cl = document.documentElement.classList;
    on.forEach(k => cl.add('fg-' + k));
    if (started) return;
    started = true; cl.add('fillgaps'); start(flags);
  }
  if (localOn()) { apply(allOn()); HM.getJSON(HM.ROOT + 'data/features.json').then(j => apply(allOn(j))).catch(() => { }); }
  else HM.getJSON(HM.ROOT + 'data/features.json').then(j => apply(j)).catch(() => { });

  function start(F) {
  const on = k => F[k] === true || localOn();
  const H = window.HMG, $ = id => document.getElementById(id), E = H.esc;
  const EN = /^en/i.test(document.documentElement.lang || '');
  const T = EN
    ? { title: 'H79 plan on watch', gold: 'Gold impact', open: 'Read the post →', price: 'Spot', zoneIn: 'Price inside the zone', wait: 'Waiting for price to reach the zone', above: 'Price is above the stop level',
        below: 'Price is below the stop level', sell: 'SELL', buy: 'BUY', sl: 'SL', tp: 'TP', plan: 'Daily Outlook', none: 'No active plan yet.', stale: 'Plan of' }
    : { title: 'Lệnh H79 đang theo dõi', open: 'Xem bài nhận định →', price: 'Giá giao ngay', zoneIn: 'Giá trong vùng', wait: 'Chờ giá về vùng', above: 'Giá đã vượt mức SL',
        below: 'Giá đã thủng mức SL', sell: 'BÁN', buy: 'MUA', sl: 'SL', tp: 'TP', plan: 'Nhận định chung', none: 'Chưa có kế hoạch.', stale: 'Kế hoạch ngày' };

  /* "3.677 – 3.722" (VI) hay "3,677–3,722" (EN) -> [3677, 3722]. Chỉ nhận số nguyên nghìn hoặc số có phần thập phân 1–2 chữ số. */
  const num = s => {
    s = String(s).replace(/\s/g, '');
    if (/^\d{1,3}([.,]\d{3})+$/.test(s) || /^\d+$/.test(s)) return +s.replace(/[.,]/g, '');
    const m = s.match(/^(\d[\d.,]*)[.,](\d{1,2})$/);
    return m ? +(m[1].replace(/[.,]/g, '') + '.' + m[2]) : NaN;
  };
  const nums = s => (String(s || '').match(/\d[\d.,]*\d|\d/g) || []).map(num).filter(x => !isNaN(x));
  const f1 = n => H.fmt(n, 1);

  const byTime = (a, b) => (b.date + (b.time || '')).localeCompare(a.date + (a.time || ''));
  const isPlan = s => s && !s.news && !s.example;
  const hasLegs = s => !!(s && s.summary && ((s.summary.sell && s.summary.sell.zone) || (s.summary.buy && s.summary.buy.zone)));
  const latest = (list, pred) => (list || []).filter(pred).sort(byTime)[0];
  /* Sidebar vẫn lấy bài “Nhận định chung” mới nhất có vùng lệnh — không đổi theo công tắc hộp trang chủ. */
  const pick = list => latest(list, s => isPlan(s) && s.session === 'Nhận định chung' && hasLegs(s));
  const SESS = { chung: 'Nhận định chung', a: 'Phiên Á', au: 'Phiên Âu', my: 'Phiên Mỹ', 'tong-quan': 'Tổng quan' };
  const CHUNG_DAYS = 3; /* auto: nhận định chung chỉ ưu tiên khi còn mới trong 3 ngày */
  const daysAgo = s => { const t = Date.parse((s.date || '') + 'T00:00:00Z'); return isNaN(t) ? Infinity : (Date.now() - t) / 864e5; };
  const srcOf = j => {
    const ok = ['auto', 'chung-first', 'latest', 'chung', 'a', 'au', 'my', 'tong-quan', 'pin'];
    const v = (j && j.homeOrdersSource) || '';
    return { source: ok.indexOf(v) >= 0 ? (v === 'chung-first' ? 'auto' : v) : 'auto', pin: (j && typeof j.homeOrdersPin === 'string') ? j.homeOrdersPin : '' };
  };
  const pickHome = (list, src, pin) => {
    list = list || [];
    if (src === 'pin') {
      const p = String(pin || '');
      if (!p) return null;
      return list.find(s => s.id === p || s.url === p || s.url_en === p) || null;
    }
    if (src === 'latest') return latest(list, s => isPlan(s) && hasLegs(s)) || latest(list, isPlan);
    /* auto: chỉ lấy bài có vùng lệnh thật. Ưu tiên nhận định chung khi còn mới (≤3 ngày)
       và chưa bị bài mới hơn (phiên/tổng quan) có vùng lệnh thay thế. Không lấy bài chung cũ hơn 3 ngày
       nếu đã có bài mới hơn có vùng lệnh. */
    if (src === 'auto' || src === 'chung-first') {
      const ordered = latest(list, s => isPlan(s) && hasLegs(s));
      const c = latest(list, s => isPlan(s) && s.session === 'Nhận định chung' && hasLegs(s));
      if (c && daysAgo(c) <= CHUNG_DAYS) {
        const cKey = c.date + (c.time || '');
        if (ordered && (ordered.date + (ordered.time || '')) > cKey) return ordered;
        return c;
      }
      return ordered || null;
    }
    const sess = SESS[src];
    if (sess) return latest(list, s => isPlan(s) && s.session === sess);
    return latest(list, s => isPlan(s) && s.session === 'Nhận định chung');
  };

  /* EN: chữ vùng/SL/TP lấy từ bản dịch (*_en). Còn sót tiếng Việt (hoặc thiếu bản dịch mà bản Việt có chữ) -> chỉ giữ các con số có sẵn trong bài. */
  const VI_MARKS = /[\u0300\u0301\u0302\u0303\u0306\u0309\u031b\u0323]/;
  const plain = t => String(t || '').normalize('NFD').replace(/[\u0300-\u036f]/g, '').replace(/[đĐ]/g, 'd');
  const VI_WORDS = /\bxem\s*xet\b|\bho\s*tro\b|\bkhong\b|\bmuc\b|\bvung\b|\bnen\b|\bhoi\b|\bban\b|\bmua\b|\btren\b|\bduoi\b|\bcho\b|\bkhi\b|\bsau\b|\bgia\b/i;
  const hasVi = t => VI_MARKS.test(String(t || '').normalize('NFD')) || /[đĐ]/.test(String(t || '')) || VI_WORDS.test(plain(t));
  const numsOnly = t => (String(t || '').match(/\d[\d.,]*\d|\d/g) || []).join('-');
  const enText = (en, vi) => {
    const e = en == null ? '' : String(en).trim(), v = vi == null ? '' : String(vi).trim();
    if (e && !hasVi(e)) return e;
    if (!e && v && !hasVi(v)) return v;
    return numsOnly(/\d/.test(e) ? e : v);
  };
  const SESS_EN = { 'Nhận định chung': 'Daily Outlook', 'Phiên Á': 'Asia Session', 'Phiên Âu': 'Europe Session', 'Phiên Mỹ': 'US Session', 'Tổng quan': 'Market Overview' };
  const sessEn = s => { if (SESS_EN[s.session]) return SESS_EN[s.session]; const e = String(s.session_en || '').trim(); return e && !hasVi(e) ? e : T.plan; };
  /* Giờ VN 24h "20:37" -> "8:37 PM" */
  const t12 = t => { const m = String(t || '').match(/^(\d{1,2}):(\d{2})/); if (!m) return ''; const h = +m[1]; return `${h % 12 || 12}:${m[2]} ${h >= 12 ? 'PM' : 'AM'}`; };

  const legs = s => ['sell', 'buy'].filter(k => s.summary[k] && s.summary[k].zone).map(k => {
    const o = s.summary[k], z = EN ? (o.zone_en || o.zone) : o.zone, sl = EN ? (o.sl_en || o.sl) : o.sl, tp = EN ? (o.tp_en || o.tp) : o.tp;
    const zn = nums(z), sln = nums(sl);
    return { k, z, sl, tp, lo: zn.length >= 2 ? Math.min(zn[0], zn[1]) : NaN, hi: zn.length >= 2 ? Math.max(zn[0], zn[1]) : NaN, slNum: /^[\d.,\s]+$/.test(String(sl || '')) && sln.length === 1 ? sln[0] : NaN };
  });

  const status = (leg, p) => {
    if (!p || isNaN(leg.lo)) return null;
    if (p >= leg.lo && p <= leg.hi) return ['in', T.zoneIn];
    if (!isNaN(leg.slNum)) {
      if (leg.k === 'sell' && p > leg.slNum) return ['out', T.above];
      if (leg.k === 'buy' && p < leg.slNum) return ['out', T.below];
    }
    return ['', T.wait];
  };

  const dShort = d => { const [y, m, dd] = d.split('-'); return EN ? new Date(Date.UTC(+y, +m - 1, +dd)).toLocaleDateString('en-US', { month: 'short', day: 'numeric', timeZone: 'UTC' }) : dd + '/' + m; };

  let PLAN = null, HOME = null, HOME_EN = null;
  const link = s => (EN ? s.url_en : s.url) || s.url;
  const planTitle = s => (EN ? (s.headline_en || s.title_en) : (s.headline || s.title)) || '';

  /* Cùng cách chọn bài như VN (homeOrdersSource / homeOrdersPin), chỉ bỏ bài vi_only. */
  const pickHomeEn = (list, src, pin) => pickHome((list || []).filter(s => !s.vi_only), src, pin);
  const legsEn = s => ['sell', 'buy'].filter(k => { const o = s.summary && s.summary[k]; return o && (o.zone || o.zone_en); }).map(k => {
    const o = s.summary[k];
    const z = enText(o.zone_en, o.zone), sl = enText(o.sl_en, o.sl), zn = nums(z), sln = nums(sl);
    return { k, z, sl, tp: enText(o.tp_en, o.tp), lo: zn.length >= 2 ? Math.min(zn[0], zn[1]) : NaN, hi: zn.length >= 2 ? Math.max(zn[0], zn[1]) : NaN, slNum: /^[\d.,\s]+$/.test(String(sl || '')) && sln.length === 1 ? sln[0] : NaN };
  });

  function drawHome() {
    const box = $('h79-plan'); if (!box || !on(EN ? 'homeOrdersEn' : 'homeOrders')) return;
    const S = EN ? HOME_EN : HOME;
    if (!S || (EN && !S.url_en)) { box.hidden = true; return; }
    const D = H.data, p = D && D.xau, L = EN ? legsEn(S) : (hasLegs(S) ? legs(S) : []);
    const meta = EN
      ? `${E(sessEn(S))} ${dShort(S.date)}${t12(S.time) ? ' ' + t12(S.time) : ''}${p ? ` · ${T.price} $${f1(p)}` : ''}`
      : `${E(S.session || T.plan)} ${dShort(S.date)}${S.time ? ' ' + S.time : ''}${p ? ` · ${T.price} $${f1(p)}` : ''}`;
    const rows = L.length
      ? L.map(l => {
          const st = status(l, p);
          return `<div class="pb-row"><b class="${l.k}">${l.k === 'sell' ? T.sell : T.buy}</b> ${E(l.z)}${l.sl ? ` · ${T.sl} ${E(l.sl)}` : ''}${l.tp ? ` · ${T.tp} ${E(l.tp)}` : ''}${st ? `<br><span class="pb-st ${st[0]}">${E(st[1])}</span>` : ''}</div>`;
        }).join('')
      : `<p class="pb-meta" style="margin:8px 0 0">${EN ? 'This post has no buy/sell zone yet.' : 'Bài này chưa có vùng BÁN/MUA.'}</p>`;
    box.innerHTML = `<h3>🎯 ${T.title}</h3><div class="pb-meta">${meta}</div>${rows}<a class="pb-link" href="${E(EN ? S.url_en : link(S))}">${T.open}</a>`;
    box.hidden = false;
  }

  function drawSide() {
    const el = $('sc-plan'); if (!el || !on('newsSidebar')) return;
    if (!PLAN) { el.hidden = true; return; }
    const L = legs(PLAN), D = H.data, p = D && D.xau;
    const html = `<h3>🎯 ${EN ? 'Latest plan' : 'Nhận định mới nhất'}</h3><div class="pb-meta muted small">${T.plan} ${dShort(PLAN.date)}${PLAN.time ? ' ' + PLAN.time : ''}</div>
      <p class="small" style="margin:6px 0 4px;font-weight:700">${E(planTitle(PLAN))}</p>
      ${L.map(l => { const st = status(l, p); return `<div class="small"><b style="color:var(--${l.k === 'sell' ? 'down' : 'up'})">${l.k === 'sell' ? T.sell : T.buy}</b> ${E(l.z)}${l.sl ? ` · ${T.sl} ${E(l.sl)}` : ''}${st ? ` · <span class="muted">${E(st[1])}</span>` : ''}</div>`; }).join('')}
      <a class="small" style="display:inline-block;margin-top:6px;font-weight:700" href="${E(link(PLAN))}">${T.open}</a>`;
    el.innerHTML = html; el.hidden = false;
  }

  function drawPrice() {
    const el = $('sc-price'); if (!el || !on('newsSidebar')) return;
    const D = H.data, row = n => (D.rows || []).find(r => r.name === n);
    const tr = v => H.fmt(v / 1e6, 2);
    const lines = [];
    if (D.xau) lines.push([EN ? 'Spot gold (XAU/USD)' : 'Vàng thế giới', '$' + f1(D.xau)]);
    if (EN && D.dxy) lines.push(['DXY', H.fmt(D.dxy, 2)]);
    const sjc = row('SJC'), nh = row('SJC nhẫn 9999');
    if (!EN && sjc && sjc.sell) lines.push(['SJC mua – bán', tr(sjc.buy) + ' – ' + tr(sjc.sell)]);
    if (!EN && nh && nh.sell) lines.push(['Nhẫn SJC 9999', tr(nh.buy) + ' – ' + tr(nh.sell)]);
    el.querySelector('.sc-rows').innerHTML = lines.length ? lines.map(l => `<div><span>${E(l[0])}</span><b>${E(l[1])}</b></div>`).join('') : '<div><span>…</span></div>';
    const u = el.querySelector('[data-sc-unit]'); if (u) u.textContent = EN ? '' : 'triệu đồng/lượng · ' + (D.time ? D.time.toLocaleTimeString('vi-VN', { hour: '2-digit', minute: '2-digit' }) : '');
  }

  const applyPlans = (list, feat) => {
    const src = srcOf(feat);
    PLAN = pick(list);
    HOME = pickHome(list, src.source, src.pin);
    HOME_EN = EN ? pickHomeEn(list, src.source, src.pin) : null;
    drawHome(); drawSide();
  };
  Promise.all([
    H.getJSON(H.ROOT + 'data/strategies.json'),
    H.getJSON(H.ROOT + 'data/features.json').catch(() => ({}))
  ]).then(([d, j]) => applyPlans(d.strategies, j)).catch(() => { PLAN = null; HOME = null; HOME_EN = null; drawHome(); drawSide(); });
  if (H) { H.pickHome = pickHome; H.srcOf = srcOf; }
  H.sub(() => { drawHome(); drawSide(); drawPrice(); });
  }
})();
