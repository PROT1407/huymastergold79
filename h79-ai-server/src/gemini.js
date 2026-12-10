'use strict';

const { postEventLines } = require('./post-event');

const GEMINI_TIMEOUT_MS = 60000;

function taskInstruction(task, clock, extra) {
  const clockLines = [
    `Ngày Việt Nam: ${clock.dateVn}.`,
    `Thứ: ${clock.weekdayVn} (${clock.weekdayEn}).`,
    `Giờ Việt Nam: ${clock.timeVn}.`,
    `Giờ miền Đông Mỹ: ${clock.timeEn}. EST = giờ Việt Nam trừ 12 giờ.`,
    `Năm đúng: ${clock.year}. time_en bắt buộc: ${clock.timeEn}.`,
    clock.weekdayEn === 'Monday' ? 'Hôm nay là Thứ Hai.' : `Hôm nay không phải Thứ Hai. Không gọi hôm nay là tuần mới.`,
  ];
  if (task === 'macro') {
    return [
      'Nhiệm vụ: macro = Phần B tin vĩ mô.',
      ...clockLines,
      'Chỉ dùng các số liệu đã tách bên dưới. Chép đúng từng số, kèm URL của câu đó. Không thêm số khác.',
      'Mọi câu tiếng Việt phải là tiếng Việt. Không chép nguyên câu tiếng Anh. Được giữ tên riêng và mã ngắn như FedWatch, CPI, USD.',
      'Giữ đúng nhãn của số trong nguồn: headline không gọi là cơ bản hay lõi; số theo tháng không gọi là theo năm.',
      'Giá USD viết 4.150 USD/oz, không viết $4,650 hay $4.650.',
      'Tiêu đề chép đúng phần trăm đã có trong bài. Không làm tròn, ví dụ không viết 80% khi bài nói 82,2%.',
      'Số triệu viết đủ phần nguyên và thập phân, ví dụ 3.49 million viết 3,49 triệu, không viết 49 triệu.',
      'Ưu tiên tin lớn mới nhất: quyết định lãi suất Fed, dot plot (dự phóng FOMC), họp báo của Chủ tịch Fed, và phản ứng của vàng, USD, lợi suất sau tin. Mỗi ý lấy đúng số trong bài.',
      'Các trường _en viết cho độc giả quốc tế: không nhắc Việt Nam hay giờ Việt Nam; giờ nếu có thì đổi sang giờ New York (ET).',
      extra.fedwatch && extra.fedwatch.stated
        ? 'FedWatch: chỉ được dùng các câu đã đánh dấu, kèm nguồn và thời điểm của câu đó.'
        : 'FedWatch: không có câu nào nêu xác suất. Phải ghi rõ chưa có số FedWatch trong nguồn, không điền phần trăm.',
      extra.postEvent && extra.postEvent.kind === 'data'
        ? 'Bản tóm tắt sau tin số liệu chỉ viết về đúng số liệu vừa công bố, các thành phần của nó và phản ứng của vàng, USD, lợi suất sau tin đó. Không thêm câu về lượng vàng quỹ SPDR Gold Trust (GLD) nắm giữ hay bất kỳ câu nào không liên quan, cả tiếng Việt lẫn tiếng Anh.'
        : 'Nếu có số liệu quỹ SPDR Gold Trust (GLD), thêm vào bản tin: số tấn đang nắm, thay đổi so với phiên trước, và ngày của số liệu. Chép đúng số từ nguồn quỹ.',
      ...postEventLines(extra.postEvent),
      'Trả về một khối ```json với khóa items (title, title_en, summary, summary_en, reason, reason_en, category, impact, source_url), fedwatch_note, share_fb, share_zalo.',
      'category: Vàng, Lợi suất, Dầu mỏ, Fed, Tương quan hoặc Ngân hàng TW. impact: tăng, giảm hoặc trung lập.',
    ].join('\n');
  }
  if (task === 'weekly') {
    const week = extra.week || {};
    return [
      'Nhiệm vụ: weekly = bản tin tổng hợp tin vàng trong tuần, gồm cả tin thứ Bảy và Chủ nhật nếu nguồn có.',
      `Tuần: ${week.start || ''} đến ${week.end || ''}. Bài nguồn từ ${week.from || week.start || ''} đến ${week.to || week.end || ''}.`,
      'Đây là bản tin thuần tin tức: không viết BÁN, MUA, SL, TP, điểm vào lệnh, cắt lỗ hay chốt lời.',
      ...clockLines,
      'Viết bản tin tiếng Việt, tiếng Anh, một dòng Facebook và một dòng Zalo.',
      'Mọi câu tiếng Việt phải là tiếng Việt. Không chép nguyên câu tiếng Anh. Giữ đúng nhãn headline và core, tháng và năm. Giá USD viết 4.150 USD/oz.',
      'Viết như một trader đang làm việc viết tổng kết tuần: câu ngắn, tiếng thường. Không dùng câu sáo.',
      'Cấm các cụm: "giao dịch đầy sóng gió", "tâm điểm chi phối tâm lý nhà đầu tư", "kim loại quý không sinh lời này", "bệ đỡ vững chắc", "vẫn duy trì cao hơn đáng kể so với giai đoạn trước", "tâm lý nhà đầu tư", "động lực tăng giá ban đầu".',
      'Không lặp một từ hai lần trong sáu từ. Tiêu đề nêu mốc hoặc sự kiện, ví dụ "Mốc 4.000".',
      'Nợ công Mỹ là một câu sự kiện riêng: "Nợ công Mỹ đã trên 40 nghìn tỷ USD." Không gắn câu nợ công vào câu về đáy giá vàng.',
      'Chỉ viết Ngân hàng Thế giới khi câu có số dự báo. Không thêm câu kết chung chung.',
      'Trong tiếng Việt viết "Ngân hàng Thế giới" thay cho World Bank, và "Triển vọng Thị trường Hàng hóa" thay cho Commodity Markets Outlook.',
      'Tiêu đề hoặc câu mở phải ghi khoảng tuần, ví dụ tuần 16/11–22/11.',
      'Không thêm nhận định địa chính trị. Không viết đàm phán với Iran là lực hỗ trợ giá, trừ khi một câu dữ kiện nói đúng điều đó.',
      'Không viết vùng vào lệnh và không viết kế hoạch mua hoặc bán.',
      'Phải đưa đủ diễn biến giá và mọi số liệu đã tách (lương, phần trăm, lộ trình các năm). Chép đúng câu nguồn. Không biến một mốc tương lai thành mức giá đang giữ.',
      'Nếu có số liệu quỹ SPDR Gold Trust (GLD), thêm vào bản tin: số tấn đang nắm, thay đổi so với phiên trước, và ngày của số liệu. Chép đúng số từ nguồn quỹ.',
      'Trả về một khối ```json với khóa title, title_en, sections[{h,p}], sections_en[{h,p}], share_fb, share_zalo.',
    ].join('\n');
  }
  return [
    'Nhiệm vụ: domestic = Phần C vàng trong nước.',
    ...clockLines,
    'Không viết chữ số. Bảng giá được gắn bằng mã nguồn từ số đã đọc. Chỉ viết lời bình tiếng Việt, không chép câu tiếng Anh.',
    'Trả về một khối ```json với khóa analysis, analysis_en, advice, advice_en, quick_advice, quick_advice_en, refs, world_news, share_fb, share_zalo.',
  ].join('\n');
}

function feedbackText(debug) {
  if (!debug) return '';
  const lines = ['Lần viết trước bị từ chối.'];
  if (debug.detail) lines.push(debug.detail);
  if (debug.failedNumbers && debug.failedNumbers.length) lines.push(`Số không có trong nguồn: ${debug.failedNumbers.join(', ')}.`);
  if (debug.missingFacts && debug.missingFacts.length) lines.push(`Số liệu nguồn chưa có trong bản tin: ${debug.missingFacts.join(', ')}.`);
  lines.push('Viết lại và chỉ dùng danh sách số liệu đã thu thập.');
  lines.push('Nếu số không đối chiếu được chính xác, được phép làm tròn hoặc viết khoảng/gần, hoặc bỏ số và viết định tính. Không viết số không có trong nguồn. Nguồn contextOnly chỉ dùng làm tiêu đề/ngữ cảnh.');
  return lines.join('\n');
}

function buildUserText({ task, clock, sources, prices, fedwatch, week, facts, pricePath, priceLines, spdr, feedback, postEvent }) {
  const lines = [
    taskInstruction(task, clock, { fedwatch, week, postEvent: task === 'macro' ? postEvent : null }),
    'Chỉ dùng các dữ kiện và URL đã thu thập bên dưới.',
    'Không bịa số liệu hoặc nguồn.',
    'Số gần đúng hoặc làm tròn từ nguồn thì được. Nguồn contextOnly chỉ dùng làm tiêu đề/ngữ cảnh, không lấy số liệu từ đó.',
    '',
  ];
  const note = feedbackText(feedback);
  if (note) {
    lines.push(note, '');
  }
  if (task === 'domestic') {
    lines.push('Bảng giá cố định (không chép các số này vào lời bình):');
    for (const line of priceLines && priceLines.length ? priceLines : []) lines.push(`- ${line}`);
    if (!priceLines || !priceLines.length) {
      for (const row of prices || []) lines.push(`- ${row.brand} ${row.type}: mua ${formatDots(row.buy)}, bán ${formatDots(row.sell)}. Nguồn: ${row.sourceUrl}`);
    }
    lines.push('');
  }
  if (facts && facts.length) {
    lines.push('Số liệu đã tách từ bài báo:');
    facts.forEach((fact, index) => lines.push(`${index + 1}. ${fact.url} :: ${fact.sentence}`));
    lines.push('');
  }
  if (pricePath) lines.push(pricePath, '');
  if (fedwatch && fedwatch.stated) {
    lines.push('Câu FedWatch trong bài báo:');
    for (const item of fedwatch.items) lines.push(`- ${item.published || ''} ${item.url}: ${item.sentence}`);
    lines.push('');
  }
  const dataSummary = task === 'macro' && postEvent && postEvent.kind === 'data';
  if (spdr && spdr.sentence && !dataSummary) {
    lines.push('Số liệu quỹ SPDR Gold Trust (GLD) lấy trực tiếp từ nguồn chính thức, chép đúng số và ngày:');
    lines.push(`- ${spdr.sentence}`);
    if (spdr.sentenceEn) lines.push(`- ${spdr.sentenceEn}`);
    lines.push('');
  }
  lines.push('Dữ kiện và URL đã thu thập:');
  if (!sources.length) lines.push('(Không thu thập được nguồn nào. Không bịa số liệu hoặc nguồn.)');
  sources.forEach((src, index) => {
    lines.push(`${index + 1}. name: ${src.name}`);
    lines.push(`url: ${src.url}`);
    if (src.published) lines.push(`published: ${src.published}`);
    if (src.contextOnly) lines.push('contextOnly: yes (chỉ tiêu đề/ngữ cảnh, không lấy số liệu).');
    lines.push(`excerpt: ${src.excerpt}`);
  });
  return lines.join('\n');
}

function formatDots(amount) {
  return String(amount).replace(/\B(?=(\d{3})+(?!\d))/g, '.');
}

function extractText(data) {
  const candidates = Array.isArray(data && data.candidates) ? data.candidates : [];
  const chunks = [];
  for (const candidate of candidates) {
    const parts = candidate && candidate.content && candidate.content.parts;
    if (!Array.isArray(parts)) continue;
    for (const part of parts) {
      if (!part || typeof part !== 'object') continue;
      if (part.thought === true) continue;
      if (typeof part.text === 'string' && part.text.length) chunks.push(part.text);
    }
  }
  return chunks.join('').trim();
}

const GEMINI_BACKOFF_MS = [0, 15000, 45000];

function retryableGeminiStatus(status) {
  return status === 429 || (typeof status === 'number' && status >= 500);
}

function sanitizeGeminiErrorText(value) {
  return String(value || '')
    .replace(/key=[^\s&"'\\]+/gi, 'key=[redacted]')
    .replace(/AIza[0-9A-Za-z_\-]{8,}/g, '[redacted]')
    .replace(/x-goog-api-key["']?\s*[:=]\s*["']?[^,\s"']+/gi, 'x-goog-api-key=[redacted]')
    .replace(/\s+/g, ' ')
    .trim()
    .slice(0, 300);
}

async function readGeminiError(res) {
  const info = { status: res && typeof res.status === 'number' ? res.status : undefined, message: '', reason: '' };
  try {
    const data = res && typeof res.json === 'function' ? await res.json() : null;
    const err = data && data.error;
    if (err && typeof err === 'object') {
      info.message = sanitizeGeminiErrorText(err.message);
      info.reason = sanitizeGeminiErrorText(err.status || err.code);
    }
  } catch { /* keep status only */ }
  return info;
}

async function callGemini({ fetchImpl, apiKey, model, body, sleep }) {
  const url = `https://generativelanguage.googleapis.com/v1beta/models/${model}:generateContent`;
  const wait = sleep || ((ms) => new Promise((resolve) => setTimeout(resolve, ms)));
  let lastStatus;
  let lastInfo;
  for (let attempt = 0; attempt < GEMINI_BACKOFF_MS.length; attempt += 1) {
    if (GEMINI_BACKOFF_MS[attempt]) await wait(GEMINI_BACKOFF_MS[attempt]);
    let res;
    try {
      res = await fetchImpl(url, {
        method: 'POST',
        headers: { 'content-type': 'application/json', 'x-goog-api-key': apiKey },
        body: JSON.stringify(body),
        signal: AbortSignal.timeout(GEMINI_TIMEOUT_MS),
      });
    } catch {
      lastStatus = undefined;
      lastInfo = undefined;
      if (attempt === GEMINI_BACKOFF_MS.length - 1) throw fail(undefined);
      continue;
    }
    if (!res || !res.ok) {
      lastInfo = await readGeminiError(res);
      lastStatus = lastInfo.status;
      if (!retryableGeminiStatus(lastStatus) || attempt === GEMINI_BACKOFF_MS.length - 1) throw fail(lastStatus, lastInfo);
      continue;
    }
    let data;
    try { data = await res.json(); } catch { throw fail(res.status); }
    const text = extractText(data);
    if (!text) throw fail(res.status);
    return text;
  }
  throw fail(lastStatus, lastInfo);
}

function fail(status, extra) {
  const payload = { msg: 'gemini_http_error' };
  if (typeof status === 'number') payload.status = status;
  if (extra && extra.reason) payload.reason = extra.reason;
  if (extra && extra.message) payload.message = extra.message;
  console.error(JSON.stringify(payload));
  const error = new Error('gemini_failed');
  error.geminiStatus = status;
  return error;
}

async function generateBoard({ fetchImpl, apiKey, model, systemPrompt, task, clock, sources, prices, fedwatch, week, facts, pricePath, priceLines, spdr, feedback, postEvent, sleep }) {
  const body = {
    systemInstruction: { parts: [{ text: systemPrompt }] },
    contents: [{ role: 'user', parts: [{ text: buildUserText({ task, clock, sources, prices, fedwatch, week, facts, pricePath, priceLines, spdr, feedback, postEvent }) }] }],
    generationConfig: { maxOutputTokens: 8192 },
  };
  return callGemini({ fetchImpl, apiKey, model, body, sleep });
}

async function proofreadBoard({ fetchImpl, apiKey, model, text, sleep }) {
  const instruction = 'Sửa lỗi chính tả, chữ dính, từ tiếng Việt sai, và từ bị rơi. Được phép chèn từ còn thiếu. Không đổi bất kỳ chữ số nào, không đổi tên riêng, URL hoặc ý. Trả về đúng JSON như đầu vào.';
  const body = {
    systemInstruction: { parts: [{ text: instruction }] },
    contents: [{ role: 'user', parts: [{ text: String(text || '') }] }],
    generationConfig: { maxOutputTokens: 8192 },
  };
  return callGemini({ fetchImpl, apiKey, model, body, sleep });
}

function digitSignature(value) {
  return (JSON.stringify(value).match(/\d+/g) || []).join('');
}

async function rewriteSentences({ fetchImpl, apiKey, model, sentences, sleep }) {
  const instruction = 'Viết lại chỉ các câu sau. Câu ngắn, tiếng Việt thường, như trader viết tổng kết tuần. Không dùng câu sáo, không lặp từ. Không đổi số, tên riêng hay URL. Nếu câu không có số hoặc từ khóa từ dữ kiện, bỏ câu đó. Không viết đàm phán Iran là lực hỗ trợ giá. Nợ công Mỹ viết thành câu riêng "Nợ công Mỹ đã trên 40 nghìn tỷ USD." Trả về JSON {"sentences":[...]} cùng số câu, cùng thứ tự.';
  const body = {
    systemInstruction: { parts: [{ text: instruction }] },
    contents: [{ role: 'user', parts: [{ text: JSON.stringify({ sentences }) }] }],
    generationConfig: { maxOutputTokens: 2048 },
  };
  return callGemini({ fetchImpl, apiKey, model, body, sleep });
}

const TRANSLATE_PROMPT = `You translate H79 gold (XAUUSD) analysis from Vietnamese into natural, concise English, as a market analyst would write it.
Return ONLY JSON with keys: title_en, trendText_en, note_en, physicalAdvice_en, image_alt_en, sections (an array of {h, p}), plan_en (an object {sell: {zone, sl, tp}, buy: {zone, sl, tp}} mirroring the input plan; use null for a side or field that is empty in the input), and market_picture_en ONLY when the input has market_picture (an object {text, sources}: text is the translated paragraph(s), sources is the array of translated source titles with the same length and order as the input sources; keep line breaks in text).
Rules:
- sections must have the same length and order as the input. Keep h empty when the source heading is empty.
- Keep every number, price, zone, stop (SL) and target (TP) exactly. Do not add, drop, round or reorder figures. Keep forms like 3k8 if the source uses them. You may only change thousand or decimal separators to English style (3.677 → 3,677).
- Keep every URL exactly as given.
- Dates: Vietnamese dates are day/month ("ngày 10/12", "10/12/2026", "ngày 10 tháng 12", "tháng 12"). Write them in US/international style as "Month D" (December 10, December 10, 2026) or the month name alone (December). Keep the same day and month.
- Times: the source is Vietnamese, but this English edition is for an international audience on New York time (ET). The server has already converted every clock time (and its date) to ET and wrapped it in markers, for example "⟦2:00 PM ET on December 9⟧" or "⟦8:30 AM ET⟧". Copy the text inside each marker exactly as given (same hour, minutes, AM/PM, "ET" and date), without the ⟦ ⟧ brackets, in the natural place in the sentence ("at 2:00 PM ET on December 9"). NEVER convert, change or recompute a time or its date yourself, and never move a marker's date to another day.
- NEVER mention Vietnam, Vietnamese, Hanoi, Saigon, "VN", "Vietnam time", "giờ VN", UTC+7 or any Vietnam-based clock, anywhere in any field. If the source labels a time as giờ VN, just use the ET marker. Drop any stand-alone "giờ VN" label.
- Relative day words in the source ("sáng nay", "tối nay", "hôm nay", "ngày mai", "đêm qua") are relative to Vietnam, so do not translate them as this morning, tonight, today, tomorrow or last night. Use neutral wording such as "in the Asian session", "overnight", "ahead of the decision", or the explicit ET time or date from a marker. Weekdays (thứ 5, Thursday) are also Vietnam-based, so leave them out when a marker already carries the date.
- Never mention BB90, MA34, MA89 or any similar private indicator names.
- Never write "according to Huy's documents" or any equivalent of "Theo tài liệu của Huy".
- No AI meta language, no translator notes, no markdown fences.
- In plan lines use BUY/SELL, SL and TP.
- market_picture is the "Market Picture" box: write it like a US market wire/analyst note. Keep every number exact (95%, 67%, 5.602 → 5,602, 3.530 → 3,530, 25bp stays 25bp). Source titles keep outlet names (Kitco, CNBC, APMEX, Helious) and translate the rest; dates in source titles become US style (08/12 → Dec 8).
- The English must read as if a native US gold trader wrote it. Translate EVERY Vietnamese word, including labels and notes inside the plan (for example "xem xét", "xem xét hỗ trợ", "xem xet" → "watch" / "watch support", or "TBD" when it means the level is not set yet). Never leave Vietnamese words or Vietnamese diacritics in any output field.`;

async function translateAnalysis({ fetchImpl, apiKey, model, payload, sleep }) {
  const body = {
    systemInstruction: { parts: [{ text: TRANSLATE_PROMPT }] },
    contents: [{ role: 'user', parts: [{ text: JSON.stringify(payload) }] }],
    generationConfig: { maxOutputTokens: 6144 },
  };
  return callGemini({ fetchImpl, apiKey, model, body, sleep });
}

function parseTranslateJson(text) {
  const raw = String(text || '').trim().replace(/^```(?:json)?\s*/i, '').replace(/\s*```$/, '');
  const start = raw.indexOf('{');
  const end = raw.lastIndexOf('}');
  if (start < 0 || end <= start) return null;
  try { return JSON.parse(raw.slice(start, end + 1)); } catch { return null; }
}

function forbiddenTranslate(text) {
  return /BB90|MA34|MA89|Theo tài liệu của Huy|according to Huy'?s (documents|materials)|as an AI|language model/i.test(String(text || ''));
}

module.exports = { GEMINI_BACKOFF_MS, GEMINI_TIMEOUT_MS, buildUserText, digitSignature, extractText, forbiddenTranslate, generateBoard, parseTranslateJson, proofreadBoard, rewriteSentences, sanitizeGeminiErrorText, translateAnalysis, TRANSLATE_PROMPT };

