// Tests for the logic of the Due date calendar (static/calendar.js).
const test = require('node:test');
const assert = require('node:assert');
const fs = require('node:fs');
const path = require('node:path');

const read = (...p) => fs.readFileSync(path.join(__dirname, '..', ...p), 'utf8');
const page = read('templates', 'index.html');
const part = (src, re, what) => { const m = src.match(re); assert.ok(m, what + ' not found'); return m[0]; };
const code = part(page, /function localIso[\s\S]*?\n}/, 'localIso') + part(page, /function dueIso[\s\S]*?\n}/, 'dueIso')
  + part(read('static', 'calendar.js'), /\/\* calendar-logic:start \*\/[\s\S]*?\/\* calendar-logic:end \*\//, 'calendar-logic markers');
const {calAdd, calMonday, calDue, calWeek} = new Function(code + '; return {calAdd, calMonday, calDue, calWeek};')();
const job = (id, due_date, o = {}) => ({id, job_ticket: String(id), status: 'Pending', quantity: 1000, due_date, ...o});
const ids = l => l.map(j => j.id);

test('days are counted on the calendar, across a clock change, a month and a year', () => {
  assert.strictEqual(calAdd('2026-10-31', 1), '2026-11-01');
  assert.strictEqual(calAdd('2026-11-01', 1), '2026-11-02');
  assert.strictEqual(calAdd('2027-03-15', -7), '2027-03-08');
  assert.strictEqual(calAdd('2026-12-28', 7), '2027-01-04');
  assert.strictEqual(calMonday('2027-01-03'), '2026-12-28');      // Sunday belongs to the week before it
  assert.strictEqual(calMonday('2026-12-28'), '2026-12-28');
});
test('both ways a due date is stored are read, and anything else counts as no date', () => {
  assert.strictEqual(calDue({due_date: '12/31/26'}), '2026-12-31');
  assert.strictEqual(calDue({due_date: '2026-12-31'}), '2026-12-31');
  ['ASAP', '13/45/26', '2026-02-30', '', null, undefined].forEach(d => assert.strictEqual(calDue({due_date: d}), null, String(d)));
});
test('jobs sit on their day, and late or undated open jobs are never lost', () => {
  const w = calWeek([job(1, '2026-12-28'), job(2, '12/30/26'), job(3, '2026-12-20'), job(4, 'ASAP'), job(5, null), job(6, '2027-01-08'),
    job(7, '2026-12-20', {status: 'Complete'}), job(8, null, {status: 'Complete'}), job(9, '2026-12-30', {status: 'Cancelled'})], '2026-12-28', '2026-12-29');
  assert.deepStrictEqual(w.days.map(d => ids(d.jobs)), [[1], [], [2], [], []]);
  assert.deepStrictEqual(ids(w.late), [3]);                        // job 1 is late too, but its own day is on screen
  assert.deepStrictEqual(ids(w.none), [4, 5]);
  const next = calWeek([job(1, '2026-12-28')], '2027-01-04', '2026-12-29');
  assert.deepStrictEqual(ids(next.late), [1]);
});
test('a weekend day shows only when something is due then, or it is today', () => {
  const n = (jobs, today) => calWeek(jobs, '2026-12-28', today).days.map(d => d.iso.slice(8));
  assert.deepStrictEqual(n([], '2026-12-29').length, 5);
  assert.deepStrictEqual(n([job(1, '2027-01-03')], '2026-12-29').slice(4), ['01', '03']);
  assert.deepStrictEqual(n([], '2027-01-02').slice(4), ['01', '02']);
});
test('a day adds up its open jobs, priority first and finished jobs last', () => {
  const d = calWeek([job(1, '2026-12-28', {status: 'Complete', quantity: 9000}), job(12, '2026-12-28'), job(3, '2026-12-28', {quantity: null}),
    job(20, '2026-12-28', {priority_rank: 1, quantity: 2000, roll_qty: 2040, roll_done_qty: 1020})], '2026-12-28', '2026-12-28').days[0];
  assert.deepStrictEqual(ids(d.jobs), [20, 3, 12, 1]);
  assert.deepStrictEqual([d.open.length, d.labels, d.done], [3, 3000, 1000]);
});
