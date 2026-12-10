'use strict';

const assert = require('node:assert/strict');
const { test } = require('node:test');
const { extractNumbers, gate, lintBoard, salvageBoard, isSalvageable } = require('../src/quality');
const { clockFromVnString } = require('../src/time');

const clock = clockFromVnString('2026-12-10 10:15');
const kitco = {
  name: 'Kitco',
  url: 'https://www.kitco.com/news/article/2026-12-09/gold-fed-decision',
  normalized: 'Spot gold rose to $3,785 an ounce. Existing-home sales fell 6.2% to a seasonally adjusted annual rate of 3.49 million in November. Headline CPI rose 6.5% overall from a year earlier. The overall market sees a 95% chance of a hike.',
};

function macro(board, extra = {}) {
  return { task: 'macro', final: true, clock, sources: [kitco], fedwatch: { stated: false, items: [] }, prices: [], facts: [], text: JSON.stringify(board), ...extra };
}

test('3,49 triệu and 3.49 million are the same number, not 49 million', () => {
  assert.deepEqual([...extractNumbers('3,49 triệu căn').exact], ['3490000']);
  assert.deepEqual([...extractNumbers('fell to 3.49 million').exact], ['3490000']);
  assert.deepEqual([...extractNumbers('109,5 triệu đồng/lượng').exact], ['109500000']);
  assert.deepEqual([...extractNumbers('141,35 triệu').exact], ['141350000']);
  assert.deepEqual([...extractNumbers('giảm 1,5 triệu', { scaled: false }).exact], []);
  assert.deepEqual([...extractNumbers('3,49 triệu căn', { scaled: false }).exact], []);
});

test('Kitco 9/12 housing line passes the number check', () => {
  const result = gate(macro({
    items: [{
      title: 'Doanh số nhà cũ Mỹ giảm 6,2%',
      summary: 'Doanh số nhà cũ tháng 11 giảm 6,2%, xuống 3,49 triệu căn mỗi năm. Vàng giao ngay lên 3.785 USD.',
      reason: 'Dữ liệu nhà ở yếu hỗ trợ kỳ vọng Fed mềm hơn với vàng trong phiên.',
      title_en: 'US existing-home sales fall 6.2%',
      summary_en: 'Existing-home sales fell 6.2% to 3.49 million. Spot gold rose to $3,785.',
      reason_en: 'Weak housing supports a softer Fed view for gold.',
    }],
    fedwatch_note: 'Chưa có xác suất FedWatch trong nguồn.',
  }));
  assert.equal(result.ok, true, JSON.stringify(result.debug || result.error));
});

test('"25 điểm cơ bản ... 95%" is basis points, not a core-inflation label', () => {
  const board = {
    items: [{ title: 'Fed', summary: 'Thị trường thấy xác suất tăng 25 điểm cơ bản là 95%.', reason: 'x' }],
    share_fb: 'Làm theo kế hoạch, đừng chạy theo nến tin.',
    share_zalo: 'https://h79gold.com/zalo',
  };
  const problems = lintBoard('macro', board, { corpus: kitco.normalized });
  assert.equal(problems.some((p) => /core label/.test(p)), false, problems.join('; '));
});

test('suspect figures are fixed or dropped and the board still publishes', () => {
  const board = {
    items: [{
      title: 'Lạm phát và vàng',
      summary: 'Lạm phát cơ bản tăng 6,5% theo năm. Vàng giao ngay lên 3.785 USD. Có ý kiến nêu vàng sẽ lên 5.432 USD.',
      reason: 'Thị trường phản ứng với lạm phát và kỳ vọng lãi suất của Fed trong phiên Mỹ.',
      title_en: 'Inflation and gold (2:00 AM Vietnam time)',
      summary_en: 'Headline CPI rose 6.5%. Spot gold rose to $3,785. The Fed decision is at 2:00 AM Vietnam time.',
      reason_en: 'Markets reacted to inflation and the Fed path.',
    }],
    fedwatch_note: 'Chưa có xác suất FedWatch trong nguồn.',
  };
  const blocked = gate(macro(board));
  assert.equal(blocked.ok, false);
  assert.equal(isSalvageable(blocked, 'macro'), true);
  const saved = salvageBoard(macro(board));
  assert.equal(saved.ok, true, JSON.stringify(saved.debug || saved.error));
  const item = saved.board.items[0];
  assert.match(item.summary, /Lạm phát tổng thể tăng 6,5%/);
  assert.match(item.summary, /3\.785/);
  assert.equal(/5[.,]?432/.test(JSON.stringify(saved.board)), false);
  assert.equal(/Vietnam|\bVN\b/.test(`${item.title_en} ${item.summary_en} ${item.time_en}`), false);
  assert.match(item.time_en, /EST/);
});

test('a "no FedWatch" note does not borrow the next sentence percent', () => {
  const result = gate(macro({
    items: [{
      title: 'Doanh số nhà cũ Mỹ giảm 6,2%',
      summary: 'Doanh số nhà cũ tháng 11 giảm 6,2%. Vàng giao ngay lên 3.785 USD.',
      reason: 'Dữ liệu nhà ở yếu hỗ trợ kỳ vọng Fed mềm hơn với vàng trong phiên.',
      title_en: 'Existing-home sales fall 6.2%',
      summary_en: 'Existing-home sales fell 6.2%. Spot gold rose to $3,785.',
      reason_en: 'Weak housing supports gold.',
    }],
    fedwatch_note: 'Chưa có xác suất FedWatch trong nguồn.',
  }));
  assert.equal(result.ok, true, JSON.stringify(result.debug || result.error));
});

test('structural failures are not salvaged', () => {
  assert.equal(isSalvageable({ ok: false, debug: { detail: 'wrong weekday' } }, 'macro'), false);
  assert.equal(isSalvageable({ ok: false, debug: { detail: 'number not in sources' } }, 'domestic'), false);
});
