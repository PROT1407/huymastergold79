/* Hub H79 – track-record.html: vẽ số liệu từ data/track-record.json (GitHub Actions cập nhật hằng ngày từ CPT Ratings, Myfxbook khi lấy được). */
(function () {
  'use strict';
  var $ = function (id) { return document.getElementById(id); };
  function fmt(n, d) { if (n === null || n === undefined || isNaN(n)) return '–'; return Number(n).toLocaleString('vi-VN', { minimumFractionDigits: d === undefined ? 2 : d, maximumFractionDigits: d === undefined ? 2 : d }); }
  function pct(n) { if (n === null || n === undefined || isNaN(n)) return '–'; return (n > 0 ? '+' : n < 0 ? '−' : '') + fmt(Math.abs(n)) + '%'; }
  function cls(n) { return n > 0 ? 'u' : n < 0 ? 'd' : ''; }
  function dmy(s) { if (!s) return '–'; var p = s.slice(0, 10).split('-'); return p.length === 3 ? p[2] + '/' + p[1] + '/' + p[0] : s; }
  function utcToVn(s) { if (!s) return '–'; var d = new Date(s.replace(/\.\d+$/, '') + (/Z$/.test(s) ? '' : 'Z')); if (isNaN(d)) return s; return d.toLocaleString('vi-VN', { timeZone: 'Asia/Ho_Chi_Minh', hour: '2-digit', minute: '2-digit', day: '2-digit', month: '2-digit', year: 'numeric' }); }
  function set(id, html, c) { var e = $(id); if (!e) return; e.innerHTML = html; if (c) e.className = c; }

  function bars(monthly) {
    var rows = (monthly || []).filter(function (m) { return !(m.equity_pct === 0 && m.balance_pct === 0 && m.profit_usc === 0); });
    if (!rows.length) return '';
    var mx = Math.max.apply(null, rows.map(function (m) { return Math.abs(m.equity_pct || 0); }).concat([1]));
    return rows.map(function (m) {
      var v = m.equity_pct || 0, w = Math.max(2, Math.abs(v) / mx * 100);
      var lab = m.month.slice(5) + '/' + m.month.slice(2, 4);
      return '<div class="tr-bar"><span class="tr-bm">' + lab + '</span><span class="tr-bt"><i class="' + (v < 0 ? 'neg' : 'pos') + '" style="width:' + w.toFixed(1) + '%"></i></span><span class="tr-bv ' + cls(v) + '">' + pct(v) + '</span><span class="tr-bb ' + cls(m.balance_pct) + '">' + pct(m.balance_pct) + '</span></div>';
    }).join('');
  }

  function curve(pts) {
    pts = (pts || []).filter(function (p) { return p.eq > 0; });
    if (pts.length < 2) return '';
    var W = 640, Hh = 220, pl = 8, pr = 8, pt = 10, pb = 22;
    var ys = [];
    pts.forEach(function (p) { ys.push(p.eq, p.bal); });
    var mn = Math.min.apply(null, ys), mx = Math.max.apply(null, ys);
    if (mx === mn) mx = mn + 1;
    var X = function (i) { return pl + i * (W - pl - pr) / (pts.length - 1); };
    var Y = function (v) { return pt + (mx - v) * (Hh - pt - pb) / (mx - mn); };
    function path(k) { return pts.map(function (p, i) { return (i ? 'L' : 'M') + X(i).toFixed(1) + ' ' + Y(p[k]).toFixed(1); }).join(' '); }
    var area = path('eq') + ' L' + X(pts.length - 1).toFixed(1) + ' ' + (Hh - pb) + ' L' + X(0).toFixed(1) + ' ' + (Hh - pb) + ' Z';
    return '<svg viewBox="0 0 ' + W + ' ' + Hh + '" role="img" aria-label="Đường equity và balance theo ngày">' +
      '<path d="' + area + '" fill="rgba(240,185,11,.12)"/>' +
      '<path d="' + path('bal') + '" fill="none" stroke="#8b949e" stroke-width="1.6" stroke-dasharray="4 3"/>' +
      '<path d="' + path('eq') + '" fill="none" stroke="#f0b90b" stroke-width="2.2"/>' +
      '<text x="' + pl + '" y="' + (Hh - 6) + '" class="tr-ax">' + dmy(pts[0].d) + '</text>' +
      '<text x="' + (W - pr) + '" y="' + (Hh - 6) + '" text-anchor="end" class="tr-ax">' + dmy(pts[pts.length - 1].d) + '</text>' +
      '</svg>';
  }

  fetch('data/track-record.json?t=' + Date.now(), { cache: 'no-store' }).then(function (r) { if (!r.ok) throw new Error('HTTP ' + r.status); return r.json(); }).then(function (d) {
    var c = d.cpt || {}, m = d.myfxbook || null;
    set('tr-gain-mfx', m ? pct(m.gain_pct) : '–', 'tr-big ' + (m ? cls(m.gain_pct) : ''));
    set('tr-gain-cpt', pct(c.return_all_time_equity_pct), 'tr-big ' + cls(c.return_all_time_equity_pct));
    set('tr-dd-mfx', m ? fmt(m.drawdown_pct) + '%' : '–');
    set('tr-dd-cpt', fmt(c.max_drawdown_equity_pct) + '%');
    set('tr-abs', m ? pct(m.abs_gain_pct) : '–');
    set('tr-month', m ? pct(m.monthly_pct) : '–');
    set('tr-pf', m ? fmt(m.profit_factor) : '–');
    set('tr-sharpe', (m ? fmt(m.sharpe) : '–') + ' <small>/ CPT ' + fmt(c.sharpe_equity) + '</small>');
    set('tr-trades', fmt(c.closed_trades, 0));
    set('tr-win', fmt(c.win_rate_pct, 1) + '%');
    set('tr-avg', m ? fmt(m.avg_win_usc) + ' / ' + fmt(m.avg_loss_usc) : '–');
    set('tr-dep', m ? fmt(m.deposits_usc) + ' / ' + fmt(m.withdrawals_usc) : '–');
    set('tr-bal', fmt(c.balance_usc));
    set('tr-eq', fmt(c.equity_usc) + ' <small>(' + fmt(c.equity_vs_balance_pct) + '% balance)</small>');
    var fl = c.floating_usc;
    set('tr-open', (c.open_trades === undefined ? '–' : c.open_trades + ' lệnh') + ' · ' + (fl === undefined || fl === null ? '–' : fmt(fl) + ' USC'), fl < 0 ? 'd' : '');
    set('tr-start', dmy(c.registration) + (c.age_days ? ' <small>(' + c.age_days + ' ngày)</small>' : ''));
    set('tr-fee', c.performance_fee_pct === undefined || c.performance_fee_pct === null ? '–' : fmt(c.performance_fee_pct, 0) + '%');
    set('tr-bars', bars(c.monthly));
    set('tr-curve', curve(c.curve));
    var upd = 'Cập nhật lúc ' + (d.fetched_vn || '–') + ' (giờ VN) · CPT Ratings cập nhật ' + utcToVn(c.updated_utc);
    if (m) upd += ' · Myfxbook: số liệu lấy lúc ' + (m.fetched_vn || '–');
    set('tr-upd', upd);
    set('tr-upd2', upd);
  }).catch(function () {
    set('tr-upd', 'Chưa tải được số liệu. Anh/chị mở Myfxbook hoặc CPT Ratings để xem trực tiếp.');
  });
})();
