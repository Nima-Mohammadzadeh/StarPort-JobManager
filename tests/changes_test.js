// Tests for "what others changed while nobody was at this PC" (static/changes.js).
const test = require('node:test');
const assert = require('node:assert');
const fs = require('node:fs');
const path = require('node:path');

const js = fs.readFileSync(path.join(__dirname, '..', 'static', 'changes.js'), 'utf8');
const m = js.match(/\/\* changes-logic:start[^]*?\*\/([^]*?)\/\* changes-logic:end \*\//);
assert.ok(m, 'changes-logic markers not found in static/changes.js');
const {newsStep, newsWhen, newsText} = new Function(m[1] + '; return {newsStep, newsWhen, newsText};')();
const MIN = 60e3, HOUR = 60 * MIN, T = new Date(2026, 11, 29, 8, 0).getTime();

test('a new PC starts with nothing to show', () => {
  assert.deepStrictEqual(newsStep(null, [], T, T, 40), {seen: {id: 40, at: T}, spans: []});
});
test('while someone is here the mark follows the newest change', () => {
  const s = newsStep({id: 40, at: T - MIN}, [], T, T + MIN, 42);
  assert.deepStrictEqual(s, {seen: {id: 42, at: T}, spans: []});
});
test('a page left open keeps the mark where it was', () => {
  const seen = {id: 40, at: T};
  assert.deepStrictEqual(newsStep(seen, [], T, T + 5 * HOUR, 60), {seen, spans: []});
});
test('coming back after an hour lists what was written meanwhile', () => {
  const s = newsStep({id: 40, at: T - 15 * HOUR}, [], T, T, 60);
  assert.deepStrictEqual(s, {seen: {id: 60, at: T}, spans: [{from: 40, to: 60, at: T - 15 * HOUR, back: T}]});
  assert.strictEqual(newsStep({id: 40, at: T - 59 * MIN}, [], T, T, 60).spans.length, 0);
  assert.strictEqual(newsStep({id: 60, at: T - 15 * HOUR}, [], T, T, 60).spans.length, 0, 'nothing happened');
});
test('a list not cleared yet stays, and the next time away is added', () => {
  const old = {from: 40, to: 60, at: T - 30 * HOUR, back: T - 24 * HOUR};
  assert.deepStrictEqual(newsStep({id: 70, at: T - 15 * HOUR}, [old], T, T, 80).spans.map(s => [s.from, s.to]), [[40, 60], [70, 80]]);
  assert.deepStrictEqual(newsStep({id: 80, at: T}, [{...old, back: T - 8 * 24 * HOUR}], T, T, 80).spans, [], 'a week old');
});
test('a restored backup with fewer changes starts over', () => {
  const s = newsStep({id: 90, at: T - 15 * HOUR}, [{from: 40, to: 60, at: T - 30 * HOUR, back: T - 24 * HOUR}], T, T, 50);
  assert.deepStrictEqual(s, {seen: {id: 50, at: T}, spans: []});
});
test('when it was, in words', () => {
  assert.strictEqual(newsWhen(new Date(2026, 11, 29, 6, 5), T), 'today 06:05');
  assert.strictEqual(newsWhen(new Date(2026, 11, 28, 16, 40), T), 'yesterday 16:40');
  assert.strictEqual(newsWhen(new Date(2026, 11, 24, 16, 40), T), 'Thu 12/24 16:40');
});
test('the words for each sort of change', () => {
  const t = l => newsText({customer: 'Acme', who: 'Dana', jobs: [{}], ...l}, d => '01/15');
  assert.strictEqual(t({kind: 'new', jobs: [{}, {}, {}]}), '3 jobs for Acme by Dana');
  assert.strictEqual(t({kind: 'new', who: null}), 'Added for Acme');
  assert.strictEqual(t({kind: 'hold', hold: 'Material, waiting on Purchasing'}), 'Acme: Material, waiting on Purchasing (Dana)');
  assert.strictEqual(t({kind: 'due', due: '2027-01-15'}), 'Acme: now due 01/15 (Dana)');
  assert.strictEqual(t({kind: 'due', due: null}), 'Acme: due date removed (Dana)');
  assert.strictEqual(t({kind: 'done'}), 'Acme: completed by Dana');
});
