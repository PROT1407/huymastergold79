'use strict';

const { once } = require('node:events');
const http = require('node:http');
const assert = require('node:assert/strict');
const { test } = require('node:test');
const { forbiddenTranslate, parseTranslateJson } = require('../src/gemini');
const { createServer } = require('../src/server');

const TOKEN = 'test-run-token';
const KEY = 'test-gemini-key';

function env(extra = {}) {
  return {
    H79_RUN_TOKEN: TOKEN,
    GEMINI_API_KEY: KEY,
    H79_SYSTEM_PROMPT: 'board-prompt',
    GEMINI_MODEL: 'gemini-3.5-flash-lite',
    PORT: '0',
    ...extra,
  };
}

function geminiResponse(text) {
  return new Response(JSON.stringify({
    candidates: [{ content: { parts: [{ text }] } }],
  }), { status: 200, headers: { 'content-type': 'application/json' } });
}

async function withServer(options, fn) {
  const server = createServer(options);
  server.listen(0, '127.0.0.1');
  await once(server, 'listening');
  try { return await fn(server.address().port); }
  finally { await new Promise((resolve, reject) => server.close((e) => (e ? reject(e) : resolve()))); }
}

function request(port, { method = 'POST', path = '/api/translate-analysis', headers = {}, body } = {}) {
  return new Promise((resolve, reject) => {
    const req = http.request({ hostname: '127.0.0.1', port, path, method, headers }, (res) => {
      const chunks = [];
      res.on('data', (c) => chunks.push(c));
      res.on('end', () => {
        const raw = Buffer.concat(chunks).toString('utf8');
        let json = null;
        try { json = raw ? JSON.parse(raw) : null; } catch { json = null; }
        resolve({ status: res.statusCode, json, raw });
      });
    });
    req.on('error', reject);
    if (body !== undefined) req.end(body);
    else req.end();
  });
}

const post = {
  title: 'Vàng khả năng test lại vùng cao hơn 3745 (mức 1) và 3k8 trước khi rớt lại',
  physicalAdvice: 'Làm theo kế hoạch, đừng chạy theo nến tin.',
  image_alt: 'Biểu đồ vàng 03/12 – tổng quan',
  summary: { trendText: 'chờ điều chỉnh quanh vùng 3630-3614 mua vào', note: '' },
  article: { sections: [
    { h: '', p: 'vàng test về mức cao hơn 3745 thậm chí 3k8 trước khi rớt' },
    { h: 'Kế hoạch giao dịch', p: 'BÁN 3744-3712 | SL 3754 | TP 3700-3676\nMUA 3630-3614-3600 | SL 3556 | TP 3700-3744' },
  ] },
};

const good = {
  title_en: 'Gold may retest higher around 3745 (level 1) and 3k8 before falling back',
  trendText_en: 'wait for a pullback around 3630-3614 to buy',
  note_en: '',
  physicalAdvice_en: 'Follow the plan; do not chase the news candles.',
  image_alt_en: 'Gold chart, Dec 3 – outlook',
  sections: [
    { h: '', p: 'Gold is trying to retest a higher level at 3745, even 3k8, before dropping back.' },
    { h: 'Trading plan', p: 'SELL 3744-3712 | SL 3754 | TP 3700-3676\nBUY 3630-3614-3600 | SL 3556 | TP 3700-3744' },
  ],
};

test('parseTranslateJson strips fences', () => {
  const j = parseTranslateJson('```json\n' + JSON.stringify(good) + '\n```');
  assert.equal(j.title_en, good.title_en);
});

test('forbiddenTranslate catches private names', () => {
  assert.equal(forbiddenTranslate('uses BB90 then sells'), true);
  assert.equal(forbiddenTranslate('Follow the plan at 3745'), false);
});

test('POST /api/translate-analysis without a token is 401', async () => {
  let called = 0;
  await withServer({ env: env(), fetchImpl: async () => { called += 1; return geminiResponse('{}'); } }, async (port) => {
    const res = await request(port, { body: JSON.stringify({ post }), headers: { 'content-type': 'application/json' } });
    assert.equal(res.status, 401);
    assert.equal(called, 0);
  });
});

test('POST /api/translate-analysis returns EN when numbers match', async () => {
  await withServer({
    env: env(),
    fetchImpl: async () => geminiResponse(JSON.stringify(good)),
    sleep: async () => {},
  }, async (port) => {
    const res = await request(port, {
      body: JSON.stringify({ post }),
      headers: { authorization: 'Bearer ' + TOKEN, 'content-type': 'application/json' },
    });
    assert.equal(res.status, 200);
    assert.equal(res.json.ok, true);
    assert.equal(res.json.translation.title_en, good.title_en);
    assert.equal(res.json.translation.sections.length, 2);
  });
});

test('POST /api/translate-analysis rejects dropped numbers and leaves caller to skip EN', async () => {
  const bad = { ...good, title_en: 'Gold may go higher before falling', sections: [{ h: '', p: 'Gold may bounce then drop.' }, { h: 'Trading plan', p: 'Sell first, then buy the dip.' }] };
  await withServer({
    env: env(),
    fetchImpl: async () => geminiResponse(JSON.stringify(bad)),
    sleep: async () => {},
  }, async (port) => {
    const res = await request(port, {
      body: JSON.stringify({ post }),
      headers: { authorization: 'Bearer ' + TOKEN, 'content-type': 'application/json' },
    });
    assert.equal(res.status, 422);
    assert.equal(res.json.ok, false);
    assert.equal(res.json.debug.detail, 'numbers');
  });
});

const { missingNumbers } = require('../src/number-check');
const { TRANSLATE_PROMPT } = require('../src/gemini');

test('dates written US style count as matching', () => {
  for (const en of ['Thursday, December 10 this week', 'Dec 10', 'Dec. 10th', '10 December', '12/10']) {
    assert.deepEqual(missingNumbers('thứ 5 (ngày 10/12 tuần này)', en), [], en);
  }
  assert.deepEqual(missingNumbers('ngày 10/12/2026', 'December 10, 2026'), []);
  assert.deepEqual(missingNumbers('ngày 10 tháng 12', 'December 10'), []);
  assert.deepEqual(missingNumbers('cuộc họp tháng 12', 'the December meeting'), []);
  assert.deepEqual(missingNumbers('thấp nhất kể từ tháng 8/2025', 'lowest since August 2025'), []);
  assert.deepEqual(missingNumbers('Tuần 9/11–13/11/2026', 'Week of November 9–13, 2026'), []);
});

test('a different date is still rejected', () => {
  assert.deepEqual(missingNumbers('ngày 10/12', 'December 11'), ['10']);
  assert.deepEqual(missingNumbers('ngày 10/12', 'October 12'), ['10']);
  assert.deepEqual(missingNumbers('cuộc họp tháng 12', 'the meeting'), ['12']);
});

const WINTER = { ref: '2026-12-09' };

test('Vietnam clock times must appear as New York ET times (winter, EST = UTC-5)', () => {
  for (const en of ['at 8:30 AM ET', 'at 8:30am ET', 'at 8:30 a.m.', 'at 08:30']) {
    assert.deepEqual(missingNumbers('lúc 20h30', en, WINTER), [], en);
    assert.deepEqual(missingNumbers('lúc 20:30', en, WINTER), [], en);
    assert.deepEqual(missingNumbers('lúc 20 giờ 30', en, WINTER), [], en);
  }
  assert.deepEqual(missingNumbers('lúc 20h', 'at 8 AM ET', WINTER), []);
  assert.deepEqual(missingNumbers('lúc 22:00', 'at 10 AM ET', WINTER), []);
  assert.deepEqual(missingNumbers('lúc 00:30', 'at 12:30 PM ET', WINTER), []);
});

test('2:00 AM Vietnam on Dec 10 is 2:00 PM ET on Dec 9; 20:30 and 02:30 shift correctly', () => {
  const src = 'Fed công bố quyết định lúc 2h sáng 10/12 giờ VN';
  assert.deepEqual(missingNumbers(src, 'Fed decision at 2:00 PM ET on December 9', WINTER), []);
  assert.deepEqual(missingNumbers(src, 'Fed decision at 2:00 AM on December 10', WINTER), ['2:00 PM ET on December 9']);
  assert.deepEqual(missingNumbers(src, 'Fed decision at 2:00 PM ET on December 10', WINTER), ['2:00 PM ET on December 9']);
  assert.deepEqual(missingNumbers('CPI 20:30 ngày 10/12', 'CPI at 8:30 AM ET on December 10', WINTER), []);
  assert.deepEqual(missingNumbers('họp báo 02:30 ngày 10/12', 'press conference at 2:30 PM ET on December 9', WINTER), []);
  assert.deepEqual(missingNumbers('họp báo 02:30 thứ 5 (10/12)', 'press conference at 2:30 PM ET on December 9', WINTER), []);
  assert.deepEqual(missingNumbers('họp báo 02:30 ngày 10/12', 'press conference at 2:30 PM ET on December 10', WINTER), ['2:30 PM ET on December 9']);
});

test('summer time uses EDT (UTC-4)', () => {
  const ref = { ref: '2026-07-15' };
  assert.deepEqual(missingNumbers('lúc 20:30 ngày 15/7', 'at 9:30 AM ET on July 15', ref), []);
  assert.deepEqual(missingNumbers('lúc 20:30 ngày 15/7', 'at 8:30 AM ET on July 15', ref), ['9:30 AM ET on July 15']);
  assert.deepEqual(missingNumbers('2h sáng 16/7', '3:00 PM ET on July 15', ref), []);
});

test('convertVnToEt wraps ET times in markers and drops giờ VN labels', () => {
  const c = convertVnToEt('Fed lúc 2h sáng 10/12 giờ VN, CPI 20:30 thứ 5 (10/12), khung 4H', '2026-12-09');
  assert.equal(c.text, 'Fed lúc ⟦2:00 PM ET on December 9⟧, CPI ⟦8:30 AM ET on December 10⟧, khung 4H');
  assert.equal(convertVnToEt('9:30 AM ET', '2026-12-09').expected.length, 0);
});

test('a changed or dropped time is still rejected', () => {
  assert.deepEqual(missingNumbers('lúc 20h30', 'at 8:30 PM', WINTER), ['8:30 AM ET']);
  assert.deepEqual(missingNumbers('lúc 20h30', 'at 8:30 PM ET', WINTER), ['8:30 AM ET']);
  assert.deepEqual(missingNumbers('lúc 20h30', 'at 8 AM ET', WINTER), ['8:30 AM ET']);
  assert.deepEqual(missingNumbers('lúc 20h30 và 20 điểm', '8:30 AM ET and 25 points', WINTER), ['20']);
});

test('chart timeframes and durations are not treated as clock times', () => {
  assert.deepEqual(missingNumbers('khung 12H', 'the daily chart closed at 8 PM'), ['12']);
  assert.deepEqual(missingNumbers('trong 12 giờ tới', 'in the next hours'), ['12']);
});

test('prices stay strict', () => {
  assert.deepEqual(missingNumbers('BÁN 3811-3830 | SL 3860', 'SELL 3812-3830 | SL 3860'), ['3811']);
  assert.deepEqual(missingNumbers('kì vọng 4,25%', 'expected 4.25%'), []);
  assert.deepEqual(missingNumbers('kì vọng 4,25%', 'expected 4.5%'), ['4.25']);
  assert.deepEqual(missingNumbers('mức 3k2', 'the 3200 level'), []);
  assert.deepEqual(missingNumbers('mức 3k2', 'the 3300 level'), ['3k2']);
  assert.deepEqual(missingNumbers('vùng 3.800-3.860', 'zone 3,800-3,860'), []);
});

test('POST /api/translate-analysis accepts tonight-style US date and rejects a changed price', async () => {
  const vnPost = {
    title: 'Vàng kỉ thuật vẩn trong khả năng xác lập vùng 3800-3860 vững',
    summary: { trendText: 'Xem xét và kì vọng bán' },
    article: { sections: [
      { h: '', p: 'chờ tin từ fed trong ngày thứ 5 (ngày 10/12 tuần này), mức dự báo 4,25%, kì vọng 3k2' },
      { h: 'Kế hoạch giao dịch', p: 'BÁN 3811-3830 | SL 3860 | TP 3640-3600-3400' },
    ] },
  };
  const enOk = {
    title_en: 'Gold is still technically able to lock in a firm 3800-3860 zone',
    trendText_en: 'Watching for and expecting a sell',
    sections: [
      { h: '', p: 'waiting for Fed data on Thursday, December 10 this week; the forecast is 4.25%, with 3k2 expected' },
      { h: 'Trading plan', p: 'SELL 3811-3830 | SL 3860 | TP 3640-3600-3400' },
    ],
  };
  const enBadPrice = { ...enOk, sections: [enOk.sections[0], { h: 'Trading plan', p: 'SELL 3812-3830 | SL 3860 | TP 3640-3600-3400' }] };
  for (const [en, status] of [[enOk, 200], [enBadPrice, 422]]) {
    await withServer({ env: env(), fetchImpl: async () => geminiResponse(JSON.stringify(en)), sleep: async () => {} }, async (port) => {
      const res = await request(port, {
        body: JSON.stringify({ post: vnPost }),
        headers: { authorization: 'Bearer ' + TOKEN, 'content-type': 'application/json' },
      });
      assert.equal(res.status, status);
      if (status === 422) assert.deepEqual(res.json.debug.missing, ['3811']);
    });
  }
});

test('translate prompt asks for US-style dates and ET markers, never Vietnam time', () => {
  assert.match(TRANSLATE_PROMPT, /"Month D" \(December 10/);
  assert.match(TRANSLATE_PROMPT, /⟦2:00 PM ET on December 9⟧/);
  assert.match(TRANSLATE_PROMPT, /NEVER mention Vietnam/);
  assert.doesNotMatch(TRANSLATE_PROMPT, /write them as .*\(Vietnam time\)/i);
});

const { vietnameseLeftovers, vietnamMentions } = require('../src/vi-guard');
const { convertVnToEt } = require('../src/number-check');

const vnPlanPost = {
  title: 'Vàng kỉ thuật vẩn trong khả năng xác lập vùng 3800-3860 vững',
  summary: {
    trendText: 'Xem xét và kì vọng bán',
    buy: { zone: 'xem xét hổ trợ : 3571-3534-3458-3400', sl: 'xem xét', tp: 'xem xet' },
    sell: { zone: '3811-3830', sl: '3860', tp: '3640-3600-3400' },
  },
  article: { sections: [
    { h: '', p: 'chờ tin từ fed ngày thứ 5 (ngày 10/12 tuần này), mức dự báo 4,25%' },
    { h: 'Kế hoạch giao dịch', p: 'BÁN 3811-3830 | SL 3860 | TP 3640-3600-3400\nMUA xem xét hổ trợ : 3571-3534-3458-3400 | SL xem xét | TP xem xet' },
  ] },
};

const enPlanOk = {
  title_en: 'Gold technicals still capable of establishing a firm 3800-3860 zone',
  trendText_en: 'Watching for and expecting a sell',
  sections: [
    { h: '', p: 'waiting for Fed data on Thursday, December 10 this week; the forecast is 4.25%' },
    { h: 'Trading plan', p: 'SELL 3811-3830 | SL 3860 | TP 3640-3600-3400\nBUY (watch support): 3571-3534-3458-3400 | SL: TBD | TP: TBD' },
  ],
  plan_en: {
    sell: { zone: '3811-3830', sl: '3860', tp: '3640-3600-3400' },
    buy: { zone: 'watch support: 3571-3534-3458-3400', sl: 'TBD', tp: 'TBD' },
  },
};

async function postTranslate(en) {
  let sent;
  return withServer({
    env: env(),
    fetchImpl: async (url, opts) => { sent = JSON.parse(opts.body); return geminiResponse(JSON.stringify(en)); },
    sleep: async () => {},
  }, async (port) => {
    const res = await request(port, {
      body: JSON.stringify({ post: vnPlanPost }),
      headers: { authorization: 'Bearer ' + TOKEN, 'content-type': 'application/json' },
    });
    return { res, sent };
  });
}

test('vietnameseLeftovers flags Vietnamese letters and unaccented plan words only', () => {
  assert.ok(vietnameseLeftovers('xem xét hổ trợ').length);
  assert.ok(vietnameseLeftovers('TP xem xet').length);
  assert.deepEqual(vietnameseLeftovers('BUY (watch support): 3571-3534-3458-3400 | SL: TBD'), []);
});

test('translate payload includes the plan lines', async () => {
  const { res, sent } = await postTranslate(enPlanOk);
  assert.equal(res.status, 200);
  const user = JSON.parse(sent.contents[0].parts[0].text);
  assert.equal(user.plan.buy.zone, 'xem xét hổ trợ : 3571-3534-3458-3400');
  assert.equal(user.plan.sell.sl, '3860');
  assert.equal(res.json.translation.plan_en.buy.sl, 'TBD');
});

test('EN output that still has Vietnamese is rejected with 422 vietnamese', async () => {
  const bad = { ...enPlanOk, plan_en: { ...enPlanOk.plan_en, buy: { zone: 'xem xét hổ trợ : 3571-3534-3458-3400', sl: 'xem xét', tp: 'xem xet' } } };
  const { res } = await postTranslate(bad);
  assert.equal(res.status, 422);
  assert.equal(res.json.debug.detail, 'vietnamese');
});

test('dropping the plan translation when the plan has Vietnamese is rejected', async () => {
  const bad = { ...enPlanOk };
  delete bad.plan_en;
  const { res } = await postTranslate(bad);
  assert.equal(res.status, 422);
  assert.equal(res.json.debug.detail, 'vietnamese');
});

test('number check covers the plan fields', async () => {
  const bad = {
    ...enPlanOk,
    sections: [enPlanOk.sections[0], { h: 'Trading plan', p: 'SELL 3811-3830 | SL 3860 | TP 3640-3600-3400\nBUY (watch support): 3571-3534-3400 | SL: TBD | TP: TBD' }],
    plan_en: { ...enPlanOk.plan_en, buy: { zone: 'watch support: 3571-3534-3400', sl: 'TBD', tp: 'TBD' } },
  };
  const { res } = await postTranslate(bad);
  assert.equal(res.status, 422);
  assert.equal(res.json.debug.detail, 'numbers');
  assert.deepEqual(res.json.debug.missing, ['3458']);
});

const vnMpPost = {
  ...vnPlanPost,
  market_picture: {
    text: 'Thị trường đã tính gần 95% khả năng tăng 25bp. Vàng đã giảm 37% từ đỉnh 5.602 hồi tháng 1 về 3.530 ngày 20/11.',
    chips: [{ k: 'XAU', v: '3.783 +0,70%', dir: 'up' }],
    sources: [
      { name: 'Kitco PM – Vàng lùi trước quyết định của Fed (08/12)', url: 'https://www.kitco.com/x' },
      { name: 'CNBC – Vàng giao ngay (XAU=)', url: 'https://www.cnbc.com/quotes/XAU=' },
    ],
  },
};
const enMpOk = {
  ...enPlanOk,
  market_picture_en: {
    text: 'The market has priced in nearly a 95% chance of a 25bp hike. Gold is down 37% from the 5,602 peak in January to 3,530 on November 20.',
    sources: ['Kitco PM – Gold slips ahead of the Fed decision (Dec 8)', 'CNBC – Spot gold (XAU=)'],
  },
};
async function postMp(post, en) {
  let sent;
  return withServer({ env: env(), fetchImpl: async (url, opts) => { sent = JSON.parse(opts.body); return geminiResponse(JSON.stringify(en)); }, sleep: async () => {} }, async (port) => {
    const res = await request(port, { body: JSON.stringify({ post }), headers: { authorization: 'Bearer ' + TOKEN, 'content-type': 'application/json' } });
    return { res, sent };
  });
}

test('market_picture is sent, translated and returned', async () => {
  const { res, sent } = await postMp(vnMpPost, enMpOk);
  assert.equal(res.status, 200);
  const user = JSON.parse(sent.contents[0].parts[0].text);
  assert.equal(user.market_picture.sources.length, 2);
  assert.match(user.market_picture.text, /95%/);
  assert.deepEqual(res.json.translation.market_picture_en.sources, enMpOk.market_picture_en.sources);
});

test('post without market_picture works as before and returns no market_picture_en', async () => {
  const { res, sent } = await postMp(vnPlanPost, enPlanOk);
  assert.equal(res.status, 200);
  assert.equal(JSON.parse(sent.contents[0].parts[0].text).market_picture, undefined);
  assert.equal(res.json.translation.market_picture_en, undefined);
});

test('market_picture missing from the translation is rejected', async () => {
  const { res } = await postMp(vnMpPost, enPlanOk);
  assert.equal(res.status, 422);
  assert.equal(res.json.debug.detail, 'market_picture');
});

test('market_picture number mismatch and Vietnamese leftovers are rejected', async () => {
  const badNum = { ...enMpOk, market_picture_en: { ...enMpOk.market_picture_en, text: enMpOk.market_picture_en.text.replace('5,602', '5,620') } };
  let r = await postMp(vnMpPost, badNum);
  assert.equal(r.res.status, 422);
  assert.equal(r.res.json.debug.detail, 'numbers');
  const badVi = { ...enMpOk, market_picture_en: { ...enMpOk.market_picture_en, sources: ['Kitco PM – Vàng lùi (Dec 8)', 'CNBC – Spot gold (XAU=)'] } };
  r = await postMp(vnMpPost, badVi);
  assert.equal(r.res.status, 422);
  assert.equal(r.res.json.debug.detail, 'vietnamese');
});

const fedPost = {
  date: '2026-12-09',
  title: 'Vàng 9/12: Fed lúc 2h sáng 10/12 giờ VN, vùng đỡ 3.710–3.743',
  physicalAdvice: '',
  image_alt: 'Biểu đồ vàng 9/12, mốc Fed 02:00 ngày 10/12',
  summary: { trendText: 'giữ vùng đỡ 3.710–3.743', note: '' },
  article: { sections: [{ h: '', p: 'Quyết định Fed công bố lúc 2h sáng 10/12 giờ VN. Vùng đỡ 3.710–3.743.' }] },
};
const fedEnOk = {
  title_en: 'Gold Dec 9: Fed at 2:00 PM ET on December 9, support 3,710–3,743',
  trendText_en: 'hold support at 3,710–3,743',
  note_en: '',
  physicalAdvice_en: '',
  image_alt_en: 'Gold chart Dec 9, Fed at 2:00 PM ET on December 9',
  sections: [{ h: '', p: 'The Fed decision lands at 2:00 PM ET on December 9. Support 3,710–3,743.' }],
};

test('server converts VN times to ET markers before calling the model and accepts a correct ET translation', async () => {
  const { res, sent } = await postMp(fedPost, fedEnOk);
  assert.equal(res.status, 200, res.raw);
  const user = JSON.parse(sent.contents[0].parts[0].text);
  assert.match(user.title, /⟦2:00 PM ET on December 9⟧/);
  assert.doesNotMatch(JSON.stringify(user), /giờ VN/);
  assert.match(user.image_alt, /⟦2:00 PM ET on December 9⟧/);
  assert.match(user.sections[0].p, /⟦2:00 PM ET on December 9⟧/);
});

test('English output mentioning Vietnam or Vietnam time is rejected (422 vietnam)', async () => {
  const bad = { ...fedEnOk, title_en: 'Gold Dec 9: Fed at 2:00 PM ET on December 9 (Vietnam time), support 3,710–3,743' };
  const { res } = await postMp(fedPost, bad);
  assert.equal(res.status, 422);
  assert.equal(res.json.debug.detail, 'vietnam');
  const bad2 = { ...fedEnOk, sections: [{ h: '', p: 'The Fed decision lands at 2:00 PM ET on December 9, VN time. Support 3,710–3,743.' }] };
  assert.equal((await postMp(fedPost, bad2)).res.json.debug.detail, 'vietnam');
});

test('English output that keeps the Vietnam clock time instead of ET is rejected (422 numbers)', async () => {
  const bad = { ...fedEnOk, title_en: 'Gold Dec 9: Fed at 2:00 AM on December 10, support 3,710–3,743' };
  const { res } = await postMp(fedPost, bad);
  assert.equal(res.status, 422);
  assert.equal(res.json.debug.detail, 'numbers');
  assert.deepEqual(res.json.debug.missing, ['2:00 PM ET on December 9']);
});

test('vietnamMentions finds Vietnam wording and ignores normal words', () => {
  for (const bad of ['(Vietnam time)', '8:30 PM VN time', 'Hanoi', 'UTC+7', 'giờ VN']) assert.ok(vietnamMentions(bad).length, bad);
  for (const ok of ['2:00 PM ET on December 9', 'ENVY', 'CNN']) assert.deepEqual(vietnamMentions(ok), [], ok);
});

test('brackets the model copies from the ET markers are stripped from the output', async () => {
  const withBrackets = { ...fedEnOk, title_en: 'Gold Dec 9: Fed at ⟦2:00 PM ET on December 9⟧, support 3,710–3,743' };
  const { res } = await postMp(fedPost, withBrackets);
  assert.equal(res.status, 200, res.raw);
  assert.equal(res.json.translation.title_en, 'Gold Dec 9: Fed at 2:00 PM ET on December 9, support 3,710–3,743');
});

test('bare "4h"/"1h" chart timeframes are not converted to ET, clock "Nh" with context is', () => {
  const tfs = ['nến 4h', 'khung 1h', 'biểu đồ 4h', 'chart 4h', '4h', 'khung 4h, 1h'];
  for (const t of tfs) assert.equal(convertVnToEt(t, '2026-12-09').expected.length, 0, t);
  const clocks = { 'vào lúc 2h': '⟦2:00 PM ET⟧', 'lúc 20h': '⟦8:00 AM ET⟧', '2h sáng 10/12': '⟦2:00 PM ET on December 9⟧', 'mốc 8h tối': '⟦8:00 AM ET⟧', '20h30': '⟦8:30 AM ET⟧' };
  for (const [t, want] of Object.entries(clocks)) assert.ok(convertVnToEt(t, '2026-12-09').text.includes(want), t);
  assert.equal(convertVnToEt('nến 4h và lúc 2h sáng 10/12', '2026-12-09').text, 'nến 4h và lúc ⟦2:00 PM ET on December 9⟧');
  assert.deepEqual(missingNumbers('nến 4h', 'the 4h candle', WINTER), []);
});
