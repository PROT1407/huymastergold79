/* Hub H79 – vẽ báo cáo tuần/tháng từ data/recaps/ (bao-cao.html). */
(function () {
  'use strict';
  var cache = {}, latest = [];
  function esc(s) { return String(s == null ? '' : s).replace(/[&<>"]/g, function (c) { return { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c]; }); }
  function num(x, n, sign) {
    if (x == null || isNaN(x)) return '—';
    var s = Number(x).toLocaleString('vi-VN', { minimumFractionDigits: n, maximumFractionDigits: n });
    if (sign && x > 0) s = '+' + s;
    return s.replace('-', '−');
  }
  function cls(x) { return x > 0 ? 'rc-up' : (x < 0 ? 'rc-dn' : ''); }
  function getJSON(u) { return fetch(u + '?t=' + Date.now(), { cache: 'no-store' }).then(function (r) { if (!r.ok) throw new Error('HTTP ' + r.status); return r.json(); }); }
  function rec(id) { if (!cache[id]) cache[id] = getJSON('data/recaps/' + id + '.json'); return cache[id]; }
  function card(el, r) {
    var ky = r.kind === 'weekly' ? 'Báo cáo tuần' : 'Báo cáo tháng';
    el.innerHTML = '<h2 style="margin-top:0">' + ky + (latest.indexOf(r.id) >= 0 ? ' mới nhất' : '') + ' <span class="muted" style="font-weight:600">· ' + esc(r.label) + '</span></h2>' +
      '<div class="rc-grid">' +
      '<div><small>Kết quả kỳ (equity)</small><b class="' + cls(r.gain_pct) + '">' + num(r.gain_pct, 2, true) + '%</b></div>' +
      '<div><small>DD cuối kỳ so với đỉnh</small><b>' + num(r.dd_end_pct, 2) + '%</b></div>' +
      '<div><small>DD sâu nhất trong kỳ</small><b>' + num(r.dd_period_max_pct, 2) + '%</b></div>' +
      '<div><small>DD lớn nhất từ đầu</small><b>' + num(r.max_dd_all_time_pct, 2) + '%</b></div>' +
      '<div><small>Lệnh đóng</small><b>' + num(r.trades, 0) + '</b></div>' +
      '<div><small>Tỷ lệ thắng</small><b>' + num(r.win_rate_pct, 1) + '%</b></div>' +
      '<div><small>Profit factor</small><b>' + num(r.profit_factor, 2) + '</b></div>' +
      '<div><small>Nạp / rút (USC)</small><b>' + num(r.deposits_usc, 0) + ' / ' + num(r.withdrawals_usc, 0) + '</b></div>' +
      '</div>' +
      '<p class="rc-cmt">' + esc(r.comment) + '</p>' +
      '<div class="hub-links"><a class="s" href="track-record.html">Xem hồ sơ giao dịch đầy đủ →</a></div>';
  }
  function rows(tbl, list, selId) {
    var tb = tbl.querySelector('tbody');
    tb.innerHTML = list.map(function (x) {
      return '<tr data-id="' + esc(x.id) + '"' + (x.id === selId ? ' class="rc-sel"' : '') + '><td><button type="button">' + esc(x.label) + '</button></td><td class="' + cls(x.gain_pct) + '">' + num(x.gain_pct, 2, true) + '%</td><td data-k="dd">…</td><td data-k="n">…</td><td data-k="w">…</td></tr>';
    }).join('');
    list.forEach(function (x) {
      rec(x.id).then(function (r) {
        var tr = tb.querySelector('tr[data-id="' + x.id + '"]'); if (!tr) return;
        tr.querySelector('[data-k=dd]').textContent = num(r.dd_end_pct, 2) + '%';
        tr.querySelector('[data-k=n]').textContent = num(r.trades, 0);
        tr.querySelector('[data-k=w]').textContent = num(r.win_rate_pct, 1) + '%';
      }).catch(function () {});
    });
    tb.addEventListener('click', function (e) {
      var tr = e.target.closest('tr[data-id]'); if (!tr) return;
      var id = tr.getAttribute('data-id');
      rec(id).then(function (r) {
        card(document.getElementById(r.kind === 'weekly' ? 'rc-week' : 'rc-month'), r);
        tb.querySelectorAll('tr').forEach(function (t) { t.classList.toggle('rc-sel', t === tr); });
        document.getElementById(r.kind === 'weekly' ? 'rc-week' : 'rc-month').scrollIntoView({ behavior: 'smooth', block: 'start' });
      });
    });
  }
  if (!document.getElementById('rc-week')) return;
  getJSON('data/recaps/index.json').then(function (ix) {
    var w = ix.weekly || [], m = ix.monthly || [];
    latest = [w[0], m[0]].filter(Boolean).map(function (x) { return x.id; });
    if (w.length) rec(w[0].id).then(function (r) { card(document.getElementById('rc-week'), r); });
    if (m.length) rec(m[0].id).then(function (r) { card(document.getElementById('rc-month'), r); });
    rows(document.getElementById('rc-weeks'), w, w.length ? w[0].id : '');
    rows(document.getElementById('rc-months'), m, m.length ? m[0].id : '');
    var u = document.getElementById('rc-upd'); if (u && ix.updated_vn) u.textContent = 'Cập nhật lần cuối: ' + ix.updated_vn + ' (giờ VN). Nguồn: CPT Ratings.';
  }).catch(function () {
    ['rc-week', 'rc-month'].forEach(function (id) { document.getElementById(id).innerHTML = '<p class="muted">Chưa tải được báo cáo.</p>'; });
  });
})();
