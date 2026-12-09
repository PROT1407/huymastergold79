'use strict';

// Kiểm tra số liệu giữa bài Việt và bản dịch Anh.
// Giá/số liệu phải khớp y nguyên. Ngày (d/m kiểu Việt) khớp khi bản Anh viết kiểu Mỹ/quốc tế:
// "December 10", "Dec 10", "10 December", "12/10" (m/d).
// GIỜ: bài Việt luôn là giờ VN (UTC+7). Bản Anh dùng giờ New York (ET, tự tính DST), nên mọi giờ
// trong bài Việt được đổi sang ET (kèm ngày nếu bài ghi ngày đi liền) và bản Anh phải chứa đúng
// giờ ET đó: 02:00 10/12 giờ VN → "2:00 PM ET" ngày "December 9".

const MONTH_NAMES = [
  ['january', 'jan'], ['february', 'feb'], ['march', 'mar'], ['april', 'apr'], ['may'],
  ['june', 'jun'], ['july', 'jul'], ['august', 'aug'], ['september', 'sept', 'sep'],
  ['october', 'oct'], ['november', 'nov'], ['december', 'dec'],
];
const MONTH_INDEX = {};
MONTH_NAMES.forEach((names, i) => names.forEach((n) => { MONTH_INDEX[n] = i + 1; }));
// "may" viết thường dễ là động từ, chỉ nhận "May".
const MONTH_WORD = '(?:January|February|March|April|May|June|July|August|September|October|November|December|Jan|Feb|Mar|Apr|Jun|Jul|Aug|Sept|Sep|Oct|Nov|Dec)';
const DAY_NUM = '(\\d{1,2})(?:st|nd|rd|th)?(?!\\d)';

function normalizeNumber(raw) {
  if (/^\d{1,3}([.,]\d{3})+$/.test(raw)) return raw.replace(/[.,]/g, '');
  if (/^\d+[.,]\d{1,2}$/.test(raw)) return raw.replace(',', '.');
  return raw.replace(/[.,]/g, '');
}

// Mọi "số" như numberValues cũ, kèm vị trí trong chuỗi.
function numberSpans(text) {
  const out = [];
  const str = String(text || '');
  const re = /\d+(?:[.,]\d+)*/g;
  let m;
  while ((m = re.exec(str))) {
    out.push({ value: normalizeNumber(m[0]), start: m.index, end: m.index + m[0].length });
  }
  const slang = /\d+k\d+/ig;
  while ((m = slang.exec(str))) {
    out.push({ value: m[0].toLowerCase(), start: m.index, end: m.index + m[0].length });
  }
  return out;
}

function numberValues(text) {
  return numberSpans(text).map((x) => x.value);
}

function overlaps(aStart, aEnd, bStart, bEnd) {
  return aStart < bEnd && bStart < aEnd;
}

function validDay(d) { return d >= 1 && d <= 31; }
function validMonth(mo) { return mo >= 1 && mo <= 12; }

// Ngày kiểu Việt và giờ 24h trong bài Việt.
function viDateTimes(text) {
  const str = String(text || '');
  const found = [];
  const taken = [];
  const add = (start, end, item) => {
    if (taken.some(([s, e]) => overlaps(start, end, s, e))) return;
    taken.push([start, end]);
    found.push({ start, end, ...item });
  };
  const urlSpans = [];
  const urlRe = /https?:\/\/\S+/g;
  let m;
  while ((m = urlRe.exec(str))) urlSpans.push([m.index, m.index + m[0].length]);
  const inUrl = (s, e) => urlSpans.some(([a, b]) => overlaps(s, e, a, b));

  // tháng 8/2025 (tháng/năm)
  const monthYear = /(?<![\p{L}])tháng\s+(\d{1,2})\s*\/\s*(\d{4})(?!\d)/giu;
  while ((m = monthYear.exec(str))) {
    const mo = Number(m[1]);
    if (validMonth(mo)) add(m.index, m.index + m[0].length, { kind: 'month', month: mo, year: Number(m[2]) });
  }
  // ngày 10 tháng 12 (năm 2026)
  const words = /(?<![\p{L}])ngày\s+(\d{1,2})\s+tháng\s+(\d{1,2})(?:\s+năm\s+(\d{4}))?/giu;
  while ((m = words.exec(str))) {
    const d = Number(m[1]);
    const mo = Number(m[2]);
    if (validDay(d) && validMonth(mo)) add(m.index, m.index + m[0].length, { kind: 'date', day: d, month: mo, year: m[3] ? Number(m[3]) : null });
  }
  // d/m/yyyy
  const dmy = /(?<![\d/.,])(\d{1,2})\/(\d{1,2})\/(\d{4}|\d{2})(?![\d/])/g;
  while ((m = dmy.exec(str))) {
    const d = Number(m[1]);
    const mo = Number(m[2]);
    if (inUrl(m.index, m.index + m[0].length)) continue;
    if (validDay(d) && validMonth(mo)) add(m.index, m.index + m[0].length, { kind: 'date', day: d, month: mo, year: Number(m[3].length === 2 ? '20' + m[3] : m[3]) });
  }
  // d/m (không phải tháng/năm 4 chữ số)
  const dm = /(?<![\d/.,])(\d{1,2})\/(\d{1,2})(?![\d/])/g;
  while ((m = dm.exec(str))) {
    const d = Number(m[1]);
    const mo = Number(m[2]);
    if (inUrl(m.index, m.index + m[0].length)) continue;
    if (validDay(d) && validMonth(mo)) add(m.index, m.index + m[0].length, { kind: 'date', day: d, month: mo, year: null });
  }
  // tháng 12
  const monthOnly = /(?<![\p{L}])tháng\s+(\d{1,2})(?![\d/])/giu;
  while ((m = monthOnly.exec(str))) {
    const mo = Number(m[1]);
    if (validMonth(mo)) add(m.index, m.index + m[0].length, { kind: 'month', month: mo, year: null });
  }
  // 20h30, 20h, 20g30
  // Chỉ "h"/"g" viết thường (khung nến "1H", "4H" không phải giờ) và không phải khoảng thời gian ("3h sau").
  const hTime = /(?<![\d.,:k\p{L}])(\d{1,2})\s*[hg]\s*(\d{2})?(?![\d\p{L}])(?!\s*(?:sau|qua|trước|nữa|liền|liên tục)(?!\p{L}))/gu;
  while ((m = hTime.exec(str))) {
    const h = Number(m[1]);
    const mi = m[2] !== undefined ? Number(m[2]) : null;
    if (h <= 23 && (mi === null || mi <= 59)) add(m.index, m.index + m[0].length, { kind: 'time', hour: h, minute: mi });
  }
  // 20 giờ 30, 20 giờ
  // "5 giờ sau", "trong 2 giờ qua", "khoảng 5 giờ" là khoảng thời gian, không phải giờ đồng hồ.
  const gio = /(?<![\d.,:])(?<!(?:khoảng|trong|suốt|sau|hơn|gần|tầm|chừng|mất)\s{1,3})(\d{1,2})\s*giờ(?:\s*(\d{1,2})(?:\s*phút)?)?(?!\d)(?!\s*(?:sau|qua|trước|nữa|liền|liên tục|đồng hồ|là)(?!\p{L}))/giu;
  while ((m = gio.exec(str))) {
    const h = Number(m[1]);
    const mi = m[2] !== undefined ? Number(m[2]) : null;
    if (h <= 23 && (mi === null || mi <= 59)) add(m.index, m.index + m[0].length, { kind: 'time', hour: h, minute: mi });
  }
  // 20:30 (không kèm AM/PM thì hiểu là 24h)
  const colon = /(?<![\d.,:])(\d{1,2}):(\d{2})(?!\d)(?!\s*[ap]\.?\s*m)/gi;
  while ((m = colon.exec(str))) {
    const h = Number(m[1]);
    const mi = Number(m[2]);
    if (h <= 23 && mi <= 59) add(m.index, m.index + m[0].length, { kind: 'time', hour: h, minute: mi });
  }
  return found.sort((a, b) => a.start - b.start);
}


// ---------- Đổi giờ VN -> ET (America/New_York, có DST) ----------
const MONTH_FULL = ['January', 'February', 'March', 'April', 'May', 'June', 'July', 'August', 'September', 'October', 'November', 'December'];
const ET_FMT = new Intl.DateTimeFormat('en-US', { timeZone: 'America/New_York', hourCycle: 'h23', year: 'numeric', month: 'numeric', day: 'numeric', hour: 'numeric', minute: 'numeric' });
const ET_TAIL = /^\s*(?:ET|EST|EDT|GMT|UTC|CET|CEST)(?![\p{L}])/iu;
const MOD_AFTER = /^\s*(rạng\s+sáng|sáng|trưa|chiều|tối|đêm)(?![\p{L}])(?!\s*(?:nay|qua|mai|hôm)(?![\p{L}]))/iu;
const MOD_BEFORE = /(?<![\p{L}])(rạng\s+sáng|sáng|trưa|chiều|tối|đêm)\s*$/iu;
const VN_TAG = /^\s*[,(]?\s*(?:theo\s+)?(?:giờ\s*(?:VN|Việt\s*Nam)|(?:VN|Vietnam)\s*time)\s*\)?/iu;
const DATE_LEAD = /(?<![\p{L}])(?:ngày|vào\s+ngày|vào|lúc)\s+$/iu;
const GAP_AFTER = /^[\s,:–—\-(]*(?:(?:lúc|vào|ngày|rạng\s+sáng|sáng|trưa|chiều|tối|đêm)\s*)*(?:thứ\s*(?:\d|hai|ba|tư|năm|sáu|bảy)\s*|chủ\s*nhật\s*)?[\s,:–—\-(]*$/iu;

function parseRef(ref) {
  const m = /^(\d{4})-(\d{2})-(\d{2})/.exec(String(ref || ''));
  if (m) return { year: Number(m[1]), month: Number(m[2]), day: Number(m[3]) };
  const n = new Date();
  return { year: n.getUTCFullYear(), month: n.getUTCMonth() + 1, day: n.getUTCDate() };
}

function applyDayPart(h, mod) {
  const w = String(mod || '').toLowerCase().replace(/\s+/g, ' ');
  if (!w) return h;
  if ((w === 'chiều' || w === 'tối') && h < 12) return h + 12;
  if (w === 'trưa' && h >= 1 && h <= 4) return h + 12;
  if (w === 'đêm') { if (h === 12) return 0; if (h >= 6 && h < 12) return h + 12; }
  if ((w === 'sáng' || w === 'rạng sáng') && h === 12) return 0;
  return h;
}

function vnToEt(year, month, day, hour, minute) {
  const t = new Date(Date.UTC(year, month - 1, day, hour - 7, minute));
  const p = Object.fromEntries(ET_FMT.formatToParts(t).filter((x) => x.type !== 'literal').map((x) => [x.type, Number(x.value)]));
  return { year: p.year, month: p.month, day: p.day, hour: p.hour % 24, minute: p.minute };
}

function etLabel(et, withDate) {
  const h12 = et.hour % 12 || 12;
  const ap = et.hour < 12 ? 'AM' : 'PM';
  return `${h12}:${String(et.minute).padStart(2, '0')} ${ap} ET` + (withDate ? ` on ${MONTH_FULL[et.month - 1]} ${et.day}` : '');
}

// Thay mỗi giờ VN (kèm ngày đi liền, "giờ VN") bằng dấu ⟦giờ ET⟧. Trả về văn bản có dấu, văn bản đã bỏ mốc, và danh sách mốc ET cần có.
function convertVnToEt(text, ref) {
  const lines = String(text || '').split('\n').map((ln) => convertVnLine(ln, ref));
  return { text: lines.map((x) => x.text).join('\n'), stripped: lines.map((x) => x.stripped).join('\n'), expected: [].concat(...lines.map((x) => x.expected)) };
}


// "4h", "1h" có thể là khung nến. Chỉ coi là giờ đồng hồ khi có phút (20h30) hoặc ngữ cảnh giờ (lúc, sáng/chiều/tối/đêm, giờ VN, ngày đi liền).
const TF_BEFORE = /(?<![\p{L}])(?:nến|khung|biểu\s*đồ|chart|timeframe|H)\s*(?:\d+\s*[hg]\s*[,/&–—-]?\s*)*$/iu;
const TF_AFTER = /^\s*(?:nến|khung|timeframe|candle)(?![\p{L}])/iu;
const CTX_BEFORE = /(?<![\p{L}])(?:lúc|vào|từ|đến|tới|sau|trước|rạng\s+sáng|sáng|trưa|chiều|tối|đêm|giờ\s*(?:VN|Việt\s*Nam))\s*[\s,:–—-]*$/iu;
const CTX_AFTER = /^\s*(?:rạng\s+sáng|sáng|trưa|chiều|tối|đêm)(?![\p{L}])|^\s*[,(]?\s*(?:giờ\s*(?:VN|Việt\s*Nam)|(?:VN|Vietnam)\s*time)/iu;
const DATE_BEFORE = /(?<![\d\/.,])\d{1,2}\/\d{1,2}(?:\/\d{2,4})?\s*[\s,:–—-]*(?:lúc\s*)?$/;

function isTimeframeLabel(str, t, dates) {
  const raw = str.slice(t.start, t.end);
  if (!/^\s*\d{1,2}\s*[hg]\s*$/i.test(raw)) return false; // có phút -> giờ đồng hồ
  const before = str.slice(Math.max(0, t.start - 30), t.start);
  const after = str.slice(t.end, t.end + 20);
  if (TF_BEFORE.test(before) || TF_AFTER.test(after)) return true;
  if (CTX_BEFORE.test(before) || CTX_AFTER.test(after) || DATE_BEFORE.test(before)) return false;
  for (const d of dates) {
    if ((d.start >= t.end && d.start - t.end <= 20) || (d.end <= t.start && t.start - d.end <= 20)) return false;
  }
  return true; // "4h" đứng một mình, không có ngữ cảnh giờ
}

function convertVnLine(text, ref) {
  const str = String(text || '');
  const r = parseRef(ref);
  const items = viDateTimes(str);
  const urls = [];
  const ure = /https?:\/\/\S+/g;
  let um;
  while ((um = ure.exec(str))) urls.push([um.index, um.index + um[0].length]);
  const dates = items.filter((x) => x.kind === 'date');
  const usedDates = new Set();
  const edits = [];
  const expected = [];
  let lastEnd = 0;
  for (const t of items.filter((x) => x.kind === 'time')) {
    if (urls.some(([a, b]) => overlaps(t.start, t.end, a, b))) continue;
    if (ET_TAIL.test(str.slice(t.end))) continue;
    if (isTimeframeLabel(str, t, dates)) continue;
    let start = t.start;
    let end = t.end;
    let mod = null;
    let m = MOD_AFTER.exec(str.slice(end));
    if (m) { mod = m[1]; end += m[0].length; } else {
      const b = MOD_BEFORE.exec(str.slice(0, start));
      if (b && start - b[0].length >= lastEnd) { mod = b[1]; start -= b[0].length; }
    }
    const hour = applyDayPart(t.hour, mod);
    const minute = t.minute == null ? 0 : t.minute;
    m = VN_TAG.exec(str.slice(end));
    if (m) end += m[0].length;
    let date = null;
    for (const d of dates) {
      if (usedDates.has(d)) continue;
      if (d.start >= end && d.start - end <= 20 && GAP_AFTER.test(str.slice(end, d.start))) {
        const open = str.slice(end, d.start).includes('(');
        date = d; end = d.end;
        if (open && str[end] === ')') end += 1;
        const tg = VN_TAG.exec(str.slice(end));
        if (tg) end += tg[0].length;
        break;
      }
    }
    if (!date) {
      for (const d of dates) {
        if (usedDates.has(d)) continue;
        if (d.end <= start && start - d.end <= 20 && d.start >= lastEnd && GAP_AFTER.test(str.slice(d.end, start))) {
          date = d; start = d.start;
          const lead = DATE_LEAD.exec(str.slice(lastEnd, start));
          if (lead) start -= lead[0].length;
          break;
        }
      }
    }
    if (start < lastEnd) continue;
    let y = r.year;
    let mo = r.month;
    let dd = r.day;
    if (date) {
      mo = date.month; dd = date.day;
      y = date.year != null ? date.year : (mo < r.month - 6 ? r.year + 1 : mo > r.month + 6 ? r.year - 1 : r.year);
      usedDates.add(date);
    }
    const et = vnToEt(y, mo, dd, hour, minute);
    const label = etLabel(et, !!date);
    edits.push({ start, end, label });
    expected.push({ hour: et.hour, minute: et.minute, month: date ? et.month : null, day: date ? et.day : null, label });
    lastEnd = end;
  }
  let marked = '';
  let stripped = '';
  let pos = 0;
  for (const e of edits) {
    marked += str.slice(pos, e.start) + '⟦' + e.label + '⟧';
    stripped += str.slice(pos, e.start) + ' ';
    pos = e.end;
  }
  marked += str.slice(pos);
  stripped += str.slice(pos);
  return { text: marked, stripped, expected };
}

function hour12to24(h, ampm) {
  const pm = /^p/i.test(ampm);
  if (h < 1 || h > 12) return null;
  if (pm) return h === 12 ? 12 : h + 12;
  return h === 12 ? 0 : h;
}

// Ngày/giờ kiểu Mỹ trong bản Anh.
function enDateTimes(text) {
  const str = String(text || '');
  const out = [];
  let m;
  // December 10, Dec. 10th, December 10, 2026
  const md = new RegExp('\\b(' + MONTH_WORD + ')\\.?\\s+' + DAY_NUM + '(?:,?\\s+(\\d{4})\\b)?', 'g');
  while ((m = md.exec(str))) {
    const mo = MONTH_INDEX[m[1].toLowerCase()];
    const d = Number(m[2]);
    if (validDay(d)) out.push({ kind: 'date', day: d, month: mo, year: m[3] ? Number(m[3]) : null });
  }
  // 10 December, 10th of Dec
  const dm = new RegExp('(?<![\\d.,/])' + DAY_NUM + '\\s+(?:of\\s+)?(' + MONTH_WORD + ')\\b\\.?(?:,?\\s+(\\d{4})\\b)?', 'g');
  while ((m = dm.exec(str))) {
    const d = Number(m[1]);
    const mo = MONTH_INDEX[m[2].toLowerCase()];
    if (validDay(d)) out.push({ kind: 'date', day: d, month: mo, year: m[3] ? Number(m[3]) : null });
  }
  // December, Dec 2026 (chỉ tháng)
  const mo = new RegExp('\\b(' + MONTH_WORD + ')\\b\\.?(?:\\s+(\\d{4})\\b)?', 'g');
  while ((m = mo.exec(str))) {
    out.push({ kind: 'month', month: MONTH_INDEX[m[1].toLowerCase()], year: m[2] ? Number(m[2]) : null });
  }
  // 12/10, 12/10/2026 theo kiểu Mỹ m/d
  const us = /(?<![\d/.,])(\d{1,2})\/(\d{1,2})(?:\/(\d{4}|\d{2}))?(?![\d/])/g;
  while ((m = us.exec(str))) {
    const month = Number(m[1]);
    const d = Number(m[2]);
    if (validMonth(month) && validDay(d)) out.push({ kind: 'date', day: d, month, year: m[3] ? Number(m[3].length === 2 ? '20' + m[3] : m[3]) : null });
  }
  // Giờ có AM/PM: "8:30 PM", "8:30pm", "8 PM", "8 p.m.", khoảng "3:00–4:00 PM" (cả hai vế cùng buổi).
  const AMPM = '([ap])\\.?\\s*m\\.?(?![a-z])';
  const range = new RegExp('(?<![\\d.,:])(\\d{1,2})(?::(\\d{2}))?\\s*(?:[–—-]|to|and)\\s*(\\d{1,2})(?::(\\d{2}))?\\s*' + AMPM, 'gi');
  const spans = [];
  while ((m = range.exec(str))) {
    spans.push([m.index, m.index + m[0].length]);
    for (const [hh, mm] of [[m[1], m[2]], [m[3], m[4]]]) {
      const h = hour12to24(Number(hh), m[5]);
      const mi = mm !== undefined ? Number(mm) : null;
      if (h !== null && (mi === null || mi <= 59)) out.push({ kind: 'time', hour: h, minute: mi, ampm: true });
    }
  }
  const inRange = (i) => spans.some(([a, b]) => i >= a && i < b);
  const ampm = new RegExp('(?<![\\d.,:])(\\d{1,2})(?:[:.](\\d{2}))?\\s*' + AMPM, 'gi');
  const ampmSpans = spans.slice();
  while ((m = ampm.exec(str))) {
    if (inRange(m.index)) continue;
    ampmSpans.push([m.index, m.index + m[0].length]);
    const h = hour12to24(Number(m[1]), m[3]);
    const mi = m[2] !== undefined ? Number(m[2]) : null;
    if (h !== null && (mi === null || mi <= 59)) out.push({ kind: 'time', hour: h, minute: mi, ampm: true });
  }
  // 20:30, 20h30 (24h). Bỏ qua nếu đã đọc kèm AM/PM ("8:30 PM" không phải 8:30 sáng).
  const h24 = /(?<![\d.,:])(\d{1,2})[:h](\d{2})(?!\d)/g;
  while ((m = h24.exec(str))) {
    if (ampmSpans.some(([a, b]) => m.index >= a && m.index < b)) continue;
    const h = Number(m[1]);
    const mi = Number(m[2]);
    if (h <= 23 && mi <= 59) out.push({ kind: 'time', hour: h, minute: mi });
  }
  return out;
}

function sameYear(src, dst) {
  return src.year == null || dst.year == null || src.year === dst.year;
}

// Giá trị số (chuỗi) nào của một mốc ngày/giờ Việt được bản Anh diễn đạt lại.
function coveredBy(viItem, enItems) {
  const covered = new Set();
  const monthNamed = (mo) => enItems.some((e) => (e.kind === 'month' || e.kind === 'date') && e.month === mo);
  if (viItem.kind === 'date') {
    const sameDate = enItems.some((e) => e.kind === 'date' && e.day === viItem.day && e.month === viItem.month && sameYear(viItem, e));
    // Ngày chỉ được bỏ qua khi bản Anh ghi đúng ngày đó cùng tháng (tên tháng).
    if (sameDate) covered.add('day');
    // Tháng được bỏ qua khi bản Anh có tên tháng đó (kể cả trong khoảng "November 9–13").
    if (sameDate || monthNamed(viItem.month)) covered.add('month');
  } else if (viItem.kind === 'month') {
    if (monthNamed(viItem.month)) covered.add('month');
  } else if (viItem.kind === 'time') {
    const same = enItems.filter((e) => e.kind === 'time' && e.hour === viItem.hour);
    if (viItem.minute === null) {
      if (same.length) covered.add('hour');
    } else {
      if (same.some((e) => e.minute === viItem.minute)) { covered.add('hour'); covered.add('minute'); }
      else if (viItem.minute === 0 && same.some((e) => e.minute === null)) { covered.add('hour'); covered.add('minute'); }
    }
  }
  return covered;
}

function componentRole(viItem, span) {
  // Xác định con số này là ngày, tháng, năm, giờ hay phút trong mốc.
  const raw = span.raw;
  const n = Number(raw);
  if (viItem.kind === 'date') {
    if (viItem.year != null && raw.length === 4 && n === viItem.year) return 'year';
    if (n === viItem.day && n !== viItem.month) return 'day';
    if (n === viItem.month && n !== viItem.day) return 'month';
    return n === viItem.day ? 'day' : 'month';
  }
  if (viItem.kind === 'month') {
    if (viItem.year != null && raw.length === 4 && n === viItem.year) return 'year';
    return 'month';
  }
  if (viItem.kind === 'time') {
    if (n === viItem.hour && !(viItem.minute !== null && n === viItem.minute)) return 'hour';
    if (viItem.minute !== null && n === viItem.minute) return 'minute';
    return 'hour';
  }
  return null;
}

// Kiểm riêng từng cặp trường (tiêu đề ↔ title_en, đoạn ↔ đoạn…): giờ ET phải có ngay trong trường đó.
function missingEtTimes(src, dst, ref) {
  const conv = convertVnToEt(src, ref);
  if (!conv.expected.length) return [];
  const en = enDateTimes(String(dst || ''));
  const out = [];
  conv.expected.forEach((e) => {
    const timeOk = en.some((x) => x.kind === 'time' && x.hour === e.hour && (x.minute === e.minute || (e.minute === 0 && x.minute === null)));
    const dateOk = e.day == null || en.some((x) => x.kind === 'date' && x.day === e.day && x.month === e.month);
    if (!(timeOk && dateOk) && !out.includes(e.label)) out.push(e.label);
  });
  return out;
}

function missingNumbers(src, dst, opts) {
  const conv = convertVnToEt(src, opts && opts.ref);
  const srcStr = conv.stripped;
  const dstStr = String(dst || '');
  const have = new Set(numberValues(dstStr));
  const srcNums = numberSpans(srcStr).map((s) => ({ ...s, raw: srcStr.slice(s.start, s.end) }));
  const vi = viDateTimes(srcStr);
  const en = vi.length || conv.expected.length ? enDateTimes(dstStr) : [];

  // Với mỗi mốc Việt: vai trò nào đã được bản Anh thể hiện.
  const spansCovered = [];
  vi.forEach((item) => {
    const covered = coveredBy(item, en);
    const inside = srcNums.filter((s) => s.start >= item.start && s.end <= item.end);
    inside.forEach((s) => {
      const role = componentRole(item, s);
      if (role && covered.has(role)) spansCovered.push(s);
    });
  });

  const missing = [];
  srcNums.forEach((n) => {
    if (have.has(n.value)) return;
    if (/^\d+k\d+$/i.test(n.value)) {
      const exp = String(Number(n.value[0]) * 1000 + Number(n.value.slice(2)) * 100);
      if (have.has(exp)) return;
    }
    if (n.value.length < 2) return;
    // Bỏ qua nếu mọi lần xuất hiện của số này đều nằm trong mốc ngày/giờ đã khớp.
    const occurrences = srcNums.filter((s) => s.value === n.value);
    if (occurrences.every((s) => spansCovered.includes(s))) return;
    if (!missing.includes(n.value)) missing.push(n.value);
  });
  // Giờ VN đã đổi sang ET: bản Anh phải có đúng giờ ET (và ngày ET nếu bài ghi ngày).
  conv.expected.forEach((e) => {
    const timeOk = en.some((x) => x.kind === 'time' && x.hour === e.hour && (x.minute === e.minute || (e.minute === 0 && x.minute === null)));
    const dateOk = e.day == null || en.some((x) => x.kind === 'date' && x.day === e.day && x.month === e.month);
    if (!(timeOk && dateOk) && !missing.includes(e.label)) missing.push(e.label);
  });
  return missing;
}

module.exports = { numberValues, missingNumbers, missingEtTimes, viDateTimes, enDateTimes, convertVnToEt };
