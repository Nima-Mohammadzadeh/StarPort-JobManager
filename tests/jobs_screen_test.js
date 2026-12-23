// Tests for the Jobs screen side tab choice (templates/index.html).
const test = require('node:test');
const assert = require('node:assert');
const fs = require('node:fs');
const path = require('node:path');

const html = fs.readFileSync(path.join(__dirname, '..', 'templates', 'index.html'), 'utf8');
const m = html.match(/\/\* jobs-screen-logic:start \*\/([\s\S]*?)\/\* jobs-screen-logic:end \*\//);
assert.ok(m, 'jobs-screen-logic markers not found in templates/index.html');
const {jsSideTab, jsAttnVisible, jsIsLate, jsEmptyText} = new Function(m[1] + '; return {jsSideTab, jsAttnVisible, jsIsLate, jsEmptyText};')();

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
