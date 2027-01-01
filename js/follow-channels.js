/* Hub H79 – vẽ các cửa kết nối từ data/follow-channels.json (follow.html: layer 2,3; fund.html: layer 2). */
(function () {
  'use strict';
  var box = document.getElementById('hub-doors');
  if (!box) return;
  function esc(s) { return String(s == null ? '' : s).replace(/[&<>"]/g, function (c) { return { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c]; }); }
  function badge(ch) {
    if (ch.main) return '<span style="display:inline-block;font-size:.74rem;font-weight:800;color:var(--up);background:rgba(22,199,132,.14);padding:3px 10px;border-radius:999px">● CỬA CHÍNH HIỆN TẠI</span>';
    if (ch.status === 'Đang hoạt động') return '<span style="display:inline-block;font-size:.72rem;font-weight:800;padding:2px 9px;border-radius:999px;border:1px solid var(--up);color:var(--up)">ĐANG HOẠT ĐỘNG</span>';
    if (ch.status === 'Đang chuẩn bị') return '<span class="hub-soon" style="border-color:var(--gold);color:var(--gold)">ĐANG CHUẨN BỊ</span>';
    return '<span class="hub-soon">SẮP CÓ</span>';
  }
  function card(ch) {
    var rows = (ch.rows || []).map(function (r) { return '<tr><th>' + esc(r[0]) + '</th><td>' + r[1] + '</td></tr>'; }).join('');
    if (ch.cent) rows += '<tr><th>Tài khoản cent</th><td>' + esc(ch.cent) + '</td></tr>';
    var links = (ch.links || []).map(function (l) { var ext = /^https?:/.test(l[1]); return '<a class="' + (l[2] || 's') + '" href="' + esc(l[1]) + '"' + (ext ? ' target="_blank" rel="noopener"' : '') + '>' + esc(l[0]) + '</a>'; }).join('');
    return '<article class="card hub-door' + (ch.main ? ' hub-main' : '') + '" id="ch-' + esc(ch.id) + '"><div>' + badge(ch) + '</div><h3>' + esc(ch.name) + '</h3>' +
      (ch.audience ? '<p class="muted" style="margin:0">' + esc(ch.audience) + '</p>' : '') +
      '<table class="hub-tbl"><tbody>' + rows + '</tbody></table>' + (links ? '<div class="hub-links">' + links + '</div>' : '') + '</article>';
  }
  var layers = (box.dataset.layers || '2,3').split(',').map(Number);
  fetch('data/follow-channels.json?t=' + Date.now(), { cache: 'no-store' }).then(function (r) { if (!r.ok) throw new Error('HTTP ' + r.status); return r.json(); }).then(function (d) {
    var list = (d.channels || []).filter(function (c) { return layers.indexOf(c.layer) >= 0; });
    if (box.dataset.only) { var only = box.dataset.only.split(','); list = list.filter(function (c) { return only.indexOf(c.id) >= 0; }); }
    box.innerHTML = list.map(card).join('');
  }).catch(function () { box.innerHTML = '<p class="muted">Chưa tải được danh sách. Xem trực tiếp trên <a href="tai-khoan-follow.html">trang Tài khoản Follow</a>.</p>'; });
})();
