// Tests for the words over a job's "Jobs on PO" list (static/po-jobs.js).
const test = require('node:test');
const assert = require('node:assert');
const fs = require('node:fs');
const path = require('node:path');

const js = fs.readFileSync(path.join(__dirname, '..', 'static', 'po-jobs.js'), 'utf8');
const m = js.match(/\/\* po-logic:start[\s\S]*?\*\/([\s\S]*?)\/\* po-logic:end \*\//);
assert.ok(m, 'po-logic markers not found in static/po-jobs.js');
const {poWords, poPercent, poShown} = new Function(m[1] + '; return {poWords, poPercent, poShown};')();
const n = x => x.toLocaleString('en-US');
const P = {total: 5, done: 3, labels_done: 41000, labels: 60000, on_hold: 1, last_due: '2027-01-12', no_due: 0, cancelled: 0};

test('part done', () => assert.deepStrictEqual(poWords(P, n),
  {head: '3 of 5 jobs done', line: '41,000 of 60,000 labels · 1 on hold · last one due 2027-01-12'}));
test('all done', () => assert.deepStrictEqual(poWords({...P, done: 5, labels_done: 60000, on_hold: 0, last_due: null}, n),
  {head: 'All 5 jobs done', line: '60,000 of 60,000 labels'}));
test('missing dates and cancelled jobs are said', () => assert.match(poWords({...P, no_due: 2, cancelled: 1}, n).line,
  /2 without a due date · 1 cancelled, not counted$/));
test('all cancelled', () => assert.strictEqual(poWords({...P, total: 0, done: 0, cancelled: 2}, n).head, '2 jobs, all cancelled'));
test('the bar is only full when every label is done', () => {
  assert.strictEqual(poPercent({labels_done: 99999, labels: 100000}), 99);
  assert.strictEqual(poPercent({labels_done: 5, labels: 5}), 100);
  assert.strictEqual(poPercent({labels_done: 0, labels: 0}), 0);
});
test('a long list is cut, but never to hide one job', () => {
  const jobs = k => Array.from({length: k}, (_, i) => i);
  assert.strictEqual(poShown(jobs(7), false).length, 7);
  assert.strictEqual(poShown(jobs(8), false).length, 6);
  assert.strictEqual(poShown(jobs(8), true).length, 8);
});
