// Tests for the Jobs screen side tab choice (templates/index.html).
const test = require('node:test');
const assert = require('node:assert');
const fs = require('node:fs');
const path = require('node:path');

const html = fs.readFileSync(path.join(__dirname, '..', 'templates', 'index.html'), 'utf8');
const m = html.match(/\/\* jobs-screen-logic:start \*\/([\s\S]*?)\/\* jobs-screen-logic:end \*\//);
assert.ok(m, 'jobs-screen-logic markers not found in templates/index.html');
const {jsSideTab, jsAttnVisible, jsIsLate, jsEmptyText, jsByStatus, jsCustomerOrder, jsRollProgress, jsDueWeek, jsViews, jsSameView, jsAddView, jsBulkText, jsTickets} =
  new Function(m[1] + '; return {jsSideTab, jsAttnVisible, jsIsLate, jsEmptyText, jsByStatus, jsCustomerOrder, jsRollProgress, jsDueWeek, jsViews, jsSameView, jsAddView, jsBulkText, jsTickets};')();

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

test('Due this week: open jobs due today to 7 days out, not late ones', () => {
  const on = (due_date, status = 'Pending') => jsDueWeek({status, due_date}, '2026-12-28');
  assert.deepStrictEqual(['2026-12-28', '1/4/27', '2027-01-05', '2026-12-27', '', 'soon'].map(d => on(d)), [true, true, false, false, false, false]);
  assert.strictEqual(on('2026-12-29', 'Complete'), false);
  assert.strictEqual(jsEmptyText('', 'week'), 'No jobs are due in the next 7 days.');
});
const VIEW = {name: 'Acme', q: 'acme', status: 'all', group: 'due'};
test('saved views: damaged ones and unknown statuses are left out', () => {
  assert.deepStrictEqual(jsViews(JSON.stringify([VIEW, null, 5, {...VIEW, status: 'gone'}, {...VIEW, q: 1}, {...VIEW, group: 'x'}]), ['all']), [VIEW]);
  for (const raw of ['', 'x', 'null', '{}', '5']) assert.deepStrictEqual(jsViews(raw, ['all']), []);
});
test('saved views: a tab is lit when search, status and grouping all match', () => {
  assert.ok(jsSameView(VIEW, {q: ' ACME ', status: 'all', group: 'due'}));
  assert.ok(!jsSameView(VIEW, {q: 'acme', status: 'late', group: 'due'}));
  assert.ok(!jsSameView(VIEW, {q: 'acme', status: 'all', group: 'none'}));
});
test('saved views: a used name is replaced in place, others go last', () => {
  const two = jsAddView([VIEW], {...VIEW, name: ' Late ', status: 'late'});
  assert.deepStrictEqual(two.map(v => v.name), ['Acme', 'Late']);
  const again = jsAddView(two, {...VIEW, name: 'acme', q: 'acme co'});
  assert.deepStrictEqual(again.map(v => v.q), ['acme co', 'acme']);
  assert.throws(() => jsAddView([], {...VIEW, name: ' '}), /Enter a name/);
  assert.throws(() => jsAddView([], {...VIEW, name: 'all jobs'}), /already a tab/);
  assert.throws(() => jsAddView([VIEW], {...VIEW, name: 'New'}, 1), /room for 1/);
  assert.strictEqual(jsAddView([VIEW], VIEW, 1).length, 1);
});
test('several jobs: the message says what changed and what was left', () => {
  assert.strictEqual(jsBulkText('hold', 1, []), '1 job put on hold');
  assert.strictEqual(jsBulkText('due', 3, []), 'Due date changed on 3 jobs');
  assert.strictEqual(jsBulkText('priority', 2, [{why: 'same'}, {why: 'finished'}, {why: 'same'}]),
    '2 jobs added to priority. Left as they were: 2 already on the list, 1 finished.');
  assert.strictEqual(jsBulkText('hold', 0, [{why: 'gone'}]), 'No jobs changed. Left as they were: 1 no longer in the list.');
});
test('several jobs: tickets are listed, a long list is cut', () => {
  const jobs = [1, 2, 3].map(n => ({job_ticket: '4000' + n}));
  assert.strictEqual(jsTickets(jobs), '40001, 40002, 40003');
  assert.strictEqual(jsTickets(jobs, 2), '40001, 40002 and 1 more');
});
