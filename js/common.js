/* HuymasterGold79 v2 – dùng chung: header, footer, giao diện sáng/tối, thanh giá, Zalo, dữ liệu */
(function () {
  'use strict';
  const H = window.HMG = {};
  H.ZALO = 'https://zalo.me/0919997283';
  H.ZALO_GROUP = 'https://zalo.me/g/1p7uh1dizyaremqavaae';
  H.YT = 'https://www.youtube.com/@HuyNguyen-zv3zk';
  H.TG = 'https://t.me/HTFXGROUP';
  H.YT_LIVE = 'https://www.youtube.com/@tradinglivexauusd4647';
  H.YT_LIVE_ID = 'UC3wvszVefYJJ5S5V9t1kUtA';
  H.EMAIL = 'h79gold.admin@gmail.com';
  H.LUONG = 37.5 / 31.1035; // 1,20565
  H.fmt = (n, d = 0) => (n == null || isNaN(n)) ? '—' : Number(n).toLocaleString(/^en/i.test(document.documentElement.lang) ? 'en-US' : 'vi-VN', { maximumFractionDigits: d, minimumFractionDigits: d });
  H.esc = t => String(t == null ? '' : t).replace(/[&<>"]/g, c => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c]));
  H.dateVN = s => { const [y, m, d] = s.split('-'); return `${d}/${m}/${y}`; };
  /* fetch có timeout (mạng di động/Safari có thể treo request vô hạn) */
  H.getJSON = (u, ms = 8000) => new Promise((ok, no) => {
    let done = false; const ac = typeof AbortController === 'function' ? new AbortController() : null;
    const t = setTimeout(() => { if (done) return; done = true; try { ac && ac.abort(); } catch (e) { } no(new Error(u + ' timeout')); }, ms);
    fetch(u, ac ? { cache: 'no-store', signal: ac.signal } : { cache: 'no-store' })
      .then(r => { if (!r.ok) throw new Error(u + ' ' + r.status); return r.json(); })
      .then(j => { if (!done) { done = true; clearTimeout(t); ok(j); } }, e => { if (!done) { done = true; clearTimeout(t); no(e); } });
  });
  /* gốc site (để đường dẫn data/ đúng cả ở en/ và bai/) */
  H.ROOT = (() => { const sc = document.currentScript || document.querySelector('script[src*="js/common.js"]'); return sc && sc.src ? sc.src.replace(/js\/common\.js.*$/, '') : ''; })();
  H.ls = { get(k) { try { return localStorage.getItem(k); } catch (e) { return null; } }, set(k, v) { try { localStorage.setItem(k, v); } catch (e) { } } };

  /* ---- giao diện ---- */
  const saved = H.ls.get('hmg_theme');
  H.theme = () => document.documentElement.dataset.theme === 'light' ? 'light' : 'dark';
  document.documentElement.dataset.theme = saved || 'dark';
  H.onTheme = [];

  /* ---- menu ---- */
  const page = document.body.dataset.page || 'home';
  const EN = H.EN = (document.documentElement.lang || '').toLowerCase().startsWith('en');
  /* ---- VI/EN: cặp trang tương ứng (giữ đồng bộ với thẻ hreflang) ---- */
  const LANG_PAIRS = H.LANG_PAIRS = { 'index.html': 'en/index.html', 'chien-luoc.html': 'en/h79-analysis.html', 've-toi.html': 'en/about.html',
    'tin-tuc.html': 'en/news.html', 'lich-kinh-te.html': 'en/economic-calendar.html', 'bieu-do.html': 'en/charts.html',
    'kien-thuc.html': 'en/learn.html', 'live.html': 'en/live.html', 'quy-forex.html': 'en/trading-fund.html', 'fxrebate.html': 'en/fxrebate.html', 'tai-khoan-follow.html': 'en/copy-trading.html',
    'lien-he.html': 'en/contact.html', 'bai/index.html': 'en/posts/index.html' };
  /* bài tĩnh: bai/<date>-nhan-dinh-vang-<phiên>[-hhmm].html <-> en/posts/<date>-gold-plan-<session>[-hhmm].html; tin vĩ mô <-> gold-macro-news (khớp scripts/build-seo.py) */
  const POST_SES = [['phien-au-my', 'london-ny-overlap'], ['phien-au', 'london-session'], ['phien-my', 'new-york-session'], ['phien-a', 'asian-session'], ['phien-dem', 'new-york-session'], ['tong-quan', 'outlook'], ['nhan-dinh-chung', 'daily-outlook'], ['cap-nhat-cau-truc', 'structure-update'], ['tong-ket-tuan', 'weekly-recap'], ['xa-luan', 'editorial']];
  const EN_ALIAS = { 'bai/2026-10-16-nhan-dinh-vang-phien-dem-2107.html': 'en/posts/2026-10-16-gold-plan-ny-morning-update.html', 'bai/2026-10-23-nhan-dinh-vang-nhan-dinh-chung-1130.html': 'en/posts/2026-10-23-gold-plan-daily-outlook-1130.html', 'bai/2026-11-08-tong-hop-tin-vang-tuan-qua.html': 'en/posts/2026-11-08-gold-week-news-recap.html', 'bai/2026-11-15-tong-hop-tin-vang-tuan-qua.html': 'en/posts/2026-11-15-gold-week-news-recap.html' };
  const postEN = f => { if (EN_ALIAS[f]) return EN_ALIAS[f]; let m = /^bai\/(\d{4}-\d\d-\d\d)-nhan-dinh-vang-(phien-[a-z-]+?|tong-quan|nhan-dinh-chung|cap-nhat-cau-truc|tong-ket-tuan|xa-luan)(-\d{4})?\.html$/.exec(f); if (m) { const s = POST_SES.find(x => x[0] === m[2]); return s ? `en/posts/${m[1]}-gold-plan-${s[1]}${m[3] || ''}.html` : null; }
    m = /^bai\/(\d{4}-\d\d-\d\d)-tin-vi-mo-anh-huong-gia-vang\.html$/.exec(f); return m ? `en/posts/${m[1]}-gold-macro-news.html` : null; };
  const postVI = f => { const al = Object.keys(EN_ALIAS).find(k => EN_ALIAS[k] === f); if (al) return al; let m = /^en\/posts\/(\d{4}-\d\d-\d\d)-gold-plan-([a-z-]+?)(-\d{4})?\.html$/.exec(f); if (m) { const s = POST_SES.find(x => x[1] === m[2]); return s ? `bai/${m[1]}-nhan-dinh-vang-${s[0]}${m[3] || ''}.html` : null; }
    m = /^en\/posts\/(\d{4}-\d\d-\d\d)-gold-macro-news\.html$/.exec(f); return m ? `bai/${m[1]}-tin-vi-mo-anh-huong-gia-vang.html` : null; };
  const curFile = (() => { const a = location.pathname.split('/').filter(Boolean); const f = /\.html$/.test(a[a.length - 1] || '') ? a.pop() : 'index.html'; const dir = a[a.length - 1]; return (EN ? (dir === 'posts' ? 'en/posts/' : 'en/') : (dir === 'bai' ? 'bai/' : '')) + f; })();
  /* bài tĩnh: ưu tiên thẻ hreflang do build-seo.py sinh (chỉ có khi bản dịch tồn tại) – bài chỉ VN không trỏ tới trang EN không có */
  const altHref = l => { const x = document.querySelector(`link[rel="alternate"][hreflang="${l}"]`); if (!x) return null; try { const u = new URL(x.href, location.href); return u.pathname.replace(/^\//, '').replace(/^huymastergold79\//, '') || 'index.html'; } catch (_) { return null; } };
  const isPost = /^(bai|en\/posts)\/(?!index\.html$)/.test(curFile);
  const langHref = isPost ? (altHref(EN ? 'vi' : 'en') || (EN ? 'bai/index.html' : 'en/posts/index.html')) : EN ? (Object.keys(LANG_PAIRS).find(k => LANG_PAIRS[k] === curFile) || postVI(curFile) || (curFile.startsWith('en/posts/') ? 'bai/index.html' : 'index.html'))
    : (LANG_PAIRS[curFile] || postEN(curFile) || (curFile.startsWith('bai/') ? 'en/posts/index.html' : 'en/index.html'));
  const langBtn = `<a class="icon-btn lang-btn" href="${langHref}" hreflang="${EN ? 'vi' : 'en'}" lang="${EN ? 'vi' : 'en'}" title="${EN ? 'Tiếng Việt' : 'English version'}" aria-label="${EN ? 'Chuyển sang tiếng Việt' : 'Switch to English'}" style="display:inline-flex;align-items:center;justify-content:center;text-decoration:none;font-weight:800;font-size:.8rem;flex:0 0 auto">${EN ? 'VI' : 'EN'}</a>`;
  const M_EN = [
    ['enhome', 'en/index.html', '🏠 Home'],
    ['strat', 'en/h79-analysis.html', '🎯 H79 Gold Plan'],
    ['market', 'en/news.html', '🌐 Markets', [
      ['en/news.html', 'Macro news & FedWatch', 'Fed, yields, dollar, geopolitics'],
      ['en/economic-calendar.html', 'US economic calendar', 'CPI, NFP, FOMC – times in ET']]],
    ['chart', 'en/charts.html', '📈 Charts'],
    ['live', 'en/live.html', '🔴 Live'],
    ['forex', 'en/trading-fund.html', '💱 Trading', [
      ['en/trading-fund.html', 'Trading fund model', 'Risk rules and roadmap'],
      ['en/fxrebate.html', 'FX Rebate', 'Exness and CPT Markets'],
      ['en/copy-trading.html', 'Copy trading', 'Follow the H79 account']]],
    ['learn', 'en/learn.html', '📚 Learn'],
    ['bai', 'en/posts/index.html', '📰 Archive'],
    ['vetoi', 'en/about.html', '🙋 About'],
    ['about', 'en/contact.html', '✉ Contact']
  ];
  const M = EN ? M_EN : [
    ['home', 'index.html', '🏠 Trang chủ'],
    ['gia', 'gia-vang.html', '💰 Giá vàng VN', [
      ['gia-vang.html#bang-gia', 'Bảng giá trong nước', 'SJC, PNJ, DOJI, Bảo Tín…'],
      ['gia-vang.html#vang-mieng', 'Vàng miếng 24K', 'Mua vào / bán ra theo lượng, chỉ'],
      ['gia-vang.html#vang-nhan', 'Vàng nhẫn 9999', 'Nhẫn trơn các thương hiệu'],
      ['gia-vang.html#quy-doi', 'Quy đổi giá thế giới', 'USD/oz → VND/lượng'],
      ['gia-vang.html#may-tinh', 'Máy tính vàng', 'Theo chỉ, lượng, gram, oz'],
      ['gia-vang.html#chenh-lech', 'Chênh lệch SJC – thế giới', 'Biểu đồ lịch sử'],
      ['gia-vang.html#so-tich-luy', 'Sổ tích lũy lãi/lỗ', 'Lưu trên trình duyệt của bạn'],
      ['gia-vang.html#bac', 'Bạc & Bitcoin', 'Giá thế giới quy đổi']], true],
    ['live', 'live.html', '🔴 Live'],
    ['chart', 'bieu-do.html', '📈 Biểu đồ'],
    ['strat', 'chien-luoc.html', '🎯 Chiến lược'],
    ['market', 'tin-tuc.html', '🌐 Thị trường', [
      ['tin-tuc.html', 'Tin tức vàng', 'Dòng tin TradingView'],
      ['lich-kinh-te.html', 'Lịch kinh tế', 'Fed, CPI, việc làm Mỹ…']]],
    ['forex', 'quy-forex.html', '💱 Forex', [
      ['quy-forex.html', 'Xây dựng quỹ Forex', 'Lộ trình vốn, quản trị rủi ro'],
      ['fxrebate.html', 'Hoàn phí', 'Exness và CPT Markets'],
      ['tai-khoan-follow.html', 'Tài khoản Follow', 'Copy/theo dõi tài khoản giao dịch']]],
    ['learn', 'kien-thuc.html', '📚 Kiến thức', [
      ['kien-thuc.html#mua-vang', 'Cách mua vàng vật chất', 'Cho người mới'],
      ['kien-thuc.html#sjc-nhan', 'Vàng miếng SJC hay nhẫn 9999?', 'So sánh ưu nhược'],
      ['kien-thuc.html#doc-bieu-do', 'Đọc biểu đồ cơ bản', 'Nến, hỗ trợ, MA, RSI'],
      ['kien-thuc.html#don-vi', 'Đơn vị & quy đổi', 'Lượng, chỉ, oz, gram'],
      ['kien-thuc.html#yeu-to', 'Yếu tố tác động giá vàng', 'USD, lãi suất, lạm phát']]],
    ['bai', 'bai/index.html', '📰 Bài viết'],
    ['vetoi', 've-toi.html', '🙋 Về tôi'],
    ['about', 'lien-he.html', '👤 Liên hệ']
  ];
  const menu = M.map(([k, href, label, sub, mega]) => `<li><a href="${href}" class="${k === page ? 'on' : ''}">${label}${sub ? ' ▾' : ''}</a>${sub ? `<div class="dd${mega ? ' mega' : ''}">${sub.map(s => `<a href="${s[0]}">${s[1]}<small>${s[2]}</small></a>`).join('')}</div>` : ''}</li>`).join('');

  const hdr = `
  <div class="pricebar" aria-label="${EN ? 'Gold prices' : 'Giá vàng'}"><div class="track" id="pb-track"><span>${EN ? 'Loading gold prices…' : 'Đang tải giá vàng…'}</span></div></div>
  <header class="hdr"><div class="wrap">
    <a class="brand" href="${EN ? 'en/index.html' : 'index.html'}"><img src="assets/favicon.svg" width="34" height="34" alt="">H79<b>gold</b></a>
    <ul class="menu" id="menu">${menu}</ul>
    <a href="${EN ? 'en/live.html' : 'live.html'}" id="live-badge" class="live-badge" hidden>● LIVE</a>
    ${langBtn}
    <button class="icon-btn" id="theme-btn" title="${EN ? 'Light/dark theme' : 'Đổi giao diện sáng/tối'}" aria-label="${EN ? 'Toggle theme' : 'Đổi giao diện'}">🌓</button>
    <button class="icon-btn burger" id="burger" aria-label="Menu">☰</button>
  </div></header>`;
  const ftrEN = `
  <footer><div class="wrap">
    <div class="cols">
      <div><a class="brand" href="en/index.html" style="display:flex"><img src="assets/favicon.svg" width="30" height="30" alt="">Huymaster<b>Gold79</b></a>
        <p class="muted small" style="margin-top:8px">Independent gold (XAU/USD) analysis by Ngọc Huy.</p>
        <div class="share"><a href="${H.YT}" target="_blank" rel="noopener">▶ YouTube</a><a class="tg-link" href="${H.TG}" target="_blank" rel="noopener">✈ Telegram</a><a href="mailto:${H.EMAIL}">✉ Email</a></div></div>
      <div><h4>Analysis</h4><a href="en/h79-analysis.html">H79 Gold Plan</a><a href="en/news.html">Macro news & FedWatch</a><a href="en/economic-calendar.html">Economic calendar</a><a href="en/charts.html">Charts</a><a href="en/live.html">Live room</a><a href="en/posts/index.html">Archive</a></div>
      <div><h4>More</h4><a href="en/trading-fund.html">Trading fund model</a><a href="en/fxrebate.html">FX Rebate</a><a href="en/copy-trading.html">Copy trading</a><a href="en/learn.html">Learn</a><a href="en/about.html">About</a><a href="en/contact.html">Contact</a><a href="index.html" hreflang="vi" lang="vi">Tiếng Việt</a></div>
    </div>
    <p class="disc">⚠ <b>Disclaimer:</b> All content is for information and education only and reflects personal opinion; it is <b>not investment advice</b>. Trading gold, forex and CFDs involves a high risk of loss. Past performance does not guarantee future results. Third-party data (TradingView, gold-api.com, Yahoo Finance) may be delayed or inaccurate.<br>© ${new Date().getFullYear()} HuymasterGold79</p>
  </div></footer>`;
  const ftr = EN ? ftrEN : `
  <footer><div class="wrap">
    <div class="cols">
      <div><a class="brand" href="index.html" style="display:flex"><img src="assets/favicon.svg" width="30" height="30" alt="">Huymaster<b>Gold79</b></a>
        <p class="muted small" style="margin-top:8px">Nhà phân tích vàng cá nhân. Chiến lược mỗi sáng cho người mua vàng vật chất tại Việt Nam.</p>
        <div class="share"><a href="${H.YT}" target="_blank" rel="noopener">▶ YouTube</a><a href="#" data-zalo>💬 Zalo</a><a class="za-link" href="${H.ZALO_GROUP}" target="_blank" rel="noopener">✈ Nhóm Zalo</a><a class="tg-link" href="${H.TG}" target="_blank" rel="noopener">✈ Telegram</a><a href="mailto:${H.EMAIL}">✉ Email</a></div>
        <p class="small" style="margin-top:8px">🔴 Kênh live: <a href="${H.YT_LIVE}" target="_blank" rel="noopener">TRADING LIVE XAUUSD</a></p></div>
      <div><h4>Giá vàng</h4><a href="gia-vang.html#bang-gia">Bảng giá trong nước</a><a href="gia-vang.html#quy-doi">Quy đổi thế giới</a><a href="gia-vang.html#may-tinh">Máy tính vàng</a><a href="gia-vang.html#chenh-lech">Chênh lệch SJC</a></div>
      <div><h4>Phân tích</h4><a href="live.html">🔴 Phòng Live</a><a href="chien-luoc.html">Chiến lược hôm nay</a><a href="bieu-do.html">Biểu đồ toàn màn hình</a><a href="lich-kinh-te.html">Lịch kinh tế</a><a href="tin-tuc.html">Tin tức</a><a href="quy-forex.html">Quỹ Forex</a><a href="fxrebate.html">Hoàn phí FX</a><a href="tai-khoan-follow.html">Tài khoản Follow</a></div>
      <div><h4>Thông tin</h4><a href="kien-thuc.html">Kiến thức</a><a href="ve-toi.html">Về tôi</a><a href="lien-he.html#lien-he">Liên hệ</a><a href="mailto:${H.EMAIL}">${H.EMAIL}</a></div>
    </div>
    <p class="disc">⚠ <b>Miễn trừ trách nhiệm:</b> Nội dung chỉ mang tính tham khảo, là quan điểm cá nhân, <b>không phải lời khuyên đầu tư</b>. Giá quy đổi là ước tính, chưa gồm thuế phí. Dữ liệu từ bên thứ ba (TradingView, gold-api.com, open.er-api.com, webgia.com, website các thương hiệu) có thể chậm hoặc sai lệch.<br>© ${new Date().getFullYear()} HuymasterGold79.com.vn</p>
  </div></footer>
  <button class="zfloat" data-zalo aria-label="Kết bạn Zalo">Zalo</button>
  <div id="zalo-modal" class="modal" hidden><div class="modal-box"><button class="x" aria-label="Đóng">×</button>
    <h3 style="color:var(--gold)">Kết bạn Zalo – Ngọc Huy</h3><img src="assets/zalo-qr.jpg?v=2" alt="Mã QR Zalo Ngọc Huy">
    <p class="muted small">Quét mã bằng Zalo để nhận chiến lược mỗi sáng<br>Zalo: <b>0919 997 283</b></p><a class="btn zalo" href="${H.ZALO}" target="_blank" rel="noopener">Mở Zalo</a></div></div>`;
  document.getElementById('site-header').outerHTML = hdr;
  document.getElementById('site-footer').outerHTML = ftr + (EN ? `<div id="zalo-modal" class="modal" hidden><div class="modal-box"><button class="x" aria-label="Close">×</button><h3 style="color:var(--gold)">Zalo – Ngọc Huy</h3><img src="assets/zalo-qr.jpg?v=2" alt="Zalo QR code"><a class="btn zalo" href="${H.ZALO}" target="_blank" rel="noopener">Open Zalo</a></div></div>` : '');

  document.getElementById('burger').onclick = () => document.body.classList.toggle('nav-open');
  document.getElementById('theme-btn').onclick = () => {
    const t = H.theme() === 'dark' ? 'light' : 'dark';
    document.documentElement.dataset.theme = t; H.ls.set('hmg_theme', t);
    H.onTheme.forEach(f => f(t));
  };
  const modal = document.getElementById('zalo-modal');
  document.addEventListener('click', e => {
    const z = e.target.closest('[data-zalo]');
    if (z) { e.preventDefault(); if (/Android|iPhone|iPad|Mobile/i.test(navigator.userAgent)) location.href = H.ZALO; else modal.hidden = false; }
    if (e.target === modal || e.target.closest('.modal .x')) modal.hidden = true;
  });
  document.addEventListener('keydown', e => { if (e.key === 'Escape') modal.hidden = true; });

  /* ---- chia sẻ bài (Facebook, Zalo, Telegram) + tham gia nhóm.
        VN: Chia sẻ Zalo giữ nguyên, thêm Vào nhóm Zalo cạnh Vào nhóm Telegram.
        EN: bỏ nút chia sẻ Zalo; chỉ Facebook, Telegram, Copy link và Join Telegram. ---- */
  H.shareHTML = (text) => {
    const u = encodeURIComponent(location.href.split('#')[0]), t = encodeURIComponent(text || document.title);
    const fb = EN ? 'Share on Facebook' : 'Chia sẻ Facebook';
    const za = EN ? '' : `<a target="_blank" rel="noopener" href="https://zalo.me/share?u=${u}">Chia sẻ Zalo</a>`;
    const tg = EN ? 'Share on Telegram' : 'Chia sẻ Telegram';
    const copy = EN ? 'Copy link' : 'Sao chép link';
    const done = EN ? 'Copied ✓' : 'Đã sao chép ✓';
    const join = EN
      ? `<a class="tg-link" target="_blank" rel="noopener" href="${H.TG}">✈ Join Telegram group</a>`
      : `<a class="za-link" target="_blank" rel="noopener" href="${H.ZALO_GROUP}">✈ Vào nhóm Zalo</a><a class="tg-link" target="_blank" rel="noopener" href="${H.TG}">✈ Vào nhóm Telegram</a>`;
    const qr = EN ? '' : `<figure class="za-qr"><a href="${H.ZALO_GROUP}" target="_blank" rel="noopener"><img src="assets/zalo-group-qr.jpg" alt="H79 gold · Nhóm Zalo. Quét mã QR này bằng Zalo để tham gia" width="280" height="427" loading="lazy"></a><figcaption>Quét mã QR này bằng Zalo để tham gia</figcaption></figure>`;
    return `<div class="share-block"><div class="share"><a target="_blank" rel="noopener" href="https://www.facebook.com/sharer/sharer.php?u=${u}">${fb}</a>${za}<a target="_blank" rel="noopener" href="https://t.me/share/url?url=${u}&amp;text=${t}">${tg}</a>${join}<button type="button" data-copy="${done}">${copy}</button></div>${qr}</div>`;
  };
  document.addEventListener('click', e => {
    const b = e.target.closest('[data-copy]'); if (!b) return;
    const done = b.getAttribute('data-copy');
    (navigator.clipboard ? navigator.clipboard.writeText(location.href) : Promise.reject()).then(() => { b.textContent = done; }).catch(() => prompt(EN ? 'Copy link:' : 'Sao chép link:', location.href));
  });
  document.querySelectorAll('[data-share]').forEach(el => { el.innerHTML = H.shareHTML(el.dataset.share); });
  document.querySelectorAll('article.seo-art').forEach(art => {
    if (art.querySelector('.share-block, [data-share]')) return;
    const hold = document.createElement('div'); hold.innerHTML = H.shareHTML(document.title);
    const block = hold.firstElementChild; if (!block) return;
    const nav = art.querySelector('.seo-nav');
    if (nav) nav.before(block); else art.appendChild(block);
  });

  /* ---- Nút chia sẻ gọn trên khung nhận định (BÁN/MUA). Cờ shareAnalysis; xem thử ?h79preview=1.
        Facebook/Zalo chỉ gắn URL trần. Điện thoại: thêm nút mở tờ chia sẻ của máy. ---- */
  H.absPostUrl = (path) => {
    const raw = String(path || '').trim();
    if (!raw) return '';
    if (/^https?:\/\//i.test(raw)) return raw.split('#')[0];
    const base = (H.ROOT && /^https?:\/\//i.test(H.ROOT)) ? H.ROOT : (location.origin + '/');
    try { return new URL(raw.replace(/^\//, ''), base).href; } catch (e) { return raw; }
  };
  H.analysisShareHTML = (path, text) => {
    const abs = H.absPostUrl(path);
    if (!abs) return '';
    const u = encodeURIComponent(abs), t = encodeURIComponent(String(text || '').trim());
    const L = EN
      ? { share: 'Share', fb: 'Facebook', tg: 'Telegram', copy: 'Copy link', done: 'Link copied' }
      : { share: 'Chia sẻ', fb: 'Facebook', za: 'Zalo', tg: 'Telegram', copy: 'Sao chép link', done: 'Đã chép link' };
    const za = EN ? '' : `<a class="h79share-za" target="_blank" rel="noopener" href="https://zalo.me/share?u=${u}">${L.za}</a>`;
    return `<div class="h79share" hidden data-feature="shareAnalysis" data-url="${H.esc(abs)}" data-text="${H.esc(String(text || '').trim())}" data-copied="${H.esc(L.done)}">`
      + `<button type="button" class="h79share-native" data-h79share="native" hidden aria-label="${H.esc(L.share)}">📤 ${L.share}</button>`
      + `<div class="h79share-apps">`
      + `<a class="h79share-fb" target="_blank" rel="noopener" href="https://www.facebook.com/sharer/sharer.php?u=${u}">${L.fb}</a>`
      + za
      + `<a class="h79share-tg" target="_blank" rel="noopener" href="https://t.me/share/url?url=${u}&amp;text=${t}">${L.tg}</a>`
      + `<button type="button" class="h79share-copy" data-h79share="copy">${L.copy}</button>`
      + `</div></div>`;
  };
  const shareToast = (msg) => {
    let el = document.getElementById('h79share-toast');
    if (!el) { el = document.createElement('div'); el.id = 'h79share-toast'; el.setAttribute('role', 'status'); document.body.appendChild(el); }
    el.textContent = msg;
    el.classList.add('on');
    clearTimeout(shareToast._t);
    shareToast._t = setTimeout(() => el.classList.remove('on'), 1800);
  };
  const copyText = (text) => {
    if (navigator.clipboard && navigator.clipboard.writeText) return navigator.clipboard.writeText(text);
    return new Promise((resolve, reject) => {
      const ta = document.createElement('textarea'); ta.value = text; ta.setAttribute('readonly', ''); ta.style.cssText = 'position:fixed;left:-9999px';
      document.body.appendChild(ta); ta.select();
      try { document.execCommand('copy') ? resolve() : reject(); } catch (e) { reject(e); }
      ta.remove();
    });
  };
  document.addEventListener('click', ev => {
    const btn = ev.target.closest('[data-h79share]'); if (!btn) return;
    const box = btn.closest('.h79share'); if (!box) return;
    const url = box.getAttribute('data-url') || '';
    const text = box.getAttribute('data-text') || '';
    if (btn.getAttribute('data-h79share') === 'native' && navigator.share) {
      navigator.share({ title: text || document.title, text: text, url: url }).catch(() => {});
      return;
    }
    if (btn.getAttribute('data-h79share') === 'copy' && url) {
      copyText(url).then(() => shareToast(box.getAttribute('data-copied') || (EN ? 'Link copied' : 'Đã chép link'))).catch(() => {});
    }
  });
  H.placeAnalysisShare = (root) => {
    (root || document).querySelectorAll('.h79s').forEach(box => {
      const next = box.nextElementSibling;
      if (next && next.classList && next.classList.contains('h79share')) return;
      if (box.parentElement && box.parentElement.querySelector(':scope > .h79share')) return;
      const canon = (document.querySelector('link[rel="canonical"]') || {}).href
        || (document.querySelector('meta[property="og:url"]') || {}).content
        || location.href.split('#')[0];
      const raw = (box.querySelector('.t') || {}).textContent || '';
      const text = raw.replace(/^\s*(Xu hướng|Bias)\s*:\s*/, '').replace(/^[🔺🔻↔️]\s*/, '').trim();
      const html = H.analysisShareHTML(canon, text);
      if (html) box.insertAdjacentHTML('afterend', html);
    });
    if (H.revealFeatures) H.revealFeatures();
  };

  /* ---- Công tắc mục (data/features.json): H.feature('khoá') -> Promise<boolean>.
     Xem thử riêng trên máy này: ?h79preview=1 (lưu localStorage), ?h79preview=0 xoá -> mọi mục đều bật. Không có cờ: chỉ mục true trong features.json.
     Phần tử có data-feature="khoá" (và hidden) tự hiện khi mục bật; data-feature-unless="khoá" thì ẩn khi mục bật.
     Trang không có phần tử đó thì không tải features.json. ---- */
  (() => {
    const K = 'h79_preview', qs = new URLSearchParams(location.search), pv = qs.get('h79preview');
    try {
      if (pv === '1') localStorage.setItem(K, '1'); else if (pv === '0') localStorage.removeItem(K);
      if (pv === '0' || pv === '1') { qs.delete('h79preview'); const q = qs.toString(); history.replaceState(null, '', location.pathname + (q ? '?' + q : '') + location.hash); }
    } catch (e) { }
    const local = () => { try { return localStorage.getItem(K) === '1'; } catch (e) { return false; } };
    let P = null;
    H.feature = key => local() ? Promise.resolve(true)
      : (P || (P = H.getJSON(H.ROOT + 'data/features.json').catch(() => ({})))).then(j => !!j && j[key] === true);
    /* Header chỉ hiện logo: chỉ xem thử ?h79preview=1.
       Đổi HEADER_H79GOLD_PUBLIC thành true để công khai. */
    const HEADER_H79GOLD_PUBLIC = true;
    if (HEADER_H79GOLD_PUBLIC || local()) {
      const brand = document.querySelector('header.hdr a.brand');
      if (brand) {
        for (const node of Array.from(brand.childNodes)) {
          if (!(node.nodeType === 1 && node.nodeName === 'IMG')) node.remove();
        }
        brand.setAttribute('aria-label', 'H79gold');
        brand.style.flexShrink = '0';
        const header = brand.closest('header.hdr');
        const lang = header.querySelector('.lang-btn');
        const theme = header.querySelector('#theme-btn');
        const actions = document.createElement('div');
        actions.className = 'hdr-actions';
        lang.before(actions);
        actions.append(lang, theme);
        header.classList.add('hdr-logo-only');
        const mobileStyle = document.createElement('style');
        mobileStyle.textContent = `
.hdr.hdr-logo-only .hdr-actions{display:contents}
@media(max-width:767px){
 .hdr.hdr-logo-only>.wrap{display:grid;grid-template-columns:minmax(0,1fr) 44px minmax(0,1fr);align-items:center;gap:6px}
 .hdr.hdr-logo-only .burger{grid-column:1;grid-row:1;justify-self:start}
 .hdr.hdr-logo-only .brand{grid-column:2;grid-row:1;justify-self:center;justify-content:center;margin:0;width:44px;height:44px}
 .hdr.hdr-logo-only .brand img{display:block;width:44px;height:44px;object-fit:contain}
 .hdr.hdr-logo-only .hdr-actions{display:flex;grid-column:3;grid-row:1;justify-self:end;align-items:center;gap:6px}
 .hdr.hdr-logo-only .icon-btn,.hdr.hdr-logo-only .lang-btn,.hdr.hdr-logo-only .burger{display:inline-flex;align-items:center;justify-content:center;flex:0 0 40px;width:40px;height:40px;padding:0;border-radius:12px;border:1px solid var(--line);background:var(--card);line-height:1}
 .hdr.hdr-logo-only .live-badge:not([hidden]){grid-column:1;grid-row:1;justify-self:start;margin-left:44px;padding:4px 5px;font-size:.65rem;white-space:nowrap}
}
`;
        document.head.appendChild(mobileStyle);
      }
    }
    const reveal = () => {
      document.querySelectorAll('[data-feature]').forEach(el => H.feature(el.dataset.feature).then(on => {
        if (on) {
          el.hidden = false;
          if (el.classList.contains('h79share') && navigator.share) {
            const n = el.querySelector('.h79share-native'); if (n) n.hidden = false;
          }
        }
      }));
      document.querySelectorAll('[data-feature-unless]').forEach(el => H.feature(el.dataset.featureUnless).then(on => {
        if (on) el.hidden = true;
      }));
    };
    H.revealFeatures = reveal;
    if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', reveal); else reveal();
    if ('MutationObserver' in window) {
      let t = 0;
      const mo = new MutationObserver(() => { clearTimeout(t); t = setTimeout(reveal, 30); });
      mo.observe(document.documentElement, { childList: true, subtree: true });
    }
  })();
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', () => H.placeAnalysisShare && H.placeAnalysisShare());
  else if (H.placeAnalysisShare) H.placeAnalysisShare();

  /* ---- Trình duyệt trong app (Facebook/Instagram/Zalo/Messenger): Myfxbook hay không tải được ở đây -> nhắc mở bằng trình duyệt ngoài. Lỗi gì cũng bỏ qua, trang vẫn chạy. ---- */
  try {
    if (/FBAN|FBAV|FB_IAB|Instagram|Zalo|Messenger/i.test(navigator.userAgent || '')) {
      document.addEventListener('click', ev => {
        try {
          const a = ev.target.closest && ev.target.closest('a[href*="myfxbook.com"]'); if (!a || document.getElementById('iab-hint')) return;
          ev.preventDefault();
          const b = document.createElement('div'); b.id = 'iab-hint';
          b.style.cssText = 'position:fixed;left:10px;right:10px;bottom:10px;z-index:99999;background:#161b22;color:#e6edf3;border:1px solid #f0b90b;border-radius:14px;padding:12px 14px;font:600 .88rem/1.4 sans-serif;box-shadow:0 8px 30px rgba(0,0,0,.5)';
          b.innerHTML = (EN ? 'Myfxbook may not load inside this app. Tap ⋯ (menu) → “Open in browser”, then tap the button again.' : 'Myfxbook thường không tải được trong app này. Bấm ⋯ (menu) → “Mở bằng trình duyệt”, rồi bấm lại nút.')
            + '<div style="display:flex;gap:8px;margin-top:10px"><a href="' + a.href + '" target="_blank" rel="noopener" style="flex:1;text-align:center;padding:8px;border-radius:10px;background:#f0b90b;color:#1a1405;text-decoration:none;font-weight:800">' + (EN ? 'Try anyway' : 'Vẫn thử mở') + '</a><button type="button" style="flex:0 0 auto;padding:8px 14px;border-radius:10px;border:1px solid #30363d;background:transparent;color:inherit;font-weight:700">' + (EN ? 'Close' : 'Đóng') + '</button></div>';
          b.querySelector('button').onclick = () => b.remove();
          document.body.appendChild(b);
        } catch (e) { }
      }, true);
    }
  } catch (e) { }

  /* ---- Hub hồ sơ giao dịch: 3 mục trong menu Forex, chỉ khi công tắc trackRecordHub bật (hoặc ?h79preview=1). Chỉ bản tiếng Việt. ---- */
  if (!EN) {
    const addHub = () => H.feature('trackRecordHub').then(on => {
      if (!on) return;
      const a = document.querySelector('#menu .dd a[href="tai-khoan-follow.html"]'); if (!a || !a.parentNode || document.querySelector('#menu .dd a[href="track-record.html"]')) return;
      [['risk-policy.html', 'Nguyên tắc rủi ro H79', 'Quy tắc quản trị rủi ro'], ['follow.html', 'Chọn cách theo dõi', 'Copy trên CPT, theo dõi & học'], ['track-record.html', 'Hồ sơ giao dịch H79', 'Số liệu tài khoản thật, tự kiểm chứng']].forEach(([h, t, d]) => {
        const n = document.createElement('a'); n.href = h; n.innerHTML = t + '<small>' + d + '</small>';
        a.parentNode.insertBefore(n, a.nextSibling);
      });
    });
    if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', addHub); else addHub();
  }

  /* ---- Mục menu "Bot Vàng H79": chỉ thêm khi công tắc botVang bật (hoặc ?h79preview=1). Chỉ bản tiếng Việt. ---- */
  if (!EN) {
    const addBot = () => H.feature('botVang').then(on => {
      if (!on) return;
      const a = document.querySelector('#menu .dd a[href="fxrebate.html"]'); if (!a || !a.parentNode) return;
      const n = document.createElement('a'); n.href = 'bot-vang.html'; n.innerHTML = 'Bot Vàng H79<small>Giới thiệu, cài đặt, hiệu suất</small>';
      a.parentNode.insertBefore(n, a.nextSibling);
    });
    if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', addBot); else addBot();
  }

  /* ---- TradingView widget theo giao diện ---- */
  H.tv = function (el, file, cfgFn) {
    const draw = () => {
      el.innerHTML = ''; el.className = (el.className.replace('tradingview-widget-container', '') + ' tradingview-widget-container').trim();
      const w = document.createElement('div'); w.className = 'tradingview-widget-container__widget'; w.style.height = '100%';
      const s = document.createElement('script'); s.async = true; s.src = 'https://s3.tradingview.com/external-embedding/' + file;
      s.innerHTML = JSON.stringify(cfgFn(H.theme())); el.append(w, s);
    };
    draw(); H.onTheme.push(draw); return draw;
  };
  H.lazy = (el, fn) => new IntersectionObserver((es, o) => { if (es.some(e => e.isIntersecting)) { o.disconnect(); fn(); } }, { rootMargin: '300px' }).observe(el);

  /* ---- dữ liệu giá (dùng chung, làm mới 60s) ---- */
  const BRANDS = [
    ['SJL1L10', 'SJC', 'mieng'], ['VIETTINMSJC', 'Viettin SJC', 'mieng'], ['DOHNL', 'DOJI Hà Nội', 'mieng'], ['DOHCML', 'DOJI TP.HCM', 'mieng'], ['PQHNVM', 'PNJ', 'mieng'], ['BTSJC', 'Bảo Tín SJC', 'mieng'], ['VNGSJC', 'VN Gold SJC', 'mieng'],
    ['SJ9999', 'SJC nhẫn 9999', 'nhan'], ['PQHN24NTT', 'PNJ nhẫn 24K', 'nhan'], ['DOJINHTV', 'DOJI Hưng Thịnh Vượng', 'nhan'], ['BT9999NTT', 'Bảo Tín nhẫn 9999', 'nhan']];
  H.data = { xau: null, xag: null, btc: null, fx: null, rows: [], vnSrc: '', time: null };
  H.subs = [];
  async function safe(p) { try { return await p; } catch (e) { console.warn(e.message || e); return null; } }
  const TK = 'hmg_ticker_v1';
  function computeDerived() {
    const D = H.data;
    D.world = D.xau && D.fx ? D.xau * D.fx * H.LUONG : null;
    const sjc = D.rows.find(r => r.name === 'SJC'); D.sjcSell = sjc ? sjc.sell : null;
    D.gap = D.world && D.sjcSell ? D.sjcSell - D.world : null;
  }
  function saveCache() {
    const D = H.data; H.ls.set(TK, JSON.stringify({ t: Date.now(), xau: D.xau, xag: D.xag, btc: D.btc, fx: D.fx, eur: D.eur, jpy: D.jpy, dxy: D.dxy, rows: D.live_rows ? D.rows : [], vnSrc: D.live_rows ? D.vnSrc : '' }));
  }
  function loadCache() { try { return JSON.parse(H.ls.get(TK) || 'null'); } catch (e) { return null; } }
  H.refresh = async function () {
    const D = H.data; let live = 0;
    const upd = () => { computeDerived(); D.stale = null; renderBar(); };
    const job = (u, f) => safe(H.getJSON(u)).then(j => { if (j) { try { if (f(j) !== false) { live++; upd(); } } catch (e) { console.warn(e); } } });
    await Promise.all([
      job('https://api.gold-api.com/price/XAU', g => { if (!g.price) return false; D.xau = g.price; }),
      job('https://api.gold-api.com/price/XAG', g => { if (!g.price) return false; D.xag = g.price; }),
      job('https://api.gold-api.com/price/BTC', g => { if (!g.price) return false; D.btc = g.price; }),
      job('https://open.er-api.com/v6/latest/USD', f => { if (!f.rates) return false; const R = f.rates; D.fx = R.VND;
        if (R.EUR && R.JPY && R.GBP && R.CAD && R.SEK && R.CHF) { D.eur = 1 / R.EUR; D.jpy = R.JPY; D.dxy = 50.14348112 * Math.pow(R.EUR, 0.576) * Math.pow(R.JPY, 0.136) * Math.pow(R.GBP, 0.119) * Math.pow(R.CAD, 0.091) * Math.pow(R.SEK, 0.042) * Math.pow(R.CHF, 0.036); } }),
      EN ? null : job(H.ROOT + 'data/vn-gold-daily.json', v => { if (!v.rows) return false; const m = {}; v.rows.forEach(r => m[r.code] = r);
        const rows = BRANDS.filter(k => m[k[0]] && m[k[0]].sell).map(k => ({ code: k[0], name: k[1], type: k[2], buy: m[k[0]].buy, sell: m[k[0]].sell, change_buy: m[k[0]].chg_buy, change_sell: m[k[0]].chg_sell }));
        if (!rows.length) return false; D.rows = rows; D.live_rows = true; D.rowsStale = null; D.fallback = null;
        D.vnSrc = 'webgia.com & web chính thức · ' + (v.updated_vn || ''); })]);
    if (!EN && !D.rows.length) { // dự phòng: giá nhập tay trong data/vn-prices.json (giá thật, có ghi thời điểm)
      const j = await safe(H.getJSON(H.ROOT + 'data/vn-prices.json'));
      if (j && j.prices) { D.rows = j.prices.map(r => ({ name: r.name, type: /nhẫn/i.test(r.name) ? 'nhan' : 'mieng', buy: r.buy, sell: r.sell, change_buy: 0, change_sell: 0 })); D.vnSrc = 'Nhập tay · ' + new Date(j.updated).toLocaleString('vi-VN'); D.fallback = j.updated; }
    }
    computeDerived();
    if (live) { D.time = new Date(); saveCache(); }
    else if (!D.time) { // không có nguồn trực tuyến nào: dùng giá đã lưu lần trước (ghi rõ thời điểm)
      const c = loadCache();
      if (c) { ['xau', 'xag', 'btc', 'fx', 'eur', 'jpy', 'dxy'].forEach(k => { if (D[k] == null && c[k] != null) D[k] = c[k]; }); if (!D.rows.length && c.rows && c.rows.length) { D.rows = c.rows; D.vnSrc = c.vnSrc; D.rowsStale = c.t; } D.stale = c.t; computeDerived(); }
    }
    if (D.world && D.sjcSell && D.live_rows && live) { // lưu lịch sử chênh lệch mỗi ngày trên trình duyệt
      try { const k = 'hmg_gap', h = JSON.parse(H.ls.get(k) || '{}'); h[D.time.toISOString().slice(0, 10)] = { world: Math.round(D.world), sjc: D.sjcSell }; H.ls.set(k, JSON.stringify(h)); } catch (e) { }
    }
    D.settled = true;
    renderBar(); H.subs.forEach(fn => { try { fn(D); } catch (e) { console.error(e); } });
  };
  H.sub = fn => { H.subs.push(fn); if (H.data.time) fn(H.data); };
  function chg(n) { if (!n) return ''; return `<small class="${n > 0 ? 'u' : 'd'}">${n > 0 ? '▲' : '▼'}${H.fmt(Math.abs(n) / 1000)}k</small>`; }
  function renderBar() {
    const D = H.data, items = [], tr = document.getElementById('pb-track'); if (!tr) return;
    const st = D.stale ? `<span class="pb-stale">${EN ? 'Last saved' : 'Giá lưu lúc'} ${new Date(D.stale).toLocaleString(EN ? 'en-US' : 'vi-VN', { hour: '2-digit', minute: '2-digit', day: '2-digit', month: '2-digit' })}</span>` : (!EN && D.rowsStale && !D.live_rows ? `<span class="pb-stale">Giá trong nước lưu lúc ${new Date(D.rowsStale).toLocaleString('vi-VN', { hour: '2-digit', minute: '2-digit', day: '2-digit', month: '2-digit' })}</span>` : !EN && D.fallback && !D.live_rows ? `<span class="pb-stale">${H.esc(D.vnSrc)}</span>` : '');
    if (st) items.push(st);
    if (EN) { // EN pages: international ticker only (no domestic VN gold brands)
      if (D.xau) items.push(`<span>XAU/USD ${H.fmt(D.xau, 2)}</span>`);
      if (D.xag) items.push(`<span>Silver (XAG/USD) ${H.fmt(D.xag, 2)}</span>`);
      if (D.dxy) items.push(`<span title="Computed from daily FX reference rates">DXY ~${H.fmt(D.dxy, 2)}</span>`);
      if (D.eur) items.push(`<span>EUR/USD ${H.fmt(D.eur, 4)}</span>`);
      if (D.jpy) items.push(`<span>USD/JPY ${H.fmt(D.jpy, 2)}</span>`);
      if (D.btc) items.push(`<span>BTC/USD ${H.fmt(D.btc)}</span>`);
      if (!items.length && !D.settled) return;
      const h = items.join('') || '<span>Prices temporarily unavailable – retrying…</span>';
      tr.innerHTML = h + h; return;
    }
    if (D.xau) items.push(`<span>🌍 XAU/USD ${H.fmt(D.xau, 1)}</span>`);
    if (D.world) items.push(`<span>Quy đổi ${H.fmt(D.world / 1e6, 2)} tr/lượng</span>`);
    D.rows.slice(0, 8).forEach(r => items.push(`<span>${H.esc(r.name)}: ${H.fmt(r.buy / 1e3)} – ${H.fmt(r.sell / 1e3)}${chg(r.change_sell)}</span>`));
    if (D.gap) items.push(`<span>Chênh SJC: +${H.fmt(D.gap / 1e6, 2)} tr</span>`);
    if (D.fx) items.push(`<span>USD/VND ${H.fmt(D.fx)}</span>`);
    if (!items.length && !D.settled) return;
    const html = items.join('') || '<span>Tạm thời chưa tải được giá – đang thử lại…</span>';
    tr.innerHTML = html + html;
  }
  /* ---- lịch live (giờ VN, GMT+7) ---- */
  H.liveNext = function (sessions, now = Date.now()) {
    const VN = 7 * 3600e3; let best = null;
    sessions.forEach(s => {
      const [hh, mm] = s.time.split(':').map(Number), vn = new Date(now + VN);
      for (let add = -1; add <= 7; add++) {
        const d = new Date(Date.UTC(vn.getUTCFullYear(), vn.getUTCMonth(), vn.getUTCDate() + add, hh, mm) - VN);
        if (new Date(d.getTime() + VN).getUTCDay() !== s.day) continue;
        const end = d.getTime() + (s.duration || 60) * 60e3;
        if (end > now && (!best || d < best.start)) best = { ...s, start: d, end: new Date(end), live: d.getTime() <= now };
      }
    });
    return best;
  };
  H.countdown = ms => { if (ms <= 0) return 'Đang live'; const s = Math.floor(ms / 1e3), d = Math.floor(s / 86400), h = Math.floor(s % 86400 / 3600), m = Math.floor(s % 3600 / 60), x = s % 60; return (d ? d + ' ngày ' : '') + String(h).padStart(2, '0') + ':' + String(m).padStart(2, '0') + ':' + String(x).padStart(2, '0'); };
  H.gcal = n => { const z = d => d.toISOString().replace(/[-:]|\.\d{3}/g, ''); return 'https://calendar.google.com/calendar/render?action=TEMPLATE&text=' + encodeURIComponent(n.title) + '&dates=' + z(n.start) + '/' + z(n.end) + '&details=' + encodeURIComponent((n.desc || '') + '\nXem tại: https://www.youtube.com/@tradinglivexauusd4647/live') + '&recur=' + encodeURIComponent('RRULE:FREQ=WEEKLY') + '&ctz=Asia/Ho_Chi_Minh'; };
  H.schedule = H.getJSON('data/live-schedule.json').catch(() => null);
  H.schedule.then(sc => { if (!sc) return; const tick = () => { const n = H.liveNext(sc.sessions); document.getElementById('live-badge').hidden = !(n && n.live); }; tick(); setInterval(tick, 30000); });
  { const c = loadCache(); if (c && Date.now() - c.t < 3 * 864e5) { // hiển thị ngay giá đã lưu trong lúc chờ API
      ['xau', 'xag', 'btc', 'fx', 'eur', 'jpy', 'dxy'].forEach(k => { if (c[k] != null) H.data[k] = c[k]; }); if (c.rows && c.rows.length) { H.data.rows = c.rows; H.data.vnSrc = c.vnSrc; H.data.rowsStale = c.t; } H.data.stale = c.t; computeDerived(); try { renderBar(); } catch (e) { } } }
  setTimeout(() => { if (!H.data.settled) { H.data.settled = true; try { renderBar(); } catch (e) { } } }, 12000); // không bao giờ kẹt ở "Đang tải"
  H.refresh().catch(e => { console.error(e); H.data.settled = true; renderBar(); }); setInterval(() => H.refresh().catch(console.error), 60000);
  /* banner tin đỏ + web push (tùy chọn) */
  H.V = '20261019x';
  ['js/news-alert.js', 'js/push.js'].forEach(f => { const x = document.createElement('script'); x.src = H.ROOT + f + '?v=' + H.V; x.defer = true; document.head.appendChild(x); });
})();
