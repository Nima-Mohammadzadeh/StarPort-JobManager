// Tests for the Jobs screen side tab choice (templates/index.html).
const test = require('node:test');
const assert = require('node:assert');
const fs = require('node:fs');
const path = require('node:path');

const html = fs.readFileSync(path.join(__dirname, '..', 'templates', 'index.html'), 'utf8');
const m = html.match(/\/\* jobs-screen-logic:start \*\/([\s\S]*?)\/\* jobs-screen-logic:end \*\//);
assert.ok(m, 'jobs-screen-logic markers not found in templates/index.html');
const {jsSideTab, jsAttnVisible, jsIsLate, jsEmptyText, jsByStatus, jsCustomerOrder, jsRollProgress} =
  new Function(m[1] + '; return {jsSideTab, jsAttnVisible, jsIsLate, jsEmptyText, jsByStatus, jsCustomerOrder, jsRollProgress};')();

test('a saved tab is kept', () => {
  assert.strictEqual(jsSideTab('activity'), 'activity');
  assert.strictEqual(jsSideTab('priority'), 'priority');
});
test('nothing saved or a bad value falls back to Priority', () => {
  assert.strictEqual(jsSideTab(null), 'priority');
  assert.strictEqual(jsSideTab(''), 'priority');
  assert.strictEqual(jsSideTab('bogus'), 'priority');
});

test('an empty job table says why', () => {
  assert.strictEqual(jsEmptyText('', 'all'), 'No jobs yet.');
  assert.strictEqual(jsEmptyText('', 'On Hold'), 'No jobs with this status.');
  assert.strictEqual(jsEmptyText('', 'late'), 'No jobs are late.');
  assert.strictEqual(jsEmptyText('acme', 'all'), 'No jobs match that search.');
  assert.strictEqual(jsEmptyText('acme', 'late'), 'No jobs match that search with this status.');
});
test('the attention list shows 3 lines, then Show all', () => {
  const items = Array.from({length: 10}, (_, i) => ({key: 'k' + i}));
  const a = jsAttnVisible(items, false);
  assert.strictEqual(a.shown.length, 3); assert.strictEqual(a.more, 7);
  const b = jsAttnVisible(items, true);
  assert.strictEqual(b.shown.length, 10); assert.strictEqual(b.more, 0);
  assert.strictEqual(jsAttnVisible(items.slice(0, 3), false).more, 0);
});
test('Late filter: open jobs past their due date, either date format', () => {
  assert.strictEqual(jsIsLate({status: 'Pending', due_date: '12/01/26'}, '2026-12-18'), true);
  assert.strictEqual(jsIsLate({status: 'On Hold', due_date: '2026-12-17'}, '2026-12-18'), true);
  assert.strictEqual(jsIsLate({status: 'Pending', due_date: '2026-12-18'}, '2026-12-18'), false);
  assert.strictEqual(jsIsLate({status: 'Complete', due_date: '12/01/26'}, '2026-12-18'), false);
  assert.strictEqual(jsIsLate({status: 'Cancelled', due_date: '12/01/26'}, '2026-12-18'), false);
  assert.strictEqual(jsIsLate({status: 'Pending', due_date: ''}, '2026-12-18'), false);
  assert.strictEqual(jsIsLate({status: 'Pending', due_date: 'soon'}, '2026-12-18'), false);
});

test('jobs sort in progress, pending, then the rest; ties keep their order', () => {
  const jobs = ['Complete', 'On Hold', 'Pending', 'Cancelled', 'In Progress', 'Pending'].map((status, id) => ({id, status}));
  assert.deepStrictEqual(jobs.sort(jsByStatus).map(j => j.id), [4, 2, 5, 1, 0, 3]);
});
test('customers with a running job come first, then pending, then the rest, each A to Z', () => {
  const by = {
    Acme: [{status: 'Complete'}], Beta: [{status: 'Pending'}], Coda: [{status: 'On Hold'}, {status: 'In Progress'}],
    Delta: [{status: 'In Progress'}], Echo: [{status: 'On Hold'}], Able: [{status: 'Pending'}],
  };
  assert.deepStrictEqual(jsCustomerOrder(by), ['Coda', 'Delta', 'Able', 'Beta', 'Acme', 'Echo']);
});
test('rolls column: labels encoded, percent, roll count and which rolls are open', () => {
  const p = jsRollProgress({roll_total: 10, roll_done: 3, roll_qty: 5000, roll_done_qty: 1500,
    roll_running_nos: '4', roll_paused_nos: null, roll_running_qty: 500, roll_paused_qty: 0});
  assert.deepStrictEqual([p.done, p.total, p.pct], [1500, 5000, 30]);
  assert.strictEqual(p.line, '3 of 10 rolls · roll 4 running');
  assert.deepStrictEqual([p.bar.done, p.bar.running, p.bar.paused], [30, 10, 0]);
});
test('rolls column: several open rolls are listed in order, a long list is counted', () => {
  const base = {roll_total: 20, roll_done: 0, roll_qty: 10000, roll_done_qty: 0};
  assert.strictEqual(jsRollProgress({...base, roll_running_nos: '11,2', roll_paused_nos: '5'}).line,
    '0 of 20 rolls · rolls 2, 11 running · roll 5 left in progress');
  assert.strictEqual(jsRollProgress({...base, roll_running_nos: '1,2,3,4,5'}).line, '0 of 20 rolls · 5 rolls running');
});
test('rolls column: nothing to show without rolls; never says 100% early', () => {
  assert.strictEqual(jsRollProgress({roll_total: 0}), null);
  assert.strictEqual(jsRollProgress({roll_total: 1, roll_done: 0, roll_qty: 1, roll_done_qty: 0}).line, '0 of 1 roll');
  assert.strictEqual(jsRollProgress({roll_total: 2, roll_done: 1, roll_qty: 1000, roll_done_qty: 999}).pct, 99);
});
