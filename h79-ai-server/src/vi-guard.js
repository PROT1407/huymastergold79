'use strict';

// Chặn bản Anh còn sót tiếng Việt.
// 1) Chữ cái riêng của tiếng Việt và mọi dấu thanh (kể cả tổ hợp Unicode dựng sẵn hay tách rời).
// 2) Vài từ tiếng Việt không dấu hay gặp trong dòng kế hoạch: "xem xet", "ho tro", "ki vong".
const VI_LETTERS = /[ăâđêôơưĂÂĐÊÔƠƯ\u0300\u0301\u0303\u0309\u0323]/u;
const VI_TONED = /[àáảãạằắẳẵặầấẩẫậèéẻẽẹềếểễệìíỉĩịòóỏõọồốổỗộờớởỡợùúủũụừứửữựỳýỷỹỵÀÁẢÃẠẰẮẲẴẶẦẤẨẪẬÈÉẺẼẸỀẾỂỄỆÌÍỈĨỊÒÓỎÕỌỒỐỔỖỘỜỚỞỠỢÙÚỦŨỤỪỨỬỮỰỲÝỶỸỴ]/u;
const VI_WORDS = /\b(?:xem\s*x[eé]t|h[oỗ]\s*tr[oợ]|k[ìi]\s*v[oọ]ng|kh[oô]ng|c[uủ]a|nh[uư]ng|đ[eể]|v[aà]ng)\b/iu;

function vietnameseLeftovers(text) {
  const s = String(text || '').normalize('NFC');
  const out = [];
  const re = new RegExp('[^\\s|,;:()\\[\\]"“”]+', 'gu');
  let m;
  while ((m = re.exec(s))) {
    const w = m[0];
    if (VI_LETTERS.test(w) || VI_TONED.test(w)) out.push(w);
  }
  const wm = s.match(new RegExp(VI_WORDS.source, 'giu')) || [];
  for (const w of wm) if (!out.includes(w)) out.push(w);
  return out;
}

// Bản Anh quốc tế không được nhắc Việt Nam hay giờ VN (mọi giờ đã đổi sang New York ET).
const VN_MENTION = /(?<![\p{L}\d])(?:Vietnam(?:ese)?|Viet\s*Nam|Hanoi|Ha\s*Noi|Saigon|Ho\s*Chi\s*Minh|(?:UTC|GMT)\s*\+\s*7|giờ\s*VN|VN(?:\s*time)?)(?![\p{L}\d])/giu;
const VN_MENTION_CI = /(?<![\p{L}\d])(?:Vietnam(?:ese)?|Viet\s*Nam|Hanoi|Ha\s*Noi|Saigon|Ho\s*Chi\s*Minh)(?![\p{L}\d])/giu;

function vietnamMentions(text) {
  const s = String(text || '').normalize('NFC');
  const out = [];
  const add = (w) => { if (!out.includes(w)) out.push(w); };
  (s.match(VN_MENTION) || []).forEach((w) => { if (/^VN/i.test(w) && !/^VN/.test(w)) return; add(w); });
  (s.match(VN_MENTION_CI) || []).forEach(add);
  return out;
}

module.exports = { vietnameseLeftovers, vietnamMentions };
