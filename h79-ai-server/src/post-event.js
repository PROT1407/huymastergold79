'use strict';

// "Sau tin" mode for the macro board. The GitHub caller (scripts/h79_publish.py) sends
// post_event when a Fed/FOMC decision, a red US data release or a policy speech by a Fed
// official came out in the last hours. The writer then opens with a summary of what was
// released and drops expectations written before the release.

const KINDS = new Set(['fomc', 'data', 'speech']);
const MAX_AGE_MS = 18 * 60 * 60 * 1000;
const MONTHS = { jan: 1, feb: 2, mar: 3, apr: 4, may: 5, jun: 6, jul: 7, aug: 8, sep: 9, sept: 9, oct: 10, nov: 11, dec: 12 };

function cleanText(value, max) {
  return String(value || '').replace(/[\u0000-\u001f<>`]/g, ' ').replace(/\s+/g, ' ').trim().slice(0, max);
}

function cleanPostEvent(value, nowMs) {
  if (!value || typeof value !== 'object' || Array.isArray(value)) return null;
  const kind = String(value.kind || '');
  if (!KINDS.has(kind)) return null;
  const timeMs = Date.parse(String(value.time_utc || ''));
  if (Number.isNaN(timeMs)) return null;
  const now = typeof nowMs === 'number' ? nowMs : Date.now();
  if (timeMs > now + 5 * 60 * 1000 || now - timeMs > MAX_AGE_MS) return null;
  const titles = (Array.isArray(value.titles) ? value.titles : []).map((t) => cleanText(t, 140)).filter(Boolean).slice(0, 6);
  const out = {
    kind,
    timeUtc: new Date(timeMs).toISOString(),
    timeMs,
    timeVn: cleanText(value.time_vn, 40),
    timeEt: cleanText(value.time_et, 40),
    titles,
    sep: Boolean(value.sep),
  };
  const speaker = cleanText(value.speaker, 60);
  if (speaker) out.speaker = speaker;
  const url = String(value.url || '');
  if (/^https:\/\/www\.federalreserve\.gov\/newsevents\/speech\/[A-Za-z0-9-]+\.htm$/.test(url)) out.url = url;
  return out;
}

function postEventLines(event) {
  if (!event) return [];
  const when = `${event.timeVn || event.timeUtc} (giờ New York: ${event.timeEt || event.timeUtc})`;
  const lines = ['CHẾ ĐỘ SAU TIN: sự kiện dưới đây ĐÃ công bố. Không viết như đang chờ tin.'];
  if (event.kind === 'fomc') {
    lines.push(
      `Fed đã công bố quyết định FOMC lúc ${when}: ${event.titles.join('; ')}.`,
      'Tin thứ nhất (items[0], category Fed) tóm tắt nội dung đã công bố, bám sát bài nguồn, ưu tiên trang federalreserve.gov: quyết định lãi suất và biên độ mới, kết quả biểu quyết và ai phản đối nếu nguồn có, ý chính của tuyên bố,'
        + (event.sep ? ' dot plot (dự phóng lãi suất các năm tới, trung vị),' : '')
        + ' rồi thông điệp chính của họp báo Chủ tịch Fed nếu nguồn đã đưa.',
      'Các tin sau: vàng, USD, lợi suất phản ứng thế nào sau tin, chỉ dùng số trong nguồn.',
      'Nguồn chưa nêu phần nào (ví dụ họp báo chưa có bài) thì không viết phần đó, không đoán.',
    );
  } else if (event.kind === 'data') {
    lines.push(
      `Số liệu Mỹ đã công bố lúc ${when}: ${event.titles.join('; ')}.`,
      'Tin thứ nhất (items[0]) là bản tóm tắt sau tin, viết ngắn, giọng tự nhiên, ba phần:',
      '- title: tên số liệu + kỳ + con số chính, chỉ số chung và chỉ số lõi nếu có. Ví dụ: "CPI tháng 11: chỉ số chung giảm 0,1%, lạm phát lõi vẫn 2,9%".',
      '- summary: (1) số vừa công bố theo bài nguồn: số thực tế, so với dự báo và kỳ trước nếu nguồn có; chỉ số chung (headline) và chỉ số lõi ghi đúng nhãn, theo tháng/theo năm ghi rõ. (2) vì sao ra như vậy: thành phần nào kéo lên hoặc kéo xuống (năng lượng, xăng, thực phẩm, nhà ở, dịch vụ; với việc làm: ngành nào thêm/bớt việc, tỷ lệ thất nghiệp, lương giờ), chỉ khi nguồn nêu.',
      '- reason: (3) phản ứng sau tin: vàng, USD, lợi suất đi thế nào sau số liệu (chỉ số có trong nguồn), và điều đó nói gì về hướng lãi suất của Fed. Hai đến ba câu.',
      'Nguồn chưa nêu phần nào thì bỏ phần đó, không đoán. Số nào không chắc thì sửa theo nguồn hoặc bỏ câu đó.',
      'Các tin sau (nếu có): tin khác liên quan vàng, chỉ dùng số trong nguồn.',
    );
  } else {
    lines.push(
      `Quan chức Fed${event.speaker ? ` ${event.speaker}` : ''} vừa phát biểu lúc ${when}: ${event.titles.join('; ')}.${event.url ? ` Bài phát biểu: ${event.url}` : ''}`,
      'Tin thứ nhất (items[0], category Fed) tóm tắt quan chức đó nói gì về lãi suất, lạm phát, kinh tế, theo bài phát biểu hoặc bài báo đưa tin; nêu rõ tên và chức vụ nếu nguồn có.',
      'Sau đó viết phản ứng của vàng, USD, lợi suất nếu nguồn có. Không gán cho quan chức câu nào nguồn không có.',
    );
  }
  lines.push(
    'Bỏ hẳn các câu dự đoán, kỳ vọng, xác suất FedWatch, hay nhận định kỹ thuật viết TRƯỚC giờ công bố. Không viết "thị trường chờ", "trước thềm" về sự kiện này nữa.',
    'Giữ nguyên cấu trúc JSON và các quy tắc số liệu ở trên. Các trường _en ghi giờ New York (ET), không nhắc Việt Nam.',
  );
  return lines;
}

function nyOffsetMinutes(ms) {
  const parts = new Intl.DateTimeFormat('en-US', { timeZone: 'America/New_York', timeZoneName: 'shortOffset' }).formatToParts(new Date(ms));
  const name = (parts.find((p) => p.type === 'timeZoneName') || {}).value || 'GMT-5';
  const match = name.match(/GMT([+-]\d{1,2})(?::(\d{2}))?/);
  if (!match) return -300;
  const hours = Number(match[1]);
  return hours * 60 + (hours < 0 ? -1 : 1) * Number(match[2] || 0);
}

function stampMs(year, month, day, hour, minute, offsetMin) {
  return Date.UTC(year, month - 1, day, hour, minute) - offsetMin * 60 * 1000;
}

// Every clock stamp in a sentence, as epoch ms. Understands "09:03 EST 9/12",
// "9:03 AM ET Dec 9", "Dec 9, 9:03 AM ET" and "02:00 giờ VN 10/12".
function sentenceStamps(sentence, event) {
  const text = String(sentence || '');
  const year = new Date(event.timeMs).getUTCFullYear();
  const etOffset = nyOffsetMinutes(event.timeMs);
  const out = [];
  const to24 = (hour, ampm) => {
    let h = Number(hour);
    if (ampm && /pm/i.test(ampm) && h < 12) h += 12;
    if (ampm && /am/i.test(ampm) && h === 12) h = 0;
    return h;
  };
  for (const m of text.matchAll(/(\d{1,2}):(\d{2})\s*(AM|PM|a\.m\.|p\.m\.)?\s*(?:EST|EDT|ET)\b,?\s*(?:ngày\s*)?(\d{1,2})\/(\d{1,2})/gi)) {
    out.push(stampMs(year, Number(m[5]), Number(m[4]), to24(m[1], m[3]), Number(m[2]), etOffset));
  }
  for (const m of text.matchAll(/(\d{1,2}):(\d{2})\s*(AM|PM|a\.m\.|p\.m\.)?\s*(?:EST|EDT|ET)\b,?\s*(?:on\s+)?(?:[A-Z][a-z]+day,?\s*)?(Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sept?|Oct|Nov|Dec)[a-z]*\.?\s+(\d{1,2})/gi)) {
    out.push(stampMs(year, MONTHS[m[4].toLowerCase()], Number(m[5]), to24(m[1], m[3]), Number(m[2]), etOffset));
  }
  for (const m of text.matchAll(/(Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sept?|Oct|Nov|Dec)[a-z]*\.?\s+(\d{1,2}),?\s*(?:at\s+)?(\d{1,2}):(\d{2})\s*(AM|PM|a\.m\.|p\.m\.)?\s*(?:EST|EDT|ET)\b/gi)) {
    out.push(stampMs(year, MONTHS[m[1].toLowerCase()], Number(m[2]), to24(m[3], m[5]), Number(m[4]), etOffset));
  }
  for (const m of text.matchAll(/(\d{1,2}):(\d{2})\s*(?:giờ\s*VN|giờ Việt Nam|VN)\b,?\s*(?:ngày\s*)?(\d{1,2})\/(\d{1,2})/gi)) {
    out.push(stampMs(year, Number(m[4]), Number(m[3]), Number(m[1]), Number(m[2]), 420));
  }
  return out.filter((ms) => !Number.isNaN(ms));
}

const FEDWATCH_RE = /fed\s*watch|\bCME\b/i;
const EXPECT_RE = /fed\s*watch|\bCME\b|xác suất|kỳ vọng|dự kiến|dự báo|dự đoán|đặt cược|khả năng|expect|forecast|probabilit|odds|\bbet|pric(?:e|ed|ing) in|anticipat|predict/i;
const AWAIT_TOPIC = {
  fomc: "(?:Fed|FOMC|quyết định(?: lãi suất)?|cuộc họp|họp báo|decision|meeting|policy|rate decision|press conference)",
  data: "(?:số liệu|dữ liệu|báo cáo|CPI|PPI|NFP|bảng lương|lạm phát|data|report|release|CPI|inflation|jobs|payrolls?)",
  speech: "(?:bài phát biểu|phát biểu|speech|remarks|testimony)",
};

function awaitRe(kind) {
  const topic = AWAIT_TOPIC[kind] || AWAIT_TOPIC.fomc;
  return new RegExp([
    `trước thềm ${topic}`,
    `trước (?:khi )?(?:Fed công bố|${topic})`,
    `chờ (?:đợi )?(?:kết quả )?${topic}`,
    `ahead of (?:the |this week's |today's |Wednesday's |Thursday's |tonight's |Friday's )?(?:US |U\\.S\\. |key )?${topic}`,
    `await(?:s|ing|ed)? (?:the )?(?:US |U\\.S\\. |key )?${topic}`,
    `in the run-up to (?:the )?${topic}`,
    `before (?:the )?${topic}`,
  ].join('|'), 'i');
}

function preRelease(sentence, event, ctx) {
  const stamps = sentenceStamps(sentence, event);
  if (EXPECT_RE.test(sentence) && stamps.some((ms) => ms < event.timeMs)) return true;
  if (awaitRe(event.kind).test(sentence)) return true;
  if (FEDWATCH_RE.test(sentence) && /%/.test(sentence) && !ctx.freshFedwatch && !stamps.some((ms) => ms >= event.timeMs)) return true;
  return false;
}

// Data-release summary (kind=data, the admin-review draft for CPI, Nonfarm, PPI, PCE...):
// every sentence must be about that release, its components, or the market reaction to it.
// Side notes the regular macro board carries, such as SPDR Gold Trust holdings, are dropped
// from the first story (VI and EN). The regular scheduled board never sends post_event, so it
// keeps SPDR as before.
const SIDE_NOTE_RE = /\bSPDR\b|\bGLD\b|(?:quỹ)\s+(?:tín thác\s+)?(?:vàng\s+)?(?:lớn nhất thế giới\s+)?SPDR|gold[- ]backed etfs?|etf vàng|central banks? (?:gold )?(?:buying|purchases)|ngân hàng trung ương (?:mua|gom) vàng|bitcoin|crypto|tiền (?:số|điện tử)/i;

const TOPIC_GROUPS = [
  { title: /\bcpi\b|consumer price|giá tiêu dùng/i, words: /\bcpi\b|consumer price|giá tiêu dùng|\binflation|lạm phát|energy|năng lượng|gasoline|xăng|\bfood\b|thực phẩm|shelter|nhà ở|\brent|tiền thuê|services|dịch vụ|\bgoods\b|hàng hóa|core|lõi|cơ bản/i },
  { title: /\bppi\b|producer price|giá sản xuất/i, words: /\bppi\b|producer price|giá sản xuất|\binflation|lạm phát|energy|năng lượng|\bfood\b|thực phẩm|\bgoods\b|hàng hóa|services|dịch vụ|core|lõi|cơ bản/i },
  { title: /\bpce\b/i, words: /\bpce\b|personal (?:income|spending|consumption)|thu nhập cá nhân|chi tiêu|\binflation|lạm phát|core|lõi|cơ bản/i },
  { title: /nonfarm|non-farm|payroll|employment|unemployment|jobless|claims|wage|earnings|jolts|việc làm|thất nghiệp/i,
    words: /nonfarm|non-farm|payroll|bảng lương|việc làm|employment|unemploy|thất nghiệp|jobless|claims|trợ cấp|jolts|wage|lương|earnings|thu nhập|labor|labour|lao động|hiring|tuyển dụng|jobs?\b/i },
  { title: /\bgdp\b/i, words: /\bgdp\b|growth|tăng trưởng|kinh tế|economy/i },
  { title: /retail sales|bán lẻ/i, words: /retail|bán lẻ|tiêu dùng|consumer spending|chi tiêu/i },
  { title: /\bpmi\b|ism/i, words: /\bpmi\b|\bism\b|manufactur|sản xuất|services|dịch vụ/i },
];
const GENERAL_RELEASE_RE = /\bdata\b|dữ liệu|số liệu|báo cáo|\breport\b|release|công bố|bộ lao động|labor department|labour department|bureau|bea\b|census/i;
const REACTION_RE = /vàng|\bgold\b|\bxau\b|bạc|\bsilver\b|\busd\b|dollar|đô la|dxy|\byields?\b|lợi suất|treasur|trái phiếu|\bfed\b|federal reserve|cục dự trữ|lãi suất|interest rates?|rate (?:hike|cut)s?|tăng lãi suất|giảm lãi suất|thắt chặt|nới lỏng|hawkish|dovish|thị trường|markets?\b|nhà đầu tư|investors?|traders?/i;

function releaseWords(event) {
  const titles = (event && event.titles ? event.titles : []).join(' ; ');
  const res = TOPIC_GROUPS.filter((g) => g.title.test(titles)).map((g) => g.words);
  return res;
}

function onTopicData(sentence, event) {
  const text = String(sentence || '');
  if (SIDE_NOTE_RE.test(text)) return false;
  if (REACTION_RE.test(text) || GENERAL_RELEASE_RE.test(text)) return true;
  const groups = releaseWords(event);
  if (groups.some((re) => re.test(text))) return true;
  // Unknown release type: do not guess, keep the sentence.
  return groups.length === 0;
}

function dropOffTopicText(text, event) {
  const raw = String(text || '');
  if (!raw.trim()) return raw;
  const kept = raw.split(/\n+/).map((line) => splitSentences(line).filter((s) => onTopicData(s, event)).join(' ')).filter(Boolean).join('\n');
  return kept.trim();
}

function focusDataSummary(board, event) {
  if (!board || !event || event.kind !== 'data' || !Array.isArray(board.items) || !board.items[0]) return board;
  const first = { ...board.items[0] };
  for (const key of ['summary', 'reason', 'summary_en', 'reason_en']) {
    if (typeof first[key] !== 'string') continue;
    const cleaned = dropOffTopicText(first[key], event);
    // Never empty a field completely: if every sentence looked off-topic, leave it for the admin to judge.
    if (cleaned) first[key] = cleaned;
  }
  board.items = [first, ...board.items.slice(1)];
  return board;
}

function splitSentences(text) {
  return String(text || '').split(/(?<=[.!?])\s+(?=[A-ZÀ-Ỹ0-9"“(])/u).map((s) => s.trim()).filter(Boolean);
}

function dropFrom(text, event, ctx) {
  const raw = String(text || '');
  if (!raw.trim()) return raw;
  return raw.split(/\n+/).map((line) => splitSentences(line).filter((s) => !preRelease(s, event, ctx)).join(' ')).filter(Boolean).join('\n');
}

const ITEM_FIELDS = ['summary', 'reason', 'summary_en', 'reason_en'];

// Drop sentences written before the release (stamped earlier, "ahead of/chờ" phrasing,
// stale FedWatch). An item left without a summary is dropped. If nothing would remain,
// the board is left as it was so the normal gate decides.
function dropPreRelease(board, event, ctx = {}) {
  if (!board || !event || !Array.isArray(board.items)) return board;
  const items = [];
  for (const item of board.items) {
    const next = { ...item };
    for (const key of ITEM_FIELDS) if (typeof next[key] === 'string') next[key] = dropFrom(next[key], event, ctx);
    const title = String(next.title || '');
    if (awaitRe(event.kind).test(title)) continue;
    if (!String(next.summary || '').trim()) continue;
    if (typeof item.summary_en === 'string' && item.summary_en.trim() && !String(next.summary_en || '').trim()) next.summary_en = '';
    items.push(next);
  }
  if (!items.length) return board;
  board.items = items;
  for (const key of ['share_fb', 'share_zalo', 'share_lead']) {
    if (typeof board[key] === 'string' && board[key]) {
      const cleaned = dropFrom(board[key], event, ctx);
      if (cleaned.trim()) board[key] = cleaned;
    }
  }
  if (typeof board.fedwatch_note === 'string' && board.fedwatch_note) {
    const cleaned = dropFrom(board.fedwatch_note, event, ctx);
    board.fedwatch_note = cleaned.trim() ? cleaned : 'Chưa có xác suất FedWatch mới sau giờ công bố.';
  }
  return board;
}

// FedWatch lines published before the release describe the old expectation; keep only newer ones.
function freshFedwatch(fedwatch, event) {
  if (!fedwatch || !event) return fedwatch;
  const items = (fedwatch.items || []).filter((item) => {
    const ms = Date.parse(String(item.published || ''));
    return !Number.isNaN(ms) && /T\d{2}:\d{2}/.test(String(item.published || '')) && ms >= event.timeMs;
  });
  return {
    stated: items.length > 0,
    items,
    note: items.length ? '' : 'Chưa có xác suất FedWatch mới sau giờ công bố. Không dùng số FedWatch cũ trước tin, không điền phần trăm.',
  };
}

module.exports = { awaitRe, cleanPostEvent, dropPreRelease, focusDataSummary, freshFedwatch, onTopicData, postEventLines, sentenceStamps };
