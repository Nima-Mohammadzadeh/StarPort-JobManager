// The Inventory page (templates/index.html): a reload never takes away what is being typed.
const test = require('node:test');
const assert = require('node:assert');
const fs = require('node:fs');
const path = require('node:path');

const html = fs.readFileSync(path.join(__dirname, '..', 'templates', 'index.html'), 'utf8').replace(/\r\n/g, '\n');
function source(start) {
  const m = html.match(new RegExp(`\\n(${start}[\\s\\S]*?\\n\\})\\n`));
  assert.ok(m, start + ' not found in templates/index.html');
  return m[1];
}

test('a reload updates a count nobody is typing in, and leaves a half-typed one', () => {
  const fill = new Function(source('function invFill\\(inp, value\\)') + ' return invFill;')();
  const clean = {value: '4', defaultValue: '4'}, typed = {value: '12', defaultValue: '4'}, unset = {value: '3', defaultValue: '3'};
  fill(clean, 6); fill(typed, 6); fill(unset, null);
  assert.deepStrictEqual(clean, {value: '6', defaultValue: '6'});
  assert.deepStrictEqual(typed, {value: '12', defaultValue: '4'});
  assert.deepStrictEqual(unset, {value: '', defaultValue: ''});     // no reorder point: an empty box, not "null"
});

test('a reload leaves a number box that holds something unfinished, like "1e"', () => {
  const fill = new Function(source('function invFill\\(inp, value\\)') + ' return invFill;')();
  const bad = {value: '', defaultValue: '', validity: {badInput: true}};
  fill(bad, 6);
  assert.deepStrictEqual([bad.value, bad.defaultValue], ['', '']);
});

test('an unfinished number is never sent: the saved figure comes back', async () => {
  for (const [field, saved] of [['reorder_at', '4'], ['on_hand', '']]) {
    const sent = [], said = [];
    const save = new Function('invPost', 'toast', 'loadInventory', source('async function invSave\\(inp\\)') + ' return invSave;')(
      (...a) => sent.push(a), (msg, bad) => said.push(bad), () => {});
    const inp = {value: '', defaultValue: saved, validity: {badInput: true}, dataset: {f: field}, closest: () => ({})};
    await save(inp);
    assert.deepStrictEqual([sent, said, inp.value], [[], [true], saved]);
  }
});

/* The stamp doesn't cover stock, so the open page asks for itself. */
async function polled({onPage, dialog}) {
  let loads = 0;
  const $ = s => ({textContent: '', className: '', open: false,
    classList: {contains: () => onPage && s === '#v-inventory'}});
  const nothing = () => {};
  const run = new Function('$', 'api', 'document', 'loadInventory', 'showUpdateAlert', 'showSerialStatus', 'showBackupStatus', 'proofsOpenCount',
    "let STAMP = 's', NOTED = null; " + source('async function poll\\(\\)') + ' return poll;')(
    $, async () => ({stamp: 's'}), {querySelector: () => dialog ? {} : null}, () => loads++, nothing, nothing, nothing, nothing);
  await run();
  return loads;
}
test('the open Inventory page reloads on every poll, unless a dialog is open', async () => {
  assert.strictEqual(await polled({onPage: true}), 1);
  assert.strictEqual(await polled({onPage: true, dialog: true}), 0);
  assert.strictEqual(await polled({onPage: false}), 0);
});
