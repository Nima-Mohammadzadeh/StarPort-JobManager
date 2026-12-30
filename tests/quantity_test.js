// Tests for the wrong-quantity check in New job and Batch add (templates/index.html).
const test = require('node:test');
const assert = require('node:assert');
const fs = require('node:fs');
const path = require('node:path');

const html = fs.readFileSync(path.join(__dirname, '..', 'templates', 'index.html'), 'utf8');
const block = name => html.match(new RegExp(`/\\* ${name}:start[\\s\\S]*?\\*/([\\s\\S]*?)/\\* ${name}:end \\*/`))[1];
const {qtyProblem} = new Function(block('qty-logic') + '; return {qtyProblem};')();
const {njProblems} = new Function(block('new-job-logic') + '; return {njProblems};')();
const {batchCheck} = new Function(block('batch-logic') + '; return {batchCheck};')();
const check = (o, ctx = {}) => batchCheck([{customer: 'Acme', title: 'Tag', ...o}], {qtyProblem, askAbove: 100000, ...ctx})[0];

test('a UPC is not a quantity, with or without its leading zeros', () => {
  ['012345678905', '12345678905', '001234567890', '10012345678902', '12,345,678,905', '1e12'].forEach(v => assert.match(qtyProblem(v), /looks like a UPC/, v));
  ['', null, undefined, 'abc', '1', '12,000', '0000500', '9999999'].forEach(v => assert.strictEqual(qtyProblem(v), null, String(v)));
  assert.match(qtyProblem('10000000'), /Too many/);
});
test('New job marks the Quantity box', () => {
  const p = njProblems({type: 'special', customer: 'a', title: 'b', by: 'c', upc: '', qty: '012345678905', qtyWrong: qtyProblem('012345678905'), sheet: ''});
  assert.deepStrictEqual(p.map(x => x.field), ['qty']);
});
test('Batch add: a UPC in Qty is one error', () => {
  const r = check({quantity: '012345678905'});
  assert.deepStrictEqual(r.errors, [{k: 'quantity', msg: 'Qty: This looks like a UPC, not a quantity'}]);
  assert.strictEqual(r.large, 0);
});
test('Batch add: a large row is a note, counts overage, and a blank Over % uses the default', () => {
  assert.strictEqual(check({quantity: '100,000'}).large, 0);
  const r = check({quantity: '100,000', overage_pct: '5'});
  assert.strictEqual(r.large, 105000);
  assert.deepStrictEqual([r.errors.length, r.warns[0].k], [0, 'quantity']);
  assert.strictEqual(check({quantity: '100000'}, {overage: '2'}).large, 102000);
  assert.strictEqual(check({quantity: '100000', overage_pct: '0'}, {overage: '2'}).large, 0);
  assert.strictEqual(check({quantity: '2000000'}, {askAbove: null}).large, 0);
});
