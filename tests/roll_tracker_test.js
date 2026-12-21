// Tests for the roll tracker row logic inside templates/index.html.
const test = require('node:test');
const assert = require('node:assert');
const fs = require('node:fs');
const path = require('node:path');

const html = fs.readFileSync(path.join(__dirname, '..', 'templates', 'index.html'), 'utf8');
const m = html.match(/\/\* roll-tracker-logic:start \*\/([\s\S]*?)\/\* roll-tracker-logic:end \*\//);
assert.ok(m, 'roll-tracker-logic markers not found in templates/index.html');
const {rtRowAction, rtNeedText, rtEpcTail, rtNextOpen, rtCarryPrinter, rtDefaultName, rtPick} =
  new Function(m[1] + '; return {rtRowAction, rtNeedText, rtEpcTail, rtNextOpen, rtCarryPrinter, rtDefaultName, rtPick};')();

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

test('rtCarryPrinter: the next pending roll gets the finished roll\'s printer', () => {
  assert.deepStrictEqual(rtCarryPrinter('P4', 'pending', {}), {printer: 'P4'});
  assert.deepStrictEqual(rtCarryPrinter('P4', 'pending', {name: 'Sam'}), {name: 'Sam', printer: 'P4'});
});
test('rtCarryPrinter: never overrides a pick, a running roll, or no printer', () => {
  assert.strictEqual(rtCarryPrinter('P4', 'pending', {printer: 'P2'}), null);
  assert.strictEqual(rtCarryPrinter('P4', 'running', {}), null);
  assert.strictEqual(rtCarryPrinter('P4', 'paused', {}), null);
  assert.strictEqual(rtCarryPrinter('', 'pending', {}), null);
  assert.strictEqual(rtCarryPrinter(null, 'pending', undefined), null);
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
