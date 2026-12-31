// Tests for the Who is on what screen's own rules (static/crew.js).
const test = require('node:test');
const assert = require('node:assert');
const fs = require('node:fs');
const path = require('node:path');

const js = fs.readFileSync(path.join(__dirname, '..', 'static', 'crew.js'), 'utf8');
const m = js.match(/\/\* crew-logic:start[^]*?\*\/([^]*?)\/\* crew-logic:end \*\//);
assert.ok(m, 'crew-logic markers not found in static/crew.js');
const {crNext, crWhen, crSplit, crEmpty} = new Function(m[1] + '; return {crNext, crWhen, crSplit, crEmpty};')();

const place = (name, o = {}) => ({place: 'printer', name, listed: true, people: [], now: [], next: [], ...o});
const board = (o = {}) => ({day: '2026-12-30', shift: 'day', today: '2026-12-30', now: null, calendar: {closed: false}, ...o});

test('the arrows go Day, Night, next Day, also over the new year', () => {
  assert.deepStrictEqual(crNext('2026-12-31', 'day', 1), {day: '2026-12-31', shift: 'night'});
  assert.deepStrictEqual(crNext('2026-12-31', 'night', 1), {day: '2027-01-01', shift: 'day'});
  assert.deepStrictEqual(crNext('2027-01-01', 'day', -1), {day: '2026-12-31', shift: 'night'});
  assert.deepStrictEqual(crNext('2027-01-01', 'night', -1), {day: '2027-01-01', shift: 'day'});
});
test('a shift is on now, to come or over', () => {
  const now = {day: '2026-12-30', shift: 'night'};
  assert.strictEqual(crWhen(board({now})), 'over');
  assert.strictEqual(crWhen(board({now, shift: 'night', today: '2026-12-31'})), 'now');       // after midnight
  assert.strictEqual(crWhen(board({now, day: '2026-12-31'})), 'later');
  assert.strictEqual(crWhen(board()), 'now');                                                // no start times entered
  assert.strictEqual(crWhen(board({day: '2026-12-29'})), 'over');
});
test('the places of the name on this PC come first', () => {
  const a = place('A', {people: [{name: 'Alex'}]}), b = place('B', {people: [{name: 'Jo'}, {name: 'Sam'}]}), c = place('C');
  const {mine, rest} = crSplit([a, b, c], n => n === 'Sam');
  assert.deepStrictEqual([mine, rest], [[b], [a, c]]);
});
test('an empty printer stands out, more so with rolls on it', () => {
  assert.deepStrictEqual(crEmpty(place('A'), board()), {text: 'Nobody yet', busy: false});
  assert.deepStrictEqual(crEmpty(place('A', {now: [{}], next: [{}, {}]}), board()), {text: 'Nobody yet, a roll on it and 2 rolls lined up', busy: true});
  assert.strictEqual(crEmpty(place('A', {now: [{}], next: [{}]}), board({day: '2026-12-31'})).text, 'Nobody yet, 1 roll lined up');
});
test('nobody is asked for on a closed or finished shift, on a printer that is gone, or off the printers', () => {
  assert.strictEqual(crEmpty(place('A'), board({calendar: {closed: true}})), null);
  assert.strictEqual(crEmpty(place('A'), board({day: '2026-12-29'})), null);
  assert.strictEqual(crEmpty(place('A', {listed: false}), board()), null);
  assert.strictEqual(crEmpty(place('Rewind', {place: 'rewind'}), board()), null);
  assert.strictEqual(crEmpty(place('A', {people: [{name: 'Sam'}]}), board()), null);
});
