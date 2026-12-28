// Tests for the roll tracker row logic inside templates/index.html.
const test = require('node:test');
const assert = require('node:assert');
const fs = require('node:fs');
const path = require('node:path');

const html = fs.readFileSync(path.join(__dirname, '..', 'templates', 'index.html'), 'utf8');
const m = html.match(/\/\* roll-tracker-logic:start \*\/([\s\S]*?)\/\* roll-tracker-logic:end \*\//);
assert.ok(m, 'roll-tracker-logic markers not found in templates/index.html');
const {rtRowAction, rtNeedText, rtEpcTail, rtNextOpen, rtDefaultName, rtPick, rtGroups, rtGroupPath, rtGroupOpen, rtStopText, rtMinutes, rtLoadAsk, rtLoadLines} =
  new Function(m[1] + '; return {rtRowAction, rtNeedText, rtEpcTail, rtNextOpen, rtDefaultName, rtPick, rtGroups, rtGroupPath, rtGroupOpen, rtStopText, rtMinutes, rtLoadAsk, rtLoadLines};')();

test('pending with nothing picked needs printer and name', () => {
  assert.deepStrictEqual(rtRowAction('pending', {}, true), {kind: 'start', ready: false, missing: {printer: true, name: true}});
});
test('pending with printer and name is ready', () => {
  assert.strictEqual(rtRowAction('pending', {printer: 'P1', name: 'Sam'}, true).ready, true);
});
test('names off: printer alone is ready', () => {
  const a = rtRowAction('pending', {printer: 'P1'}, false);
  assert.strictEqual(a.ready, true); assert.strictEqual(a.missing.name, false);
});
test('running needs only a name', () => {
  assert.deepStrictEqual(rtRowAction('running', {}, true), {kind: 'complete', ready: false, missing: {printer: false, name: true}});
  assert.strictEqual(rtRowAction('running', {name: 'Sam'}, true).ready, true);
});
test('done has no action', () => {
  const a = rtRowAction('done', {}, true);
  assert.strictEqual(a.kind, null); assert.strictEqual(a.ready, false);
});
test('a lined-up roll starts with its printer picked, until someone picks another or none', () => {
  assert.strictEqual(rtPick(undefined, 'Sam', 'P2').printer, 'P2');
  assert.strictEqual(rtPick({printer: 'P1'}, 'Sam', 'P2').printer, 'P1');
  assert.strictEqual(rtPick({printer: ''}, 'Sam', 'P2').printer, '');
  assert.strictEqual(rtPick({}, 'Sam', null).printer, undefined);
});
test('rtNeedText wording', () => {
  assert.strictEqual(rtNeedText(9, {printer: true, name: true}), 'Roll 9: pick a printer and your name first.');
  assert.strictEqual(rtNeedText(9, {printer: false, name: true}), 'Roll 9: pick your name first.');
  assert.strictEqual(rtNeedText(9, {printer: true, name: false}), 'Roll 9: pick a printer first.');
});
test('rtEpcTail', () => {
  assert.strictEqual(rtEpcTail('30340533AC3C9B060DB9EA99', '30340533AC3C9B060DBA2530'), '9EA99\u2013A2530');
  assert.strictEqual(rtEpcTail('', ''), '\u2014');
  assert.strictEqual(rtEpcTail('ABCDEF', ''), '\u2014');
});
test('rtNextOpen', () => {
  const rolls = [1, 2, 3, 4].map(n => ({roll_number: n}));
  const done = new Set([1, 2]);
  const f = r => done.has(r.roll_number);
  assert.strictEqual(rtNextOpen(rolls, 3, f), 4);
  done.add(4);
  assert.strictEqual(rtNextOpen(rolls, 3, f), null);
  done.delete(4); done.delete(1);
  assert.strictEqual(rtNextOpen(rolls, 4, f), 1);
});

test('rtDefaultName offers this PC\'s name only when it is on the encoder list', () => {
  assert.strictEqual(rtDefaultName('sam ', ['Sam', 'Priya']), 'Sam');
  assert.strictEqual(rtDefaultName('Nima', ['Sam', 'Priya']), '');
  assert.strictEqual(rtDefaultName('', ['Sam']), '');
  assert.strictEqual(rtDefaultName('Sam', []), '');
});
test('rtPick fills the name only when the row has no name choice yet', () => {
  assert.deepStrictEqual(rtPick(undefined, 'Sam'), {name: 'Sam'});
  assert.deepStrictEqual(rtPick({printer: 'P1'}, 'Sam'), {printer: 'P1', name: 'Sam'});
  assert.deepStrictEqual(rtPick({name: 'Priya'}, 'Sam'), {name: 'Priya'});
  assert.deepStrictEqual(rtPick({name: ''}, 'Sam'), {name: ''});   // cleared on purpose: stays cleared
  assert.strictEqual(rtRowAction('running', rtPick({}, 'Sam'), true).ready, true);
});

const mk = (n, from = 1) => Array.from({length: n}, (_, i) => ({roll_number: from + i}));
const span = g => `${g.kind} ${g.rolls[0].roll_number}-${g.rolls[g.rolls.length - 1].roll_number}`;
test('rtGroups: one file keeps today\'s layout up to 100 rolls', () => {
  assert.strictEqual(rtGroups(mk(10), () => 'DB1'), null);
  assert.deepStrictEqual(rtGroups(mk(25), () => 'DB1').map(span), ['ten 1-10', 'ten 11-20', 'ten 21-25']);
  assert.strictEqual(rtGroups(mk(100), () => 'DB1').length, 10);
});
test('rtGroups: one file over 100 rolls folds into hundreds, then tens', () => {
  const g = rtGroups(mk(101), () => 'DB1');
  assert.deepStrictEqual(g.map(span), ['hundred 1-100', 'hundred 101-101']);
  assert.strictEqual(g[0].kids.length, 10);
  assert.strictEqual(g[1].kids, null);
});
test('rtGroups: a split job has one section per file, at any size', () => {
  const g = rtGroups(mk(6), r => r.roll_number <= 3 ? 'DB1' : 'DB2');
  assert.deepStrictEqual(g.map(x => [x.file, span(x), x.kids]), [['DB1', 'file 1-3', null], ['DB2', 'file 4-6', null]]);
});
test('rtGroups: a ten that covers two files is split between them, with its own key in each', () => {
  const g = rtGroups(mk(30), r => r.roll_number <= 15 ? 'DB1' : 'DB2');
  assert.deepStrictEqual(g[0].kids.map(span), ['ten 1-10', 'ten 11-15']);
  assert.deepStrictEqual(g[1].kids.map(span), ['ten 16-20', 'ten 21-30']);
  assert.notStrictEqual(g[0].kids[1].key, g[1].kids[0].key);
});
test('rtGroups: hundreds only inside a file that has more than 100 rolls', () => {
  const g = rtGroups(mk(250), r => r.roll_number <= 150 ? 'DB1' : 'DB2');
  assert.deepStrictEqual(g[0].kids.map(span), ['hundred 1-100', 'hundred 101-150']);
  assert.strictEqual(g[1].kids[0].kind, 'ten');
});
test('rtGroups: files that hold a single roll each get no sections', () => {
  assert.strictEqual(rtGroups(mk(8), r => 'DB' + r.roll_number), null);
  assert.strictEqual(rtGroups(mk(20), r => 'DB' + r.roll_number)[0].kind, 'ten');
});
test('rtGroups keeps every roll exactly once, in order', () => {
  const flat = gs => gs.flatMap(g => g.kids ? flat(g.kids) : g.rolls);
  assert.deepStrictEqual(flat(rtGroups(mk(437), r => 'DB' + Math.ceil(r.roll_number / 130))), mk(437));
});
test('rtGroupPath lists every group above a roll', () => {
  const g = rtGroups(mk(250), r => r.roll_number <= 150 ? 'DB1' : 'DB2');
  assert.strictEqual(rtGroupPath(g, 125).length, 3);
  assert.strictEqual(rtGroupPath(g, 160).length, 2);
  assert.deepStrictEqual(rtGroupPath(null, 1), []);
});
test('rtGroupOpen: big jobs open only what is running or selected', () => {
  const st = s => () => s, ten = mk(10);
  assert.strictEqual(rtGroupOpen(ten, st('pending'), 50, true), false);
  assert.strictEqual(rtGroupOpen(ten, st('pending'), 5, true), true);
  assert.strictEqual(rtGroupOpen(ten, r => r.roll_number === 3 ? 'running' : 'done', 50, true), true);
  assert.strictEqual(rtGroupOpen(ten, st('pending'), 50, false), true);
  assert.strictEqual(rtGroupOpen(ten, st('done'), 50, false), false);
});

test('rtStopText: reason and damaged labels, either one or neither', () => {
  assert.strictEqual(rtStopText({reason: 'Label jam', damaged: 1200}), 'Label jam \u00b7 1,200 damaged');
  assert.strictEqual(rtStopText({reason: 'End of day', damaged: 0}), 'End of day');
  assert.strictEqual(rtStopText({reason: null, damaged: null}), '');
});
test('rtMinutes', () => {
  assert.deepStrictEqual([0, 59, 60, 135].map(rtMinutes), ['0 min', '59 min', '1 h', '2 h 15 min']);
});

test('rtLoadAsk words the question for a start and for a switch', () => {
  const a = rtLoadAsk({kind: 'start', label: 'DB2', printer: 'P1', roll_number: 5, from: 1, to: 1500, had: 'DB1'}, '123_DB2.xlsx');
  assert.strictEqual(a.title, 'Load DB2 on P1'); assert.strictEqual(a.ok, 'DB2 is loaded');
  assert.strictEqual(a.text, 'Roll 5 prints records 1\u20131,500 of DB2 (123_DB2.xlsx). P1 last had DB1.');
  const b = rtLoadAsk({kind: 'switch', label: 'DB2', roll_number: 4, from: 1, to: 100, at: 201, had: 'DB1'});
  assert.strictEqual(b.ok, 'Yes, I switched to DB2');
  assert.strictEqual(b.text, 'Roll 4 starts in DB1 and ends in DB2. From label 201 on, it should be records 1\u2013100 of DB2.');
});
test('rtLoadLines puts what needs doing first', () => {
  const l = [['ok', 1], ['switch', 2], ['soon', 3], ['check', 4], ['check', 3]].map(([state, roll_number]) => ({state, roll_number}));
  assert.deepStrictEqual(rtLoadLines(l).map(x => x.state + x.roll_number), ['check3', 'check4', 'switch2', 'soon3', 'ok1']);
});
