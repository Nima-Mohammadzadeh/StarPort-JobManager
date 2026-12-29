// Tests for the packing window's box numbers (templates/index.html).
const test = require('node:test');
const assert = require('node:assert');
const fs = require('node:fs');
const path = require('node:path');

const html = fs.readFileSync(path.join(__dirname, '..', 'templates', 'index.html'), 'utf8');
const m = html.match(/\/\* pack-logic:start \*\/([\s\S]*?)\/\* pack-logic:end \*\//);
assert.ok(m, 'pack-logic markers not found in templates/index.html');
const {packBoxes, packStart, packNext} = new Function(m[1] + '; return {packBoxes, packStart, packNext};')();
const R = (...boxes) => boxes.map((box, i) => ({roll_number: i + 1, quantity: 100, box}));

test('boxes are listed in order with their rolls and labels', () => {
  assert.deepStrictEqual(packBoxes(R(2, 1, 2, null)), [{box: 1, rolls: 1, labels: 100}, {box: 2, rolls: 2, labels: 200}]);
  assert.deepStrictEqual(packBoxes(R(null)), []);
});
test('packing goes on with the last box', () => {
  assert.strictEqual(packStart(R(null, null)), 1); assert.strictEqual(packStart(R(1, 3, null)), 3); assert.strictEqual(packStart([]), 1);
});
test('Next box never skips an empty one', () => {
  assert.strictEqual(packNext(R(null), 1), 1); assert.strictEqual(packNext(R(1), 1), 2); assert.strictEqual(packNext(R(1), 2), 2);
});
