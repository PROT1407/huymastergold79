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
