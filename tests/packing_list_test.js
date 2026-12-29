// Tests for the rolls typed for a partial shipment (templates/index.html).
const test = require('node:test');
const assert = require('node:assert');
const fs = require('node:fs');
const path = require('node:path');

const html = fs.readFileSync(path.join(__dirname, '..', 'templates', 'index.html'), 'utf8');
const m = html.match(/\/\* packing-list:start \*\/([\s\S]*?)\/\* packing-list:end \*\//);
assert.ok(m, 'packing-list markers not found in templates/index.html');
const {packRolls} = new Function(m[1] + '; return {packRolls};')();

test('numbers and ranges, in order and once each', () => {
  assert.deepStrictEqual(packRolls('4, 1-2,2 – 3', [1, 2, 3, 4, 5]), [1, 2, 3, 4]);
});
test('what cannot be printed is said', () => {
  for (const t of ['', 'x', '1,', '3-1', '1 2', '1-2-3']) assert.throws(() => packRolls(t, [1, 2, 3]), /like 1-5, 8/);
  assert.throws(() => packRolls('2-9', [1, 2, 3]), /no roll 4/);
});
