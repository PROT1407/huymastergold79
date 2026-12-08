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

module.exports = { vietnameseLeftovers };
