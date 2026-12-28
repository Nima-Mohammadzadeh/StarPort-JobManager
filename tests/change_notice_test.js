// Tests for the "someone else changed this" notice (templates/index.html).
const test = require('node:test');
const assert = require('node:assert');
const fs = require('node:fs');
const path = require('node:path');

const html = fs.readFileSync(path.join(__dirname, '..', 'templates', 'index.html'), 'utf8');
const m = html.match(/\/\* notice-logic:start \*\/([\s\S]*?)\/\* notice-logic:end \*\//);
assert.ok(m, 'notice-logic markers not found in templates/index.html');
const {stampActivity, noticeItems} = new Function(m[1] + '; return {stampActivity, noticeItems};')();

const item = (id, extra) => ({id, kind: 'roll', mine: false, ...extra});

test('the newest activity id is read from the stamp', () => {
  assert.strictEqual(stampActivity('12|2026-12-28 09:00:00|345|1|0:|7'), 345);
  assert.strictEqual(stampActivity('0|None|None|None|0:|0'), 0);
});
test('only newer changes made somewhere else are told, newest first', () => {
  const got = noticeItems([item(9), item(8, {mine: true}), item(7), item(6)], 6);
  assert.deepStrictEqual(got.map(i => i.id), [9, 7]);
});
test('a print that worked is not worth a notice, one that failed is', () => {
  const got = noticeItems([item(3, {kind: 'print'}), item(2, {kind: 'print_failed'})], 0);
  assert.deepStrictEqual(got.map(i => i.id), [2]);
});
