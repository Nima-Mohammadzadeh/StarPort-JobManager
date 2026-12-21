// Tests for the database guide helpers inside templates/index.html.
const test = require('node:test');
const assert = require('node:assert');
const fs = require('node:fs');
const path = require('node:path');

const html = fs.readFileSync(path.join(__dirname, '..', 'templates', 'index.html'), 'utf8');
const m = html.match(/\/\* db-guide-logic:start \*\/([\s\S]*?)\/\* db-guide-logic:end \*\//);
assert.ok(m, 'db-guide-logic markers not found in templates/index.html');
const {dbState, dbFile, dbFileWords, dbRowBadge, dbRollLines, dbRollSwitch} =
  new Function(m[1] + '; return {dbState, dbFile, dbFileWords, dbRowBadge, dbRollLines, dbRollSwitch};')();

const G = {
  multi: true,
  files: [{key: 'O:1', label: 'DB 1', short: 'DB1', name: 'X_DB1.xlsx'}, {key: 'O:2', label: 'DB 2', short: 'DB2', name: null}],
  rolls: {'1': [{key: 'O:1', from: 1, to: 200, at: 1, count: 200}],
          '2': [{key: 'O:1', from: 201, to: 300, at: 1, count: 100}, {key: 'O:2', from: 1, to: 100, at: 101, count: 100}],
          '3': [{key: 'O:2', from: 101, to: 300, at: 1, count: 200}]},
  changes: [{roll_number: 2, at: 101, inside: true, to_key: 'O:2'}],
  switches: [{roll_number: 2, at: 101, key: 'O:2'}],
};

test('every state has a glyph and a word, not colour alone', () => {
  for (const s of ['ok', 'soon', 'action', 'error']) { const x = dbState(s); assert.ok(x.glyph && x.word); }
  assert.deepStrictEqual(dbState('nope'), dbState('ok'));
});
test('file words include the file name when known', () => {
  assert.strictEqual(dbFileWords(dbFile(G, 'O:1')), 'DB 1 (X_DB1.xlsx)');
  assert.strictEqual(dbFileWords(dbFile(G, 'O:2')), 'DB 2');
  assert.strictEqual(dbFile(G, 'O:9'), null);
});
test('row badge marks a switch inside a roll', () => {
  const b = dbRowBadge(G, 2);
  assert.strictEqual(b.cross, true); assert.match(b.text, /DB2 @101/);
  assert.strictEqual(dbRowBadge(G, 1), null);
});
test('row badge marks a roll that starts a new file', () => {
  const g = {...G, changes: [{roll_number: 3, at: 1, inside: false, to_key: 'O:2'}]};
  const b = dbRowBadge(g, 3);
  assert.strictEqual(b.cross, false); assert.match(b.title, /starts DB 2/);
});
test('no badges on a one-file job', () => {
  assert.strictEqual(dbRowBadge({...G, multi: false}, 2), null);
  assert.strictEqual(dbRowBadge(null, 2), null);
});
test('roll lines show where the switch happens', () => {
  const l = dbRollLines(G, 2);
  assert.strictEqual(l.length, 2);
  assert.strictEqual(l[0].switchAt, null); assert.strictEqual(l[1].switchAt, 101);
  assert.deepStrictEqual([l[1].from, l[1].to], [1, 100]);
  assert.deepStrictEqual(dbRollLines(G, 9), []);
});
test('switch waiting on a roll', () => {
  assert.strictEqual(dbRollSwitch(G, 2).at, 101);
  assert.strictEqual(dbRollSwitch(G, 1), null);
});
