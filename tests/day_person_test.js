// When a PC asks who is on it, and which of a person's settings are sent (static/day-person.js).
const test = require('node:test');
const assert = require('node:assert');
const fs = require('node:fs');
const path = require('node:path');

const js = fs.readFileSync(path.join(__dirname, '..', 'static', 'day-person.js'), 'utf8');
const m = js.match(/\/\* day-logic:start[^\n]*\n([\s\S]*?)\/\* day-logic:end \*\//);
assert.ok(m, 'day-logic markers not found in static/day-person.js');
const {dayDue, dayChanges, dayNames, dayMatch} = new Function(m[1] + '; return {dayDue, dayChanges, dayNames, dayMatch};')();
const HOUR = 3600e3, now = 1e12;
const due = (day, idleHours, always = false) => dayDue({day, used: now - idleHours * HOUR, always}, '2026-12-30', now);

test('a PC that never asked, or was left overnight, asks', () => {
  assert.strictEqual(due('', 0), true);
  assert.strictEqual(due('2026-12-29', 12), true);
});
test('once a day is enough, and nobody is asked in the middle of a night shift', () => {
  assert.strictEqual(due('2026-12-30', 9), false);
  assert.strictEqual(due('2026-12-29', 0.5), false);
});
test('a PC only one person uses is never asked', () => assert.strictEqual(due('2026-12-29', 12, true), false));
test('a clock that was set back does not stop the question', () => assert.strictEqual(due('2026-12-29', -5), true));

test('only what changed is sent, and a setting that went back to usual is taken off', () => {
  assert.deepStrictEqual(dayChanges({a: '1', b: '2'}, {a: '1', b: '3', c: '4'}), {b: '2', c: null});
  assert.deepStrictEqual(dayChanges({a: '1'}, {a: '1'}), {});
});
test('the last person comes first, once', () => {
  assert.deepStrictEqual(dayNames(['Ann', 'Priya', 'Sam'], 'priya'), ['Priya', 'Ann', 'Sam']);
  assert.deepStrictEqual(dayNames(['Ann'], 'Lee'), ['Lee', 'Ann']);
  assert.deepStrictEqual(dayNames(['Ann'], ''), ['Ann']);
});
test('a typed name takes the spelling of the list', () => {
  assert.strictEqual(dayMatch('  sam ', ['Ann', 'Sam']), 'Sam');
  assert.strictEqual(dayMatch('New  Person', ['Ann']), 'New Person');
  assert.strictEqual(dayMatch('  ', ['Ann']), '');
});
