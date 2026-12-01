'use strict';

const zlib = require('zlib');

const SPDR_ARCHIVE_URL = 'https://api.spdrgoldshares.com/api/v1/historical-archive?product=gld&exchange=NYSE&lang=en';
const SPDR_PAGE_URL = 'https://www.spdrgoldshares.com/usa/gld/';
const SPDR_MAX_BYTES = 2000000;
const SPDR_TIMEOUT_MS = 15000;
const UA = 'Mozilla/5.0 (compatible; H79BoardBot/1.0; +https://h79gold.com/)';
const MONTHS = { jan: 1, feb: 2, mar: 3, apr: 4, may: 5, jun: 6, jul: 7, aug: 8, sep: 9, oct: 10, nov: 11, dec: 12 };

function unzipEntries(buf) {
  const out = new Map();
  const findEocd = () => {
    const sig = 0x06054b50;
    const min = Math.max(0, buf.length - 22 - 65535);
    for (let i = buf.length - 22; i >= min; i -= 1) {
      if (buf.readUInt32LE(i) === sig) return i;
    }
    return -1;
  };
  const eocd = findEocd();
  if (eocd < 0) throw new Error('no eocd');
  const count = buf.readUInt16LE(eocd + 10);
  let offset = buf.readUInt32LE(eocd + 16);
  for (let i = 0; i < count; i += 1) {
    if (buf.readUInt32LE(offset) !== 0x02014b50) throw new Error('bad central');
    const method = buf.readUInt16LE(offset + 10);
    const compSize = buf.readUInt32LE(offset + 20);
    const nameLen = buf.readUInt16LE(offset + 28);
    const extraLen = buf.readUInt16LE(offset + 30);
    const commentLen = buf.readUInt16LE(offset + 32);
    const localOff = buf.readUInt32LE(offset + 42);
    const name = buf.slice(offset + 46, offset + 46 + nameLen).toString('utf8');
    if (buf.readUInt32LE(localOff) !== 0x04034b50) throw new Error('bad local');
    const localNameLen = buf.readUInt16LE(localOff + 26);
    const localExtra = buf.readUInt16LE(localOff + 28);
    const start = localOff + 30 + localNameLen + localExtra;
    const compressed = buf.slice(start, start + compSize);
    let data;
    if (method === 0) data = compressed;
    else if (method === 8) data = zlib.inflateRawSync(compressed);
    else throw new Error(`method ${method}`);
    out.set(name, data);
    offset += 46 + nameLen + extraLen + commentLen;
  }
  return out;
}

function xmlText(xml) {
  return String(xml || '')
    .replace(/<!\[CDATA\[([\s\S]*?)\]\]>/g, '$1')
    .replace(/&amp;/g, '&')
    .replace(/&lt;/g, '<')
    .replace(/&gt;/g, '>')
    .replace(/&quot;/g, '"')
    .replace(/&#(\d{1,6});/g, (_, n) => String.fromCodePoint(Number(n)))
    .replace(/&#x([0-9a-f]+);/gi, (_, n) => String.fromCodePoint(parseInt(n, 16)));
}

function sharedStrings(xml) {
  const strings = [];
  const re = /<si\b[^>]*>([\s\S]*?)<\/si>/g;
  let match;
  while ((match = re.exec(xml))) {
    const texts = [...match[1].matchAll(/<t\b[^>]*>([\s\S]*?)<\/t>/g)].map((item) => xmlText(item[1]));
    strings.push(texts.join(''));
  }
  return strings;
}

function colIndex(ref) {
  const letters = (String(ref).match(/^[A-Z]+/i) || [''])[0].toUpperCase();
  let n = 0;
  for (const ch of letters) n = n * 26 + (ch.charCodeAt(0) - 64);
  return n - 1;
}

function sheetRows(xml, strings) {
  const rows = [];
  const rowRe = /<row\b[^>]*>([\s\S]*?)<\/row>/g;
  let rowMatch;
  while ((rowMatch = rowRe.exec(xml))) {
    const cells = [];
    const cellRe = /<c\b([^>]*)>([\s\S]*?)<\/c>|<c\b([^/][^>]*?)\/>/g;
    let cell;
    while ((cell = cellRe.exec(rowMatch[1]))) {
      const attrs = cell[1] || cell[3] || '';
      const inner = cell[2] || '';
      const ref = ((attrs.match(/\br="([^"]+)"/) || [])[1] || '');
      const type = ((attrs.match(/\bt="([^"]+)"/) || [])[1] || '');
      const raw = ((inner.match(/<v\b[^>]*>([\s\S]*?)<\/v>/) || [])[1] || '');
      const inline = ((inner.match(/<t\b[^>]*>([\s\S]*?)<\/t>/) || [])[1] || '');
      let value = xmlText(raw);
      if (type === 's') value = strings[Number(value)] || '';
      else if (type === 'inlineStr') value = xmlText(inline);
      cells[colIndex(ref)] = value;
    }
    rows.push(cells);
  }
  return rows;
}

function parseIsoDate(value) {
  const text = String(value || '').trim();
  const named = text.match(/^(\d{1,2})-([A-Za-z]{3})-(\d{2}|\d{4})$/);
  if (named) {
    const month = MONTHS[named[2].toLowerCase()];
    if (!month) return '';
    const year = named[3].length === 2 ? 2000 + Number(named[3]) : Number(named[3]);
    const day = Number(named[1]);
    return `${year}-${String(month).padStart(2, '0')}-${String(day).padStart(2, '0')}`;
  }
  const iso = text.match(/^(20\d{2})-(\d{2})-(\d{2})/);
  if (iso) return `${iso[1]}-${iso[2]}-${iso[3]}`;
  if (/^\d+(\.\d+)?$/.test(text)) {
    const serial = Number(text);
    if (serial > 20000 && serial < 80000) {
      const utc = Date.UTC(1899, 11, 30) + Math.round(serial) * 86400000;
      const d = new Date(utc);
      return `${d.getUTCFullYear()}-${String(d.getUTCMonth() + 1).padStart(2, '0')}-${String(d.getUTCDate()).padStart(2, '0')}`;
    }
  }
  return '';
}

function headerIndex(row, name) {
  const want = String(name).toLowerCase();
  return (row || []).findIndex((cell) => String(cell || '').trim().toLowerCase() === want);
}

function displayDate(iso) {
  const match = String(iso || '').match(/^(20\d{2})-(\d{2})-(\d{2})$/);
  return match ? `${Number(match[3])}/${Number(match[2])}/${match[1]}` : '';
}

function formatGrouped(value, thousand, decimal) {
  const n = Number(value);
  if (!Number.isFinite(n)) return '';
  const fixed = Math.abs(n).toFixed(2);
  const [whole, frac] = fixed.split('.');
  const grouped = whole.replace(/\B(?=(\d{3})+(?!\d))/g, thousand);
  const out = `${grouped}${decimal}${frac}`;
  return n < 0 ? `-${out}` : out;
}

function formatSpdrHoldings(parsed) {
  if (!parsed || !parsed.date || !Number.isFinite(parsed.tonnes)) return null;
  const tonnesVn = formatGrouped(parsed.tonnes, '.', ',');
  const tonnesEn = formatGrouped(parsed.tonnes, ',', '.');
  const when = displayDate(parsed.date);
  if (!tonnesVn || !when) return null;
  let sentence = `Quỹ SPDR Gold Trust (GLD) nắm ${tonnesVn} tấn vàng tính đến ngày ${when}.`;
  let sentenceEn = `SPDR Gold Trust (GLD) held ${tonnesEn} tonnes of gold as of ${when}.`;
  if (parsed.prevDate && Number.isFinite(parsed.change)) {
    const prev = displayDate(parsed.prevDate);
    if (parsed.change === 0) {
      sentence = `Quỹ SPDR Gold Trust (GLD) nắm ${tonnesVn} tấn vàng tính đến ngày ${when}, không đổi so với phiên trước (${prev}).`;
      sentenceEn = `SPDR Gold Trust (GLD) held ${tonnesEn} tonnes of gold as of ${when}, unchanged from the previous session (${prev}).`;
    } else {
      const up = parsed.change > 0;
      const absVn = formatGrouped(Math.abs(parsed.change), '.', ',');
      const absEn = formatGrouped(Math.abs(parsed.change), ',', '.');
      sentence = `Quỹ SPDR Gold Trust (GLD) nắm ${tonnesVn} tấn vàng tính đến ngày ${when}, ${up ? 'tăng' : 'giảm'} ${absVn} tấn so với phiên trước (${prev}).`;
      sentenceEn = `SPDR Gold Trust (GLD) held ${tonnesEn} tonnes of gold as of ${when}, ${up ? 'up' : 'down'} ${absEn} tonnes from the previous session (${prev}).`;
    }
  }
  return {
    date: parsed.date,
    tonnes: Number(parsed.tonnes.toFixed(2)),
    prevDate: parsed.prevDate || '',
    prevTonnes: Number.isFinite(parsed.prevTonnes) ? Number(parsed.prevTonnes.toFixed(2)) : null,
    change: Number.isFinite(parsed.change) ? Number(parsed.change.toFixed(2)) : null,
    sentence,
    sentenceEn,
    url: SPDR_PAGE_URL,
    archiveUrl: SPDR_ARCHIVE_URL,
  };
}

function parseSpdrArchive(buf) {
  const entries = unzipEntries(Buffer.isBuffer(buf) ? buf : Buffer.from(buf));
  const strings = sharedStrings((entries.get('xl/sharedStrings.xml') || Buffer.alloc(0)).toString('utf8'));
  const workbook = (entries.get('xl/workbook.xml') || Buffer.alloc(0)).toString('utf8');
  const rels = (entries.get('xl/_rels/workbook.xml.rels') || Buffer.alloc(0)).toString('utf8');
  const relMap = new Map();
  for (const match of rels.matchAll(/<Relationship\b[^>]*>/g)) {
    const id = ((match[0].match(/\bId="([^"]+)"/) || [])[1] || '');
    const target = ((match[0].match(/\bTarget="([^"]+)"/) || [])[1] || '');
    if (!id || !target) continue;
    const path = target.startsWith('/') ? target.slice(1) : (target.startsWith('xl/') ? target : `xl/${target}`);
    relMap.set(id, path);
  }
  let sheetPath = '';
  for (const match of workbook.matchAll(/<sheet\b[^>]*>/g)) {
    const name = ((match[0].match(/\bname="([^"]+)"/) || [])[1] || '');
    const id = ((match[0].match(/\br:id="([^"]+)"/) || [])[1] || '');
    if (/historical archive/i.test(name) && relMap.get(id)) sheetPath = relMap.get(id);
  }
  if (!sheetPath) {
    for (const key of entries.keys()) {
      if (/xl\/worksheets\/sheet\d+\.xml$/.test(key) && key !== 'xl/worksheets/sheet1.xml') sheetPath = key;
    }
  }
  const rows = sheetRows((entries.get(sheetPath) || Buffer.alloc(0)).toString('utf8'), strings);
  if (!rows.length) return null;
  const header = rows[0];
  const dateCol = headerIndex(header, 'Date');
  const tonnesCol = headerIndex(header, 'Tonnes of Gold');
  if (dateCol < 0 || tonnesCol < 0) return null;
  const trading = [];
  for (const row of rows.slice(1)) {
    const date = parseIsoDate(row[dateCol]);
    const tonnes = Number(row[tonnesCol]);
    if (!date || !Number.isFinite(tonnes)) continue;
    trading.push({ date, tonnes });
  }
  if (!trading.length) return null;
  const latest = trading[trading.length - 1];
  const prev = trading.length > 1 ? trading[trading.length - 2] : null;
  const change = prev ? Number((latest.tonnes - prev.tonnes).toFixed(2)) : null;
  return formatSpdrHoldings({
    date: latest.date,
    tonnes: latest.tonnes,
    prevDate: prev && prev.date,
    prevTonnes: prev && prev.tonnes,
    change,
  });
}

function spdrHostAllowed(urlStr) {
  try {
    const parsed = new URL(urlStr);
    if (parsed.protocol !== 'https:' || parsed.username || parsed.password) return false;
    return parsed.hostname.toLowerCase().endsWith('spdrgoldshares.com');
  } catch {
    return false;
  }
}

async function readBuffer(res, maxBytes) {
  if (res && typeof res.arrayBuffer === 'function' && (!res.body || typeof res.body.getReader !== 'function')) {
    const buf = Buffer.from(await res.arrayBuffer());
    if (buf.length > maxBytes) throw new Error('too large');
    return buf;
  }
  const body = res && res.body;
  if (!body || typeof body.getReader !== 'function') {
    if (Buffer.isBuffer(res && res.buffer)) return res.buffer.length > maxBytes ? res.buffer.subarray(0, maxBytes) : res.buffer;
    throw new Error('no body');
  }
  const reader = body.getReader();
  const chunks = [];
  let received = 0;
  while (received < maxBytes) {
    const { done, value } = await reader.read();
    if (done) break;
    if (!value) continue;
    const buf = Buffer.from(value.buffer, value.byteOffset, value.byteLength);
    const room = maxBytes - received;
    if (buf.length > room) {
      chunks.push(buf.subarray(0, room));
      received += room;
      break;
    }
    chunks.push(buf);
    received += buf.length;
  }
  try { await reader.cancel(); } catch { /* already finished */ }
  return Buffer.concat(chunks);
}

async function fetchSpdrHoldings(fetchImpl) {
  if (typeof fetchImpl !== 'function') return null;
  let res;
  try {
    res = await fetchImpl(SPDR_ARCHIVE_URL, {
      method: 'GET',
      redirect: 'follow',
      signal: AbortSignal.timeout(SPDR_TIMEOUT_MS),
      headers: {
        accept: 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet,application/octet-stream;q=0.9,*/*;q=0.1',
        'accept-language': 'en,vi;q=0.5',
        'user-agent': UA,
      },
    });
  } catch {
    return null;
  }
  if (!res || !res.ok) {
    try { await res?.body?.cancel?.(); } catch { /* ignore */ }
    return null;
  }
  const finalUrl = typeof res.url === 'string' && res.url ? res.url : SPDR_ARCHIVE_URL;
  const contentType = String(res.headers?.get?.('content-type') || '');
  if (!spdrHostAllowed(finalUrl) || /application\/pdf|text\/html|application\/json/i.test(contentType)) {
    try { await res.body?.cancel?.(); } catch { /* ignore */ }
    return null;
  }
  try {
    const buf = await readBuffer(res, SPDR_MAX_BYTES);
    if (!buf || buf.length < 4 || buf[0] !== 0x50 || buf[1] !== 0x4b) return null;
    return parseSpdrArchive(buf);
  } catch {
    return null;
  }
}

function spdrSource(spdr) {
  if (!spdr || !spdr.sentence) return null;
  const text = [spdr.sentence, spdr.sentenceEn].filter(Boolean).join(' ');
  return {
    name: 'SPDR Gold Shares',
    url: spdr.url || SPDR_PAGE_URL,
    published: spdr.date || '',
    excerpt: text,
    normalized: text,
    facts: [],
    fedwatch: [],
    contextOnly: false,
    spdrHoldings: true,
  };
}

module.exports = {
  SPDR_ARCHIVE_URL,
  SPDR_PAGE_URL,
  fetchSpdrHoldings,
  formatSpdrHoldings,
  parseSpdrArchive,
  spdrSource,
};
