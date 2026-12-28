// The New job ribbon estimate must match ribbon.estimate (tests/test_ribbon_stock.py checks the same numbers).
const test = require('node:test');
const assert = require('node:assert');
const fs = require('node:fs');
const path = require('node:path');

const html = fs.readFileSync(path.join(__dirname, '..', 'templates', 'index.html'), 'utf8').replace(/\r\n/g, '\n');
const m = html.match(/\/\* ribbon-use:start \*\/([\s\S]*?)\/\* ribbon-use:end \*\//);
assert.ok(m, 'ribbon-use markers not found in templates/index.html');
const {ribbonUse} = new Function(m[1] + '; return {ribbonUse};')();
const META = {settings: {ribbon_roll_m: 450, ribbon_gap_in: 0.125, ribbon_waste_pct: 0}, colored_ribbons: [{name: 'H-GLD-80-Z', roll_m: 300}]};

test('labels times label length plus the gap, over the roll length', () => {
  assert.deepStrictEqual(ribbonUse('AWXFH', '4 x 2', 10000, 'Care label', META), {rolls: '1.20', pull: 2});
});
test('hang tags have no gap', () => {
  assert.deepStrictEqual(ribbonUse('AWXFH', '4 x 2', 10000, 'Hang tag RFID', META), {rolls: '1.13', pull: 2});
});
test('a colored ribbon uses its own roll length', () => {
  assert.deepStrictEqual(ribbonUse('h-gld-80-z', '4 x 2', 10000, '', META), {rolls: '1.80', pull: 2});
});
test('nothing without a ribbon, a quantity or a label length', () => {
  assert.strictEqual(ribbonUse('', '4 x 2', 100, '', META), null);
  assert.strictEqual(ribbonUse('AWXFH', '4', 100, '', META), null);
  assert.strictEqual(ribbonUse('AWXFH', '4 x 2', 0, '', META), null);
});

// ── the Inventory page and signing out ──────────────────────────────────────
function source(start) {
  const m = html.match(new RegExp(`\\n(${start}[\\s\\S]*?\\n\\})\\n`));
  assert.ok(m, start + ' not found in templates/index.html');
  return m[1];
}

function page(ME, onPage) {
  const els = {}, calls = [];
  const $ = s => els[s] || (els[s] = {hidden: false, title: '', textContent: s, innerHTML: s, value: s,
    classList: {contains: () => onPage && s === '#v-inventory'}, setAttribute: () => {}});
  const run = new Function('ME', '$', 'document', 'showView', 'closeOv',
    'let RINV = [1], RINV_MOVE = {}, RINV_SEQ = 0; ' + source('function dropInventory\\(\\)') + '\n' + source('function onSignInChange\\(\\)')
    + ' onSignInChange(); return {RINV, RINV_MOVE, RINV_SEQ};');
  const state = run(ME, $, {querySelectorAll: () => []}, v => calls.push('view ' + v), id => calls.push('close ' + id));
  return {els, calls, state};
}

test('signing out on the Inventory page leaves it and drops every count', () => {
  const p = page(null, true);
  assert.deepStrictEqual(p.calls, ['close ov-rinv', 'view jobs']);
  assert.deepStrictEqual(p.state, {RINV: null, RINV_MOVE: null, RINV_SEQ: 1});
  assert.strictEqual(p.els['#rinv'].innerHTML, '');
  for (const s of ['#ri-title', '#ri-sub', '#ri-msg']) assert.strictEqual(p.els[s].textContent, '', s);
});
test('signing out elsewhere drops the data and stays put', () => {
  assert.deepStrictEqual(page(null, false).calls, ['close ov-rinv']);
});
test('signing in keeps what is there', () => {
  const p = page('Kim', true);
  assert.deepStrictEqual(p.calls, []);
  assert.deepStrictEqual(p.state.RINV, [1]);
});

test('a 401 from an inventory call signs the page out', async () => {
  for (const status of [401, 500]) {
    const out = [];
    const fail = Object.assign(new Error('no'), {status});
    const run = new Function('setMe', 'toast', source('function rinvLost\\(e\\)') + ' return rinvLost;')(n => out.push(n), () => {});
    assert.strictEqual(run(fail), status === 401);
    assert.deepStrictEqual(out, status === 401 ? [null] : []);
  }
});
