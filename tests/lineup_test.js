// Tests for the logic of the Printer line-up screen (static/lineup.js).
const test = require('node:test');
const assert = require('node:assert');
const fs = require('node:fs');
const path = require('node:path');

const src = fs.readFileSync(path.join(__dirname, '..', 'static', 'lineup.js'), 'utf8');
const m = src.match(/\/\* lineup-logic:start \*\/([\s\S]*?)\/\* lineup-logic:end \*\//);
assert.ok(m, 'lineup-logic markers not found in static/lineup.js');
const {luBlocks, luRollText, luBefore, luCare, luMatch} = new Function(m[1] + '; return {luBlocks, luRollText, luBefore, luCare, luMatch};')();
const line = [[1, 5], [1, 6], [2, 1], [1, 7], [1, 9]].map(([job_id, roll_number]) => ({job_id, roll_number, quantity: 100}));

test('rolls that follow on from each other share a block, others do not', () => {
  assert.deepStrictEqual(luBlocks(line).map(b => [b.job_id, b.rolls, b.labels]), [[1, [5, 6], 200], [2, [1], 100], [1, [7], 100], [1, [9], 100]]);
  assert.deepStrictEqual(luBlocks([]), []);
});
test('roll numbers read as ranges', () => {
  assert.strictEqual(luRollText([4]), 'Roll 4');
  assert.strictEqual(luRollText([1, 2, 3, 5]), 'Rolls 1\u20133, 5');
});
test('the top half of a block drops before it, the bottom half after it', () => {
  const [first, second, , last] = luBlocks(line);
  assert.deepStrictEqual(luBefore(line, second, false), {job_id: 2, roll_number: 1});
  assert.deepStrictEqual(luBefore(line, first, true), {job_id: 2, roll_number: 1});
  assert.strictEqual(luBefore(line, last, true), null);
  assert.strictEqual(luBefore(line, null, false), null);
});
test('search looks at ticket, customer, item and UPC', () => {
  const j = {job_ticket: '40121', customer: 'Acme', title: 'Shelf', upc: '012'};
  assert.ok(luMatch(j, '') && luMatch(j, ' acme') && luMatch(j, '4012') && !luMatch(j, 'zed'));
});
test('the cleaning line says what is due in words', () => {
  const c = {state: 'due', labels: 52000, jams: 3, at: 'T1', by: 'Sam', since: 'T1', every: 50000};
  assert.deepStrictEqual(luCare(c, t => t), {tag: 'Cleaning due', text: '52,000 labels, 3 jams since cleaning', tip: 'Last cleaned T1 by Sam. Due every 50,000 labels.'});
  const never = luCare({...c, state: '', labels: 1, jams: 1, at: null, by: null}, t => t);
  assert.deepStrictEqual([never.tag, never.text], ['', '1 label, 1 jam since cleaning']);
  assert.match(never.tip, /^No cleaning recorded yet\. Counting since T1\./);
});
