// Tests for the Settings > Changes list and for saving only what was changed (static/setting-changes.js).
const test = require('node:test');
const assert = require('node:assert');
const fs = require('node:fs');
const path = require('node:path');

const js = fs.readFileSync(path.join(__dirname, '..', 'static', 'setting-changes.js'), 'utf8');
const m = js.match(/\/\* setting-changes-logic:start[^]*?\*\/([^]*?)\/\* setting-changes-logic:end \*\//);
assert.ok(m, 'setting-changes-logic markers not found in static/setting-changes.js');
const {settingParts, changedSettings} = new Function(m[1] + '; return {settingParts, changedSettings};')();
const words = c => settingParts(c).map(p => p[0]).join('');

test('one value says old to new', () => {
  assert.strictEqual(words({old: '2', new: '5'}), '2 to 5');
  assert.strictEqual(words({old: true, new: false}), 'On to Off');
  assert.strictEqual(words({old: '', new: 'D:\\x'}), 'not set to D:\\x');
  assert.strictEqual(words({old: 0, new: 32}), '0 to 32');
});
test('a list says which names came and went', () => {
  const l = (o, n) => words({list: true, old: o, new: n});
  assert.strictEqual(l('P1\nP2', 'P1\nP2\nP3'), 'added P3');
  assert.strictEqual(l('P1\nP2', 'P1'), 'removed P2');
  assert.strictEqual(l('P1\nP2\nP3', 'P1\nP2\nZT411'), 'P3 to ZT411');
  assert.strictEqual(l('P1\nP2', 'P2\nP3'), 'added P3, removed P1');
  assert.strictEqual(l('P1\nP2', 'P2\nP1'), 'put in another order');
  assert.strictEqual(l('', 'Sam'), 'added Sam');
});
test('closed days are named with their dates', () => {
  const xmas = {from: '2026-12-25', to: '2026-12-25', name: 'Christmas'}, shut = {from: '2027-07-01', to: '2027-07-05', name: ''};
  assert.strictEqual(words({list: true, old: [xmas], new: [xmas, shut]}), 'added (closed, 2027-07-01 to 2027-07-05)');
  assert.strictEqual(words({list: true, old: JSON.stringify([xmas]), new: '[]'}), 'removed Christmas (closed, 2026-12-25)');
  const late = {from: '2027-01-09', to: '2027-01-09', name: 'Big order', kind: 'overtime', shift: 'night'};
  assert.strictEqual(words({list: true, old: [], new: [late]}), 'added Big order (overtime, night shift, 2027-01-09)');
  assert.strictEqual(words({list: true, old: [late], new: [{...late, shift: 'day'}]}), 'Big order (overtime, night shift, 2027-01-09) to Big order (overtime, day shift, 2027-01-09)');
});
test('a hidden value is never in the words', () => {
  assert.ok(!words({hidden: true, old: 'abc', new: 'def'}).match(/abc|def/));
});
test('a save sends only what was changed on this screen', () => {
  const shown = {a: true, b: '5', c: 32, d: 'x\ny', e: ''};
  assert.deepStrictEqual(changedSettings({a: true, b: '5', c: '32', d: 'x\ny\n', e: ''}, shown), {});
  assert.deepStrictEqual(changedSettings({a: false, b: 6, c: '32'}, shown), {a: false, b: 6});
  assert.deepStrictEqual(changedSettings({a: '1'}, shown), {});
  assert.deepStrictEqual(changedSettings({z: 1}, shown), {z: 1});
  assert.deepStrictEqual(changedSettings({a: true}, null), {a: true});
});
