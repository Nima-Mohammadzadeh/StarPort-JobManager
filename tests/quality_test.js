// Tests for the quality log's own logic: rolls typed by hand, the serials on them, and who has it next (static/quality.js).
const test = require('node:test');
const assert = require('node:assert');
const fs = require('node:fs');
const path = require('node:path');

const src = fs.readFileSync(path.join(__dirname, '..', 'static', 'quality.js'), 'utf8');
const m = src.match(/\/\* quality-logic:start \*\/([\s\S]*?)\/\* quality-logic:end \*\//);
assert.ok(m, 'quality-logic markers not found in static/quality.js');
const {qpSpans, qpSerials, qpWho} = new Function(m[1] + '; return {qpSpans, qpSerials, qpWho};')();

const rolls = [1, 2, 3, 4].map(n => ({roll_number: n, serial_start: (n - 1) * 500 + 1, serial_end: n * 500}));

test('rolls are read the way people type them', () => {
  assert.deepStrictEqual(qpSpans('4-6, 9'), [[4, 6], [9, 9]]);
  assert.deepStrictEqual(qpSpans('rolls 2 to 3 and 7'), [[2, 3], [7, 7]]);
  assert.deepStrictEqual(qpSpans(''), []);
  for (const bad of ['four', '6-4', '0', '1-']) assert.strictEqual(qpSpans(bad), null, bad);
});
test('rolls that follow on give one range of serials', () => {
  assert.strictEqual(qpSerials('1-2, 4', rolls), '1 to 1000, 1501 to 2000');
  assert.strictEqual(qpSerials('9', rolls), '');
  assert.strictEqual(qpSerials('1-', rolls), '');
});
test('a gap in the serials (added data) is not joined', () => {
  assert.strictEqual(qpSerials('1-2', [rolls[0], {roll_number: 2, serial_start: 9001, serial_end: 9500}]), '1 to 500, 9001 to 9500');
});
test('rolls without serials give their EPCs, and rolls without either give nothing', () => {
  assert.strictEqual(qpSerials('1', [{roll_number: 1, serial_start: null, epc_start: 'E1', epc_end: 'E9'}]), 'E1 to E9');
  assert.strictEqual(qpSerials('1', [{roll_number: 1, serial_start: null, epc_start: null, epc_end: null}]), '');
});
test('who has it next', () => {
  assert.strictEqual(qpWho({status: 'open', owner: null}, '2026-12-30'), 'Nobody is following up');
  assert.strictEqual(qpWho({status: 'open', owner: 'Sam', follow_up_by: '2027-01-05'}, '2026-12-30'), 'Sam to follow up by 1/5');
  assert.strictEqual(qpWho({status: 'open', owner: 'Sam', follow_up_by: '2026-12-29'}, '2026-12-30'), 'Sam to follow up by 12/29, late');
  assert.strictEqual(qpWho({status: 'fixed', fixed_by: 'Dana'}, '2026-12-30'), 'Fixed by Dana');
});
