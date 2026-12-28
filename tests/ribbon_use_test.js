// The New job ribbon estimate must match ribbon.estimate (tests/test_ribbon_stock.py checks the same numbers).
const test = require('node:test');
const assert = require('node:assert');
const fs = require('node:fs');
const path = require('node:path');

const html = fs.readFileSync(path.join(__dirname, '..', 'templates', 'index.html'), 'utf8');
const m = html.match(/\/\* ribbon-use:start \*\/([\s\S]*?)\/\* ribbon-use:end \*\//);
assert.ok(m, 'ribbon-use markers not found in templates/index.html');
const {ribbonUse} = new Function(m[1] + '; return {ribbonUse};')();
const META = {settings: {ribbon_roll_m: 450, ribbon_gap_in: 0.125, ribbon_waste_pct: 0}, colored_ribbons: [{name: 'H-GLD-80-Z', roll_m: 300}]};

test('labels times label length plus the gap, over the roll length', () => {
  assert.deepStrictEqual(ribbonUse('AWXFH', '4 x 2', 10000, 'Care label', META), {rolls: '1.20', pull: 2});
});
test('hang tags have no gap', () => {
  assert.deepStrictEqual(ribbonUse('AWXFH', '4 x 2', 10000, 'Hang tag RFID', META), {rolls: '1.13', pull: 2});
});
test('a colored ribbon uses its own roll length', () => {
  assert.deepStrictEqual(ribbonUse('h-gld-80-z', '4 x 2', 10000, '', META), {rolls: '1.80', pull: 2});
});
test('nothing without a ribbon, a quantity or a label length', () => {
  assert.strictEqual(ribbonUse('', '4 x 2', 100, '', META), null);
  assert.strictEqual(ribbonUse('AWXFH', '4', 100, '', META), null);
  assert.strictEqual(ribbonUse('AWXFH', '4 x 2', 0, '', META), null);
});
