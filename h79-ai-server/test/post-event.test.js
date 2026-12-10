'use strict';

const assert = require('node:assert/strict');
const { test } = require('node:test');
const { cleanPostEvent, dropPreRelease, freshFedwatch, sentenceStamps } = require('../src/post-event');
const { gate } = require('../src/quality');
const { buildUserText } = require('../src/gemini');
const { postEventRank, isArticleUrl, articleDate } = require('../src/collect');
const { clockFromVnString } = require('../src/time');

const clock = clockFromVnString('2026-12-10 11:46');
const clockMs = Date.parse('2026-12-10T11:46:00+07:00');
const fomc = cleanPostEvent({ kind: 'fomc', time_utc: '2026-12-09T19:00:00Z', time_vn: '02:00 10/12 giờ VN', time_et: '2:00 PM ET Dec 9, 2026', titles: ['Federal Funds Rate', 'FOMC Statement', 'FOMC Press Conference'], sep: true }, clockMs);
const kitco = {
  name: 'Kitco',
  url: 'https://www.kitco.com/news/article/2026-12-09/gold-fed-decision',
  normalized: 'The Fed raised rates by 25 basis points to 4.00%-4.25%. Spot gold fell to $3,785 an ounce after the decision. The overall market sees a 95% chance of a hike.',
};
const preFedwatch = { stated: true, items: [{ sentence: 'The overall market sees a 95% chance of a hike in December.', url: kitco.url, published: '2026-12-09T14:03:00Z' }] };

function macro(board, extra = {}) {
  return { task: 'macro', final: true, clock, sources: [kitco], fedwatch: { stated: false, items: [] }, prices: [], facts: [], text: JSON.stringify(board), ...extra };
}

test('post_event is accepted only for a release already out in the last hours', () => {
  assert.equal(fomc.kind, 'fomc');
  assert.equal(fomc.sep, true);
  assert.equal(cleanPostEvent({ kind: 'fomc', time_utc: '2026-12-11T19:00:00Z', titles: [] }, clockMs), null);
  assert.equal(cleanPostEvent({ kind: 'fomc', time_utc: '2026-12-08T19:00:00Z', titles: [] }, clockMs), null);
  assert.equal(cleanPostEvent({ kind: 'other', time_utc: '2026-12-09T19:00:00Z' }, clockMs), null);
  const speech = cleanPostEvent({ kind: 'speech', time_utc: '2026-12-10T02:00:00Z', titles: ['Waller, The Economic Outlook'], speaker: 'Waller', url: 'https://www.federalreserve.gov/newsevents/speech/waller20261210a.htm' }, clockMs);
  assert.equal(speech.url, 'https://www.federalreserve.gov/newsevents/speech/waller20261210a.htm');
  assert.equal(cleanPostEvent({ kind: 'speech', time_utc: '2026-12-10T02:00:00Z', url: 'https://evil.example/x' }, clockMs).url, undefined);
});

test('FedWatch published before the decision is not used after it', () => {
  const stale = freshFedwatch(preFedwatch, fomc);
  assert.equal(stale.stated, false);
  assert.equal(stale.items.length, 0);
  const fresh = freshFedwatch({ stated: true, items: [...preFedwatch.items, { sentence: 'x 60% January', url: kitco.url, published: '2026-12-09T21:10:00Z' }] }, fomc);
  assert.equal(fresh.items.length, 1);
});

test('reads EST, ET and giờ VN stamps', () => {
  const at = (s) => sentenceStamps(s, fomc).map((ms) => new Date(ms).toISOString());
  assert.deepEqual(at('Theo Kitco (09:03 EST 9/12), xác suất 95%.'), ['2026-12-09T14:03:00.000Z']);
  assert.deepEqual(at('Per Kitco (9:03 AM ET Dec 9), odds were 95%.'), ['2026-12-09T14:03:00.000Z']);
  assert.deepEqual(at('Lúc 02:30 giờ VN 10/12 họp báo bắt đầu.'), ['2026-12-09T19:30:00.000Z']);
});

test('after FOMC: pre-decision FedWatch line and "ahead of the Fed" sentences are dropped, board still publishes', () => {
  const board = {
    items: [{
      title: 'Fed tăng lãi suất 25 điểm cơ bản',
      summary: 'Fed tăng lãi suất 25 điểm cơ bản lên 4,00%-4,25%. Vàng giao ngay giảm về 3.785 USD sau quyết định. Theo Kitco (09:03 EST 9/12), xác suất CME FedWatch cho một lần tăng 25 điểm cơ bản tháng 12 là 95%.',
      reason: 'Thị trường chờ quyết định của Fed nên vàng đi ngang. Lãi suất cao hơn gây áp lực lên vàng.',
      title_en: 'Fed hikes 25 bp',
      summary_en: 'The Fed raised rates by 25 bp to 4.00%-4.25%. Spot gold fell to $3,785 after the decision. Per Kitco (9:03 AM ET Dec 9), FedWatch odds were 95%.',
      reason_en: 'Gold traded flat ahead of the Fed decision. Higher rates weigh on gold.',
      category: 'Fed',
      impact: 'giảm',
      source_url: kitco.url,
    }, {
      title: 'Chờ CPI tối nay',
      summary: 'Sau Fed, thị trường chờ CPI Mỹ tối nay.',
      reason: 'CPI là tin lớn tiếp theo.',
      title_en: 'CPI next',
      summary_en: 'After the Fed, markets look to US CPI tonight.',
      reason_en: 'CPI is the next big release.',
      category: 'Vàng',
      impact: 'trung lập',
      source_url: kitco.url,
    }],
    fedwatch_note: 'Theo Kitco (09:03 EST 9/12), xác suất CME FedWatch là 95%.',
  };
  const result = gate(macro(board, { postEvent: fomc, fedwatch: freshFedwatch(preFedwatch, fomc) }));
  assert.equal(result.ok, true, JSON.stringify(result.debug || result.error));
  const blob = JSON.stringify(result.board);
  assert.doesNotMatch(blob, /09:03 EST 9\/12/);
  assert.doesNotMatch(blob, /9:03 AM ET Dec 9/);
  assert.doesNotMatch(blob, /chờ quyết định|ahead of the Fed/);
  assert.match(result.board.items[0].summary, /4,00%-4,25%/);
  assert.match(blob, /chờ CPI/, 'a later, different release may still be awaited');
  assert.match(result.board.fedwatch_note, /mới sau giờ công bố/);
});

test('outside post-event mode the board is written as before', () => {
  const board = { items: [{ title: 'Vàng', summary: 'Vàng giao ngay giảm về 3.785 USD. Thị trường chờ quyết định của Fed.', reason: 'Lãi suất.', source_url: kitco.url }] };
  const kept = dropPreRelease(JSON.parse(JSON.stringify(board)), null);
  assert.equal(kept.items[0].summary, board.items[0].summary);
});

test('nothing left after dropping: the board is not emptied', () => {
  const board = { items: [{ title: 'Fed', summary: 'Thị trường chờ quyết định của Fed.', reason: 'x', source_url: kitco.url }] };
  const out = dropPreRelease(board, fomc);
  assert.equal(out.items.length, 1);
});

test('after a speech: the macro prompt asks for a summary of what the official said', () => {
  const speech = cleanPostEvent({ kind: 'speech', time_utc: '2026-12-10T02:00:00Z', time_vn: '09:00 10/12 giờ VN', time_et: '9:00 PM ET Dec 9, 2026', titles: ['Waller, The Economic Outlook'], speaker: 'Waller' }, clockMs);
  const text = buildUserText({ task: 'macro', clock, sources: [], fedwatch: { stated: false, items: [] }, postEvent: speech });
  assert.match(text, /CHẾ ĐỘ SAU TIN/);
  assert.match(text, /Waller/);
  assert.match(text, /lãi suất, lạm phát, kinh tế/);
  const fomcText = buildUserText({ task: 'macro', clock, sources: [], fedwatch: { stated: false, items: [] }, postEvent: fomc });
  assert.match(fomcText, /dot plot/);
  assert.match(fomcText, /họp báo/);
  const plain = buildUserText({ task: 'macro', clock, sources: [], fedwatch: { stated: false, items: [] } });
  assert.doesNotMatch(plain, /CHẾ ĐỘ SAU TIN/);
  const weekly = buildUserText({ task: 'weekly', clock, sources: [], fedwatch: { stated: false, items: [] }, postEvent: fomc, week: {} });
  assert.doesNotMatch(weekly, /CHẾ ĐỘ SAU TIN/);
});

test('Fed speech pages are articles, dated, and ranked first after the event', () => {
  const url = 'https://www.federalreserve.gov/newsevents/speech/waller20261210a.htm';
  assert.equal(isArticleUrl(url), true);
  assert.equal(articleDate(url), '2026-12-10');
  assert.equal(isArticleUrl('https://www.federalreserve.gov/feeds/speeches.xml'), false);
  const press = { url: 'https://www.federalreserve.gov/newsevents/pressreleases/monetary20261209a.htm', dated: '2026-12-09' };
  const old = { url: 'https://www.kitco.com/news/article/2026-12-08/x', dated: '2026-12-08' };
  assert.ok(postEventRank(press, fomc) > postEventRank(old, fomc));
  assert.equal(postEventRank(press, null), 0);
});

test('data release: first story is the three-part summary anh Huy approved', () => {
  const { postEventLines } = require('../src/post-event');
  const cpi = cleanPostEvent({ kind: 'data', time_utc: '2026-12-10T13:30:00Z', time_vn: '20:30 10/12 giờ VN', time_et: '8:30 AM ET Dec 10, 2026', titles: ['Core CPI m/m', 'CPI y/y'] }, Date.parse('2026-12-10T14:15:00Z'));
  const text = postEventLines(cpi).join('\n');
  assert.match(text, /Core CPI m\/m; CPI y\/y/);
  assert.match(text, /summary: \(1\) số vừa công bố/);
  assert.match(text, /\(2\) vì sao ra như vậy/);
  assert.match(text, /reason: \(3\) phản ứng sau tin: vàng, USD, lợi suất/);
  assert.match(text, /không đoán/);
});

test('data release summary drops SPDR holdings and other side notes, keeps release and reaction (VI + EN)', () => {
  const { focusDataSummary } = require('../src/post-event');
  const cpi = cleanPostEvent({ kind: 'data', time_utc: '2026-12-10T13:30:00Z', titles: ['Core CPI m/m', 'Core CPI y/y', 'CPI m/m', 'CPI y/y'] }, Date.parse('2026-12-10T17:01:00Z'));
  const board = { items: [{
    summary: 'Báo cáo từ Bộ Lao động Mỹ cho thấy chỉ số giá tiêu dùng (CPI) tháng 11 giảm 0,1% theo tháng, sau khi tăng 0,4% trong tháng 10. Sự sụt giảm chủ yếu đến từ chi phí năng lượng khi chỉ số năng lượng giảm 4,6%. Trong khi đó, CPI lõi tăng 0,2% trong tháng. Quỹ SPDR Gold Trust nắm 1.034,43 tấn vàng tính đến ngày 9/12/2026, tăng 1,42 tấn so với phiên trước (8/12/2026).',
    reason: 'Sau số liệu, giá vàng giao ngay lùi về quanh mốc 3.771,60 USD/oz.',
    summary_en: "Core CPI increased 0.2% during November. SPDR Gold Trust (GLD) held 1,034.43 tonnes of gold as of 9/12/2026, up 1.42 tonnes from the previous session (8/12/2026).",
    reason_en: 'Gold came under selling pressure after the data.',
  }] };
  focusDataSummary(board, cpi);
  const first = board.items[0];
  assert.doesNotMatch(first.summary, /SPDR/);
  assert.doesNotMatch(first.summary_en, /SPDR|GLD/);
  assert.match(first.summary, /chỉ số năng lượng giảm 4,6%/);
  assert.match(first.summary, /CPI lõi tăng 0,2% trong tháng\.$/);
  assert.match(first.summary_en, /Core CPI increased 0\.2% during November\.$/);
  assert.equal(first.reason, 'Sau số liệu, giá vàng giao ngay lùi về quanh mốc 3.771,60 USD/oz.');
  const nfp = cleanPostEvent({ kind: 'data', time_utc: '2026-12-10T13:30:00Z', titles: ['Nonfarm Payrolls', 'Unemployment Rate'] }, Date.parse('2026-12-10T15:00:00Z'));
  const jobs = { items: [{ summary: 'Nền kinh tế Mỹ tạo thêm 180.000 việc làm. Tỷ lệ thất nghiệp tăng lên 4,5%. Giá dầu tăng 2% sau khi OPEC+ giữ nguyên sản lượng.' }] };
  focusDataSummary(jobs, nfp);
  assert.equal(jobs.items[0].summary, 'Nền kinh tế Mỹ tạo thêm 180.000 việc làm. Tỷ lệ thất nghiệp tăng lên 4,5%.');
  const fomcBoard = { items: [{ summary: 'Fed tăng lãi suất. Quỹ SPDR Gold Trust nắm 1.034,43 tấn vàng.' }] };
  focusDataSummary(fomcBoard, fomc);
  assert.match(fomcBoard.items[0].summary, /SPDR/);
});
