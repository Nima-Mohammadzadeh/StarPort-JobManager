// Tests for the notice at the top of every screen (templates/index.html).
const test = require('node:test');
const assert = require('node:assert');
const fs = require('node:fs');
const path = require('node:path');

const html = fs.readFileSync(path.join(__dirname, '..', 'templates', 'index.html'), 'utf8');
const m = html.match(/\/\* notice-bar-logic:start[^\n]*\*\/([\s\S]*?)\/\* notice-bar-logic:end \*\//);
assert.ok(m, 'notice-bar-logic markers not found in templates/index.html');
const {ntBarHtml, ntUntil} = new Function(m[1] + '; return {ntBarHtml, ntUntil};')();
const esc = s => String(s).replace(/&/g, '&amp;').replace(/</g, '&lt;');
const now = new Date(2026, 11, 30, 9, 0);
const one = {id: 7, body: 'Use the new rolls', by: 'Dana', until: '2026-12-30 17:00:00', seen: ['Sam']};
const bar = (n, me) => ntBarHtml([{...one, ...n}], me, esc, now);

test('someone who has not read it gets Got it', () => {
  const h = bar({}, 'Alex');
  assert.ok(h.includes('ntSeen(7)') && h.includes('Not Alex?') && !h.includes('ntc seen'));
});
test('it goes quiet for a name that pressed it, however that is typed, and another person can still press it', () => {
  const h = bar({}, ' sam ');
  assert.ok(h.includes('ntc seen') && h.includes('ntSeen(7, true)') && !h.includes('>Got it<'));
});
test('a PC without a name asks: no name is never "seen"', () => {
  const h = bar({seen: ['']}, '');
  assert.ok(h.includes('>Got it<') && !h.includes('Not '));
});
test('the person who wrote it sees how many have', () => {
  const h = bar({}, 'dana');
  assert.ok(h.includes('Who has seen it: 1') && !h.includes('>Got it<'));
});
test('the words are plain text, and nothing shows without a notice', () => {
  assert.ok(!bar({body: '<img src=x>', by: '<i>'}, 'A').match(/<img|<i>/));
  assert.strictEqual(ntBarHtml([], 'A', esc, now), '');
  assert.strictEqual(ntBarHtml(undefined, 'A', esc, now), '');
});
test('the end time reads like a person says it', () => {
  assert.match(ntUntil('2026-12-30 17:00:00', now), /^today, /);
  assert.match(ntUntil('2026-12-31 08:30:00', now), /^tomorrow, /);
  assert.strictEqual(ntUntil('2026-12-30 23:59:59', now), 'the end of today');
  assert.ok(!/today|tomorrow/.test(ntUntil('2027-01-02 08:30:00', now)));
});
