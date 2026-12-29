// Tests for "someone else has this job open" (static/job-open.js).
const test = require('node:test');
const assert = require('node:assert');
const fs = require('node:fs');
const path = require('node:path');

const js = fs.readFileSync(path.join(__dirname, '..', 'static', 'job-open.js'), 'utf8');
const m = js.match(/\/\* who-logic:start[\s\S]*?\*\/([\s\S]*?)\/\* who-logic:end \*\//);
assert.ok(m, 'who-logic markers not found in static/job-open.js');
const {whoText, whoMerge} = new Function(m[1] + '; return {whoText, whoMerge};')();
const p = (name, doing = 'open') => ({name, doing});

test('nobody else, nothing said', () => assert.strictEqual(whoText([], 'Brett'), ''));
test('one line that reads as a sentence, the one editing first', () => {
  assert.strictEqual(whoText([p('Sam')], ''), 'Sam has this job open.');
  assert.strictEqual(whoText([p('Sam'), p('Dana', 'editing')], ''), 'Dana is editing this job now. Sam has this job open.');
  assert.strictEqual(whoText([p('Sam', 'rolls'), p('Lee', 'rolls'), p('Kim', 'rolls')], ''), 'Sam, Lee and Kim are in Roll tracking on this job.');
});
test('a PC with no name set, and my own name on another PC', () => {
  assert.strictEqual(whoText([p('', 'editing')], ''), 'Another PC is editing this job now.');
  assert.strictEqual(whoText([p(''), p('')], ''), '2 other PCs have this job open.');
  assert.strictEqual(whoText([p('Sam'), p('Sam')], ''), 'Sam has this job open.');      // one person on two PCs
  assert.strictEqual(whoText([p('Brett')], 'Brett'), 'Brett (another PC) has this job open.');
});
test('only a box changed on both sides is left for the person to choose', () => {
  const start = {notes: 'a', due_date: '2026-12-30', po_number: '1', title: 't'};
  const typed = {notes: 'mine', due_date: '2026-12-30', po_number: '2', title: 'typed'};
  assert.deepStrictEqual(whoMerge(Object.keys(start), typed, start, {notes: 'theirs', due_date: '2027-01-05', po_number: '2'}), [
    {field: 'notes', was: 'a', now: 'theirs', mine: true},
    {field: 'due_date', was: '2026-12-30', now: '2027-01-05', mine: false},
    {field: 'po_number', was: '1', now: '2', mine: false}]);
});
