/* H79 Performance & Trade Journal (Hiệu suất & Nhật ký lệnh H79).
   Hiện trong <section id="h79-pj" data-feature="performanceJournal" hidden> trên
   tai-khoan-follow.html (VI) và en/copy-trading.html (EN). common.js tự bỏ hidden khi
   features.json có performanceJournal=true hoặc khi đang xem thử (?h79preview=1).
   Dữ liệu: data/performance-journal.json (scripts/build_performance_journal.py).
   Biểu đồ: TradingView Lightweight Charts v4.2.1 (chỉ tải khi mục được hiện). */
(function () {
  'use strict';
  var SEC_ID = 'h79-pj', KEY = 'performanceJournal';
  var LIB = 'https://unpkg.com/lightweight-charts@4.2.1/dist/lightweight-charts.standalone.production.js';
  var sec = document.getElementById(SEC_ID);
  if (!sec) return;
  var H = window.HMG || {};
  var EN = (document.documentElement.lang || '').toLowerCase().indexOf('en') === 0 || /\/en\//.test(location.pathname);
  var ROOT = H.ROOT || '';

  var T = EN ? {
    title: '📈 H79 Performance & Trade Journal',
    sample: 'Sample illustrative data — not live account results',
    preview: 'Preview only: this section is switched off in admin, so visitors cannot see it yet.',
    kpis: ['Total return', 'Win rate', 'Max drawdown', 'Profit factor', 'Sharpe ratio', 'Total trades'],
    equity: 'Equity curve', drawdown: 'Drawdown %',
    monthly: 'Monthly returns (%)', year: 'Year', ytd: 'YTD',
    months: ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'],
    journal: 'Closed trade journal',
    filters: { all: 'All', win: 'Winning', loss: 'Losing', BUY: 'BUY', SELL: 'SELL' },
    cols: ['Closed (ET)', 'Symbol', 'Side', 'Lots', 'Entry', 'Exit', 'P/L (USD)', 'Return', 'Note'],
    none: 'No trades match this filter.', more: 'Show more', less: 'Show fewer',
    start: 'Starting balance', updated: 'Updated', trades: 'trades',
    err: 'The performance data could not be loaded right now.',
    chartErr: 'The chart library could not be loaded.',
    note: 'Past performance does not guarantee future results.'
  } : {
    title: '📈 Hiệu suất & Nhật ký lệnh H79',
    sample: 'Dữ liệu mẫu minh họa — chưa phải kết quả tài khoản thật',
    preview: 'Chế độ xem thử: mục này đang tắt trong admin nên người đọc chưa thấy.',
    kpis: ['Tổng lợi nhuận', 'Tỷ lệ thắng', 'Mức sụt giảm tối đa', 'Hệ số lợi nhuận', 'Tỷ lệ Sharpe', 'Tổng số lệnh'],
    equity: 'Đường cong lợi nhuận', drawdown: 'Mức sụt giảm %',
    monthly: 'Lợi nhuận theo tháng (%)', year: 'Năm', ytd: 'Cả năm',
    months: ['T1', 'T2', 'T3', 'T4', 'T5', 'T6', 'T7', 'T8', 'T9', 'T10', 'T11', 'T12'],
    journal: 'Nhật ký lệnh đã đóng',
    filters: { all: 'Tất cả', win: 'Lệnh thắng', loss: 'Lệnh thua', BUY: 'BUY', SELL: 'SELL' },
    cols: ['Đóng lệnh (giờ VN)', 'Mã', 'Lệnh', 'Lot', 'Giá vào', 'Giá ra', 'Lãi/lỗ (USD)', 'Lợi nhuận', 'Ghi chú'],
    none: 'Không có lệnh nào khớp bộ lọc.', more: 'Xem thêm', less: 'Thu gọn',
    start: 'Vốn ban đầu', updated: 'Cập nhật', trades: 'lệnh',
    err: 'Hiện chưa tải được dữ liệu hiệu suất.',
    chartErr: 'Chưa tải được thư viện biểu đồ.',
    note: 'Hiệu suất quá khứ không đảm bảo kết quả tương lai.'
  };

  function esc(s) {
    if (H.esc) return H.esc(s == null ? '' : String(s));
    return String(s == null ? '' : s).replace(/[&<>"']/g, function (c) {
      return { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c];
    });
  }
  function num(n, d) {
    if (n == null || isNaN(n)) return '—';
    d = d == null ? 2 : d;
    return Number(n).toLocaleString(EN ? 'en-US' : 'vi-VN', { minimumFractionDigits: d, maximumFractionDigits: d });
  }
  function pct(n, d, sign) {
    if (n == null || isNaN(n)) return '—';
    return (sign && n > 0 ? '+' : '') + num(n, d == null ? 2 : d) + '%';
  }
  function usd(n, sign) {
    if (n == null || isNaN(n)) return '—';
    return (n < 0 ? '-' : (sign && n > 0 ? '+' : '')) + '$' + num(Math.abs(n), 2);
  }
  function cls(n) { return n > 0 ? 'up' : (n < 0 ? 'down' : ''); }
  function cssVar(name, fb) {
    var v = getComputedStyle(document.documentElement).getPropertyValue(name).trim();
    return v || fb;
  }

  var CSS = ''
    + '#h79-pj .pj-head{display:flex;flex-wrap:wrap;align-items:center;gap:8px 12px;margin-bottom:6px}'
    + '#h79-pj .pj-head h2{margin:0}'
    + '#h79-pj .pj-sample{display:inline-block;padding:4px 11px;border-radius:999px;font-size:.76rem;font-weight:800;background:#ff9a2e;color:#2a1500}'
    + '#h79-pj .pj-preview{margin:6px 0 10px;padding:7px 12px;border:1px dashed var(--gold);border-radius:10px;color:var(--gold);font-size:.84rem;font-weight:600}'
    + '#h79-pj .pj-meta{margin:0 0 12px}'
    + '#h79-pj .pj-kpis{display:grid;grid-template-columns:repeat(6,1fr);gap:8px;margin:0 0 16px}'
    + '#h79-pj .pj-kpi{border:1px solid var(--line);border-radius:12px;background:var(--bg2);padding:10px 8px;text-align:center}'
    + '#h79-pj .pj-kpi span{display:block;font-size:.74rem;color:var(--muted);line-height:1.3;min-height:2.2em}'
    + '#h79-pj .pj-kpi b{display:block;font-size:1.2rem;margin-top:4px;font-variant-numeric:tabular-nums}'
    + '#h79-pj .pj-tabs,#h79-pj .pj-filters{display:flex;flex-wrap:wrap;gap:6px;margin:0 0 8px}'
    + '#h79-pj .pj-btn{border:1px solid var(--line);background:var(--bg2);color:var(--txt);border-radius:999px;padding:5px 13px;font:600 .84rem inherit;cursor:pointer}'
    + '#h79-pj .pj-btn[aria-pressed=true]{background:var(--gold);border-color:var(--gold);color:#1a1405}'
    + '#h79-pj .pj-chartwrap{position:relative;border:1px solid var(--line);border-radius:12px;overflow:hidden;background:var(--bg2)}'
    + '#h79-pj .pj-chart{width:100%;height:320px}'
    + '#h79-pj .pj-tip{position:absolute;z-index:3;pointer-events:none;display:none;padding:6px 9px;border-radius:8px;background:rgba(13,17,23,.92);border:1px solid var(--gold);color:#e9edf3;font-size:.78rem;line-height:1.45;white-space:nowrap}'
    + '#h79-pj .pj-sub{margin:18px 0 8px;font-size:1.02rem;color:var(--gold)}'
    + '#h79-pj .pj-month td,#h79-pj .pj-month th{padding:7px 6px;text-align:center;font-size:.84rem}'
    + '#h79-pj .pj-month th:first-child,#h79-pj .pj-month td:first-child{text-align:left}'
    + '#h79-pj .pj-month td.pos{background:rgba(22,199,132,.18);color:var(--up);font-weight:700}'
    + '#h79-pj .pj-month td.neg{background:rgba(234,57,67,.18);color:var(--down);font-weight:700}'
    + '#h79-pj .pj-tblwrap{max-height:460px;overflow:auto;border:1px solid var(--line);border-radius:12px}'
    + '#h79-pj .pj-tblwrap .tbl{display:table;font-size:.86rem}'
    + '#h79-pj .pj-tblwrap .tbl th{position:sticky;top:0;z-index:1}'
    + '#h79-pj .pj-tblwrap .tbl td{padding:7px 8px;white-space:nowrap}'
    + '#h79-pj .pj-tblwrap .tbl td:last-child{white-space:normal;text-align:left;min-width:150px}'
    + '#h79-pj .pj-side{font-weight:800;font-size:.78rem;padding:1px 7px;border-radius:6px}'
    + '#h79-pj .pj-side.BUY{background:rgba(22,199,132,.16);color:var(--up)}'
    + '#h79-pj .pj-side.SELL{background:rgba(234,57,67,.16);color:var(--down)}'
    + '#h79-pj .pj-more{margin-top:8px;text-align:center}'
    + '@media(max-width:900px){#h79-pj .pj-kpis{grid-template-columns:repeat(3,1fr)}}'
    + '@media(max-width:480px){#h79-pj .pj-kpis{grid-template-columns:repeat(2,1fr)}#h79-pj .pj-chart{height:260px}#h79-pj .pj-kpi b{font-size:1.08rem}}';

  function injectCSS() {
    if (document.getElementById('h79-pj-css')) return;
    var s = document.createElement('style'); s.id = 'h79-pj-css'; s.textContent = CSS;
    document.head.appendChild(s);
  }

  var libPromise = null;
  function loadLib() {
    if (window.LightweightCharts) return Promise.resolve(window.LightweightCharts);
    if (libPromise) return libPromise;
    libPromise = new Promise(function (ok, no) {
      var s = document.createElement('script');
      s.src = LIB; s.async = true;
      s.onload = function () { window.LightweightCharts ? ok(window.LightweightCharts) : no(new Error('lib')); };
      s.onerror = function () { libPromise = null; no(new Error('lib')); };
      document.head.appendChild(s);
    });
    return libPromise;
  }

  function fmtTime(s) {
    var m = /^(\d{4})-(\d{2})-(\d{2})[ T](\d{2}):(\d{2})/.exec(s || '');
    if (!m) return esc(s || '');
    if (!EN) return m[4] + ':' + m[5] + ' ' + m[3] + '/' + m[2] + '/' + m[1];
    var h = +m[4], ap = h >= 12 ? 'PM' : 'AM', h12 = h % 12 || 12;
    return T.months[+m[2] - 1] + ' ' + (+m[3]) + ', ' + m[1] + ' ' + h12 + ':' + m[5] + ' ' + ap;
  }

  var state = { data: null, mode: 'equity', filter: 'all', limit: 15, chart: null, series: null, ro: null };

  function renderShell(d) {
    var m = d.metrics || {};
    var kvals = [
      { v: pct(m.total_return_pct, 2, true), c: cls(m.total_return_pct) },
      { v: pct(m.win_rate_pct, 1), c: '' },
      { v: pct(m.max_drawdown_pct, 2), c: m.max_drawdown_pct < 0 ? 'down' : '' },
      { v: num(m.profit_factor, 2), c: '' },
      { v: num(m.sharpe, 2), c: '' },
      { v: m.total_trades == null ? '—' : String(m.total_trades), c: '' }
    ];
    var html = '<div class="pj-head"><h2>' + T.title + '</h2>'
      + (d.is_sample ? '<span class="pj-sample">' + esc(T.sample) + '</span>' : '') + '</div>'
      + '<div class="pj-preview" id="pj-preview" hidden>' + esc(T.preview) + '</div>'
      + '<p class="small muted pj-meta">' + esc(EN ? (d.account_label_en || '') : (d.account_label_vi || ''))
      + ' · ' + esc(T.start) + ': ' + usd(d.starting_balance) + ' · ' + esc(T.updated) + ': '
      + esc(EN ? (d.updated_et || '') : (d.updated_vn || '')) + '</p>'
      + '<div class="pj-kpis">' + kvals.map(function (k, i) {
        return '<div class="pj-kpi"><span>' + esc(T.kpis[i]) + '</span><b class="' + k.c + '">' + k.v + '</b></div>';
      }).join('') + '</div>'
      + '<div class="pj-tabs" role="tablist">'
      + '<button type="button" class="pj-btn" data-mode="equity" aria-pressed="true">' + esc(T.equity) + '</button>'
      + '<button type="button" class="pj-btn" data-mode="drawdown" aria-pressed="false">' + esc(T.drawdown) + '</button></div>'
      + '<div class="pj-chartwrap"><div class="pj-chart" id="pj-chart"></div><div class="pj-tip" id="pj-tip"></div></div>'
      + '<h3 class="pj-sub">' + esc(T.monthly) + '</h3><div class="tbl-wrap" id="pj-monthly"></div>'
      + '<h3 class="pj-sub">' + esc(T.journal) + '</h3><div class="pj-filters" id="pj-filters"></div>'
      + '<div class="pj-tblwrap" id="pj-trades"></div><div class="pj-more" id="pj-more"></div>'
      + '<p class="small muted" style="margin-top:10px">' + esc(T.note) + '</p>';
    sec.innerHTML = html;
  }

  function renderMonthly(d) {
    var box = document.getElementById('pj-monthly');
    var rows = d.monthly_returns || [];
    var h = '<table class="tbl pj-month"><thead><tr><th>' + esc(T.year) + '</th>'
      + T.months.map(function (x) { return '<th>' + x + '</th>'; }).join('') + '<th>' + esc(T.ytd) + '</th></tr></thead><tbody>';
    rows.forEach(function (r) {
      h += '<tr><td><b>' + esc(r.year) + '</b></td>';
      for (var i = 1; i <= 12; i++) {
        var k = (i < 10 ? '0' : '') + i, v = r.months ? r.months[k] : null;
        var c = v == null ? '' : (v > 0 ? 'pos' : (v < 0 ? 'neg' : ''));
        h += '<td class="' + c + '">' + (v == null ? '<span class="muted">·</span>' : pct(v, 1, true)) + '</td>';
      }
      var y = r.ytd;
      h += '<td class="' + (y == null ? '' : (y > 0 ? 'pos' : (y < 0 ? 'neg' : ''))) + '"><b>' + pct(y, 1, true) + '</b></td></tr>';
    });
    box.innerHTML = h + '</tbody></table>';
  }

  function renderFilters() {
    var box = document.getElementById('pj-filters');
    box.innerHTML = ['all', 'win', 'loss', 'BUY', 'SELL'].map(function (f) {
      return '<button type="button" class="pj-btn" data-filter="' + f + '" aria-pressed="' + (state.filter === f) + '">' + esc(T.filters[f]) + '</button>';
    }).join('');
  }

  function renderTrades(d) {
    var all = (d.trades || []).slice().reverse();
    var f = state.filter;
    var list = all.filter(function (t) {
      if (f === 'win') return t.pnl_usd > 0;
      if (f === 'loss') return t.pnl_usd < 0;
      if (f === 'BUY' || f === 'SELL') return t.side === f;
      return true;
    });
    var box = document.getElementById('pj-trades');
    var more = document.getElementById('pj-more');
    if (!list.length) { box.innerHTML = '<p class="muted small" style="padding:12px">' + esc(T.none) + '</p>'; more.innerHTML = ''; return; }
    var h = '<table class="tbl"><thead><tr>' + T.cols.map(function (c) { return '<th>' + esc(c) + '</th>'; }).join('') + '</tr></thead><tbody>';
    list.slice(0, state.limit).forEach(function (t) {
      h += '<tr><td>' + fmtTime(EN ? t.close_et : t.close_vn) + '</td><td>' + esc(t.symbol) + '</td>'
        + '<td><span class="pj-side ' + (t.side === 'SELL' ? 'SELL' : 'BUY') + '">' + esc(t.side) + '</span></td>'
        + '<td>' + num(t.lots, 2) + '</td><td>' + num(t.entry, 2) + '</td><td>' + num(t.exit, 2) + '</td>'
        + '<td class="' + cls(t.pnl_usd) + '"><b>' + usd(t.pnl_usd, true) + '</b></td>'
        + '<td class="' + cls(t.return_pct) + '">' + pct(t.return_pct, 2, true) + '</td>'
        + '<td class="muted">' + esc(EN ? (t.note_en || '') : (t.note_vi || '')) + '</td></tr>';
    });
    box.innerHTML = h + '</tbody></table>';
    if (list.length > 15) {
      var expanded = state.limit >= list.length;
      more.innerHTML = '<button type="button" class="pj-btn" data-more="1">' + esc(expanded ? T.less : T.more)
        + ' (' + Math.min(state.limit, list.length) + '/' + list.length + ' ' + esc(T.trades) + ')</button>';
    } else more.innerHTML = '';
  }

  function chartData(d) {
    var key = state.mode === 'drawdown' ? 'drawdown_pct' : 'equity';
    return (d.equity_curve || []).filter(function (p) { return p && p.time && p[key] != null; })
      .map(function (p) { return { time: p.time, value: p[key], ret: p.return_pct, dd: p.drawdown_pct, eq: p.equity }; });
  }

  function drawChart(LC, d) {
    var el = document.getElementById('pj-chart');
    if (!el) return;
    if (state.chart) { try { state.chart.remove(); } catch (e) { } state.chart = null; }
    var txt = cssVar('--muted', '#8d97a7'), line = cssVar('--line', 'rgba(255,215,120,.14)');
    var gold = cssVar('--gold', '#f0b90b'), down = cssVar('--down', '#ea3943');
    var dd = state.mode === 'drawdown';
    var chart = LC.createChart(el, {
      width: el.clientWidth, height: el.clientHeight,
      layout: { background: { type: 'solid', color: 'transparent' }, textColor: txt, fontSize: 11 },
      grid: { vertLines: { color: line }, horzLines: { color: line } },
      rightPriceScale: { borderColor: line },
      timeScale: { borderColor: line, timeVisible: false },
      crosshair: { mode: 1 },
      localization: { locale: EN ? 'en-US' : 'vi-VN', priceFormatter: function (v) { return dd ? num(v, 1) + '%' : num(v, 0); } },
      handleScroll: { vertTouchDrag: false }
    });
    var series = chart.addAreaSeries(dd ? {
      lineColor: down, topColor: 'rgba(234,57,67,.05)', bottomColor: 'rgba(234,57,67,.35)', lineWidth: 2,
      priceLineVisible: false
    } : {
      lineColor: gold, topColor: 'rgba(240,185,11,.35)', bottomColor: 'rgba(240,185,11,.02)', lineWidth: 2,
      priceLineVisible: false
    });
    var data = chartData(d);
    series.setData(data.map(function (p) { return { time: p.time, value: p.value }; }));
    chart.timeScale().fitContent();
    state.chart = chart; state.series = series;

    var tip = document.getElementById('pj-tip');
    chart.subscribeCrosshairMove(function (param) {
      if (!tip) return;
      if (!param || !param.time || !param.point || param.point.x < 0 || param.point.y < 0) { tip.style.display = 'none'; return; }
      var pt = param.seriesData.get(series);
      if (!pt) { tip.style.display = 'none'; return; }
      var key = typeof param.time === 'string' ? param.time : '';
      var src = data.filter(function (p) { return p.time === key; })[0] || {};
      var mm = /^(\d{4})-(\d{2})-(\d{2})$/.exec(key);
      var label = mm ? (EN ? T.months[+mm[2] - 1] + ' ' + (+mm[3]) + ', ' + mm[1] : mm[3] + '/' + mm[2] + '/' + mm[1]) : key;
      tip.innerHTML = '<b>' + esc(label) + '</b><br>' + esc(T.equity) + ': ' + usd(src.eq) + ' (' + pct(src.ret, 2, true) + ')'
        + '<br>' + esc(T.drawdown) + ': ' + pct(src.dd, 2);
      tip.style.display = 'block';
      var w = el.clientWidth, tw = tip.offsetWidth;
      var x = param.point.x + 14; if (x + tw > w - 4) x = param.point.x - tw - 14;
      tip.style.left = Math.max(4, x) + 'px';
      tip.style.top = Math.max(4, param.point.y - 10) + 'px';
    });
    if (window.ResizeObserver) {
      if (state.ro) state.ro.disconnect();
      state.ro = new ResizeObserver(function () {
        if (state.chart && el.clientWidth) { state.chart.applyOptions({ width: el.clientWidth }); state.chart.timeScale().fitContent(); }
      });
      state.ro.observe(el);
    }
  }

  function setupChart(d) {
    loadLib().then(function (LC) { drawChart(LC, d); }).catch(function () {
      var el = document.getElementById('pj-chart');
      if (el) el.innerHTML = '<p class="muted small" style="padding:14px">' + esc(T.chartErr) + '</p>';
    });
  }

  function bindEvents(d) {
    sec.addEventListener('click', function (ev) {
      var b = ev.target.closest && ev.target.closest('button');
      if (!b || !sec.contains(b)) return;
      if (b.dataset.mode) {
        if (state.mode === b.dataset.mode) return;
        state.mode = b.dataset.mode;
        sec.querySelectorAll('[data-mode]').forEach(function (x) { x.setAttribute('aria-pressed', String(x === b)); });
        setupChart(d);
      } else if (b.dataset.filter) {
        state.filter = b.dataset.filter; state.limit = 15;
        renderFilters(); renderTrades(d);
      } else if (b.dataset.more) {
        var n = (d.trades || []).length;
        state.limit = state.limit >= n ? 15 : n;
        renderTrades(d);
      }
    });
  }

  function previewBanner() {
    var local = false;
    try { local = localStorage.getItem('h79_preview') === '1'; } catch (e) { }
    if (!local) return;
    fetch(ROOT + 'data/features.json?t=' + Date.now(), { cache: 'no-store' }).then(function (r) { return r.ok ? r.json() : {}; })
      .then(function (j) {
        var p = document.getElementById('pj-preview');
        if (p && !(j && j[KEY] === true)) p.hidden = false;
      }).catch(function () { });
  }

  var started = false;
  function start() {
    if (started || sec.hidden) return;
    started = true;
    injectCSS();
    fetch(ROOT + 'data/performance-journal.json?t=' + Date.now(), { cache: 'no-store' })
      .then(function (r) { if (!r.ok) throw new Error('HTTP ' + r.status); return r.json(); })
      .then(function (d) {
        state.data = d;
        renderShell(d); renderMonthly(d); renderFilters(); renderTrades(d);
        bindEvents(d); previewBanner(); setupChart(d);
      })
      .catch(function (e) {
        if (window.console) console.warn('performance journal:', e);
        sec.innerHTML = '<h2>' + T.title + '</h2><p class="muted small">' + esc(T.err) + '</p>';
      });
  }

  function init() {
    start();
    if (!started && 'MutationObserver' in window) {
      var mo = new MutationObserver(function () { start(); if (started) mo.disconnect(); });
      mo.observe(sec, { attributes: true, attributeFilter: ['hidden'] });
    }
  }
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', init); else init();
})();
