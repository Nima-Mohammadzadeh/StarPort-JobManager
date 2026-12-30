// Tests for the Training screen's own rules (static/training.js).
const test = require('node:test');
const assert = require('node:assert');
const fs = require('node:fs');
const path = require('node:path');

const js = fs.readFileSync(path.join(__dirname, '..', 'static', 'training.js'), 'utf8');
const m = js.match(/\/\* training-logic:start[^]*?\*\/([^]*?)\/\* training-logic:end \*\//);
assert.ok(m, 'training-logic markers not found in static/training.js');
const {trnState, trnMine, trnPc, trnIsLink} = new Function(m[1] + '; return {trnState, trnMine, trnPc, trnIsLink};')();

test('the newest record says where someone stands', () => {
  assert.strictEqual(trnState([]).text, 'Not yet');
  assert.strictEqual(trnState([{passed: 1}, {passed: 0}]).text, 'Signed');
  assert.strictEqual(trnState([{passed: 0}, {passed: 1}]).text, 'Retrain');
});
test('the line at the top is only for the name on this PC, however it is typed', () => {
  assert.strictEqual(trnMine({Sam: 2, Alex: 1}, ' sam '), 2);
  assert.strictEqual(trnMine({Sam: 2}, 'Dana'), 0);
  assert.strictEqual(trnMine({Sam: 2}, ''), 0);
  assert.strictEqual(trnMine(undefined, 'Sam'), 0);
});
test('a signature entered on someone else\'s PC says so', () => {
  assert.strictEqual(trnPc({entered_by: 'sam'}, 'Sam'), '');
  assert.match(trnPc({entered_by: 'Dana'}, 'Sam'), /set to Dana/);
  assert.match(trnPc({entered_by: null}, 'Sam'), /no name set/);
});
test('only a web address becomes a link', () => {
  assert.ok(trnIsLink('https://example.com/wi.pdf'));
  for (const v of ['javascript:alert(1)', 'Z:\\WI\\2.3.pdf', '', null]) assert.ok(!trnIsLink(v));
});
