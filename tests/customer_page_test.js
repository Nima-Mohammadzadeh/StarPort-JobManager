// Tests for the Customer page logic (static/customer.js): which proofs come first, and the lines under the numbers.
const test = require('node:test');
const assert = require('node:assert');
const fs = require('node:fs');
const path = require('node:path');

const js = fs.readFileSync(path.join(__dirname, '..', 'static', 'customer.js'), 'utf8');
const m = js.match(/\/\* customer-logic:start[^\n]*\n([\s\S]*?)\/\* customer-logic:end \*\//);
assert.ok(m, 'customer-logic markers not found in static/customer.js');
const {custProofOrder, custTiles} = new Function(m[1] + '; return {custProofOrder, custTiles};')();

test('proofs that need something come first, the rest keep their order', () => {
  const list = [{id: 1}, {id: 2, renewal: {status: 'current'}}, {id: 3, renewal: {status: 'soon'}}, {id: 4, pending_n: 2}, {id: 5, renewal: {status: 'required'}}];
  assert.deepStrictEqual(custProofOrder(list).map(p => p.id), [5, 4, 3, 1, 2]);
});
test('the lines under the numbers say only what is there', () => {
  const quiet = custTiles({open: [], proofs: [], templates: [], last: null}, 0);
  assert.deepStrictEqual(quiet, {open: ['', false], past: ['', false], proofs: ['', false], templates: ['', false]});
  const busy = custTiles({open: [{status: 'On Hold'}, {status: 'Pending'}], last: '2026-12-03 10:00:00', templates: [{older: true}, {older: false}],
    proofs: [{renewal: {status: 'required'}}, {pending_n: 1}, {renewal: {status: 'undocumented'}}]}, 1);
  assert.deepStrictEqual(busy, {open: ['1 late, 1 on hold', true], past: ['last one 2026-12-03', false],
    proofs: ['1 to renew, 1 not approved yet', true], templates: ['1 older version', false]});
});
