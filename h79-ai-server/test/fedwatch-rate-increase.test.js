'use strict';
const assert = require('node:assert/strict');
const { test } = require('node:test');
const { fedwatchSentences } = require('../src/collect');
const { gate } = require('../src/quality');
const { clockFromVnString } = require('../src/time');

const sentence = "Financial markets were pricing in an approximately 85% probability of another quarter-point interest rate increase at the Federal Reserve's January meeting Tuesday afternoon, according to CME FedWatch data, compared with 83% earlier in the session.";

test('FedWatch recognizes January interest rate increase wording', () => {
  assert.deepEqual(fedwatchSentences(sentence), [sentence]);
  for (const s of [
    'CME FedWatch shows an 85% chance of a January rate increase.',
    'CME FedWatch shows an 85% probability that the Fed will raise rates in January.',
    'CME FedWatch shows an 85% probability of raising interest rates in January.',
  ]) assert.deepEqual(fedwatchSentences(s), [s]);
  assert.deepEqual(fedwatchSentences('CME data shows gold demand increased 85%.'), []);
});

test('a sourced January rate-increase probability publishes in both languages', () => {
  const normalized = `Spot gold fell to $3,540 an ounce. ${sentence}`;
  const url = 'https://www.kitco.com/news/article/2026-12-29/gold-falls-toward-3540';
  const items = fedwatchSentences(normalized).map((s) => ({ sentence: s, url, published: '2026-12-29T17:37:55-05:00' }));
  const board = {
    items: [{
      title: 'Vàng giảm trước thềm công bố biên bản Fed',
      summary: 'Vàng giao ngay giảm xuống 3.540 USD. CME FedWatch cho thấy xác suất Fed tăng lãi suất trong tháng 1 là 85%.',
      reason: 'Kỳ vọng Fed tăng lãi suất tiếp tục gây áp lực lên giá vàng trong ngắn hạn.',
      title_en: 'Gold falls ahead of Fed minutes',
      summary_en: 'Spot gold fell to $3,540. CME FedWatch shows an 85% probability of a January rate increase.',
      reason_en: 'Expectations of further Fed rate increases continue to weigh on gold.',
    }],
    fedwatch_note: '',
  };
  const input = {
    task: 'macro', final: true, clock: clockFromVnString('2026-12-30 10:42'),
    sources: [{ name: 'Kitco', url, normalized }],
    fedwatch: { stated: items.length > 0, items }, prices: [], facts: [],
    text: JSON.stringify(board),
  };
  const result = gate(input);
  assert.equal(result.ok, true, JSON.stringify(result.debug || result.error));
  assert.match(result.board.fedwatch_note, /tháng 1/);
  assert.match(result.board.fedwatch_note, /85%/);
  board.items[0].summary_en += ' CME FedWatch shows a 70% chance.';
  const bad = gate({ ...input, sources: [{ name: 'Kitco', url, normalized: normalized + ' Other 70%.' }], text: JSON.stringify(board) });
  assert.equal(bad.ok, false);
});
