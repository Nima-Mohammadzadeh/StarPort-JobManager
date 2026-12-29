// Tests for the words of a job's history and of an edit in the activity list (templates/index.html).
const test = require('node:test');
const assert = require('node:assert');
const fs = require('node:fs');
const path = require('node:path');

const html = fs.readFileSync(path.join(__dirname, '..', 'templates', 'index.html'), 'utf8');
const m = html.match(/\/\* change-logic:start \*\/([\s\S]*?)\/\* change-logic:end \*\//);
const due = html.match(/function dueIso\(s\) \{[\s\S]*?\n\}/);
assert.ok(m && due, 'change-logic markers or dueIso not found in templates/index.html');
const {changeValue, changeText, historyLine} = new Function(due[0] + m[1] + '; return {changeValue, changeText, historyLine};')();
const T = '2026-12-29';

test('dates are short, with the year only when they are half a year away', () => {
  assert.strictEqual(changeValue('due_date', '2026-12-08', T), 'Dec 8');
  assert.strictEqual(changeValue('due_date', '2027-01-08', T), 'Jan 8');
  assert.strictEqual(changeValue('due_date', '2025-12-08', T), 'Dec 8, 2025');
  assert.strictEqual(changeValue('due_date', '10/31/26', T), 'Oct 31');
  assert.strictEqual(changeValue('due_date', 'next week', T), 'next week');
  assert.strictEqual(changeValue('po_number', '2026-12-08', T), '2026-12-08');
});

test('no value says empty, numbers get commas', () => {
  assert.strictEqual(changeText({field: 'po_number', label: 'PO', old: null, new: '88213'}, T), 'PO empty to 88213');
  assert.strictEqual(changeText({field: 'total', label: 'Labels to encode', old: 1020, new: 1520}, T), 'Labels to encode 1,020 to 1,520');
});

test('an edit does not repeat the field names, but keeps what else it did', () => {
  const c = [{field: 'material'}], L = 'Acme 40121';
  assert.strictEqual(historyLine({kind: 'edited', message: 'Acme 40121: changed material', changes: c}, L), '');
  assert.strictEqual(historyLine({kind: 'edited', message: 'Acme 40121: changed material; Material counted has to be checked again', changes: c}, L), 'Material counted has to be checked again');
  assert.strictEqual(historyLine({kind: 'edited', message: 'Acme 40121: put back material', changes: c}, L), 'Put back material');
  assert.strictEqual(historyLine({kind: 'edited', message: 'Acme 40121: changed material', changes: []}, L), 'Changed material');
  assert.strictEqual(historyLine({kind: 'status', message: 'Acme 40121 set to Complete'}, L), 'Set to Complete');
});
