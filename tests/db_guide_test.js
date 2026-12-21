// Tests for the database guide helpers inside static/js/app.js.
const test = require('node:test');
const assert = require('node:assert');
const fs = require('node:fs');
const path = require('node:path');

const html = fs.readFileSync(path.join(__dirname, '..', 'static', 'js', 'app.js'), 'utf8');
const m = html.match(/\/\* db-guide-logic:start \*\/([\s\S]*?)\/\* db-guide-logic:end \*\//);
assert.ok(m, 'db-guide-logic markers not found in static/js/app.js');
const {dbState, dbFile, dbFileWords, dbRowBadge, dbRollLines, dbRollSwitch, dbTiles, dbTileState} =
  new Function(m[1] + '; return {dbState, dbFile, dbFileWords, dbRowBadge, dbRollLines, dbRollSwitch, dbTiles, dbTileState};')();

const G = {
  multi: true,
  files: [{key: 'O:1', label: 'DB 1', short: 'DB1', name: 'X_DB1.xlsx'}, {key: 'O:2', label: 'DB 2', short: 'DB2', name: null}],
  rolls: {'1': [{key: 'O:1', from: 1, to: 200, at: 1, count: 200}],
          '2': [{key: 'O:1', from: 201, to: 300, at: 1, count: 100}, {key: 'O:2', from: 1, to: 100, at: 101, count: 100}],
          '3': [{key: 'O:2', from: 101, to: 300, at: 1, count: 200}]},
  changes: [{roll_number: 2, at: 101, inside: true, to_key: 'O:2'}],
  switches: [{roll_number: 2, at: 101, key: 'O:2'}],
};

test('every state has its own word, not colour alone', () => {
  const words = ['ok', 'soon', 'action', 'error'].map(s => dbState(s).word);
  assert.ok(words.every(Boolean)); assert.strictEqual(new Set(words).size, 4);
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

const many = (n, at, extra = {}) => ({current: {key: 'O:' + at}, files: Array.from({length: n}, (_, i) => (
  {key: 'O:' + (i + 1), state: i + 1 < at ? 'done' : i + 1 === at ? 'active' : 'waiting', ...(extra[i + 1] || {})}))});
const keys = t => t.list.map(f => f.key);
test('a short job shows every database', () => {
  const t = dbTiles(many(6, 2), false);
  assert.strictEqual(t.list.length, 6); assert.strictEqual(t.before + t.after, 0);
});
test('a long job shows the one in use and the next two, and counts the rest', () => {
  const t = dbTiles(many(20, 8), false);
  assert.deepStrictEqual([t.before, keys(t), t.after], [7, ['O:8', 'O:9', 'O:10'], 10]);
  const end = dbTiles(many(20, 20), false);
  assert.deepStrictEqual([end.before, keys(end), end.after], [17, ['O:18', 'O:19', 'O:20'], 0]);
  assert.strictEqual(dbTiles(many(20, 8), true).list.length, 20);
});
test('a missing database is never hidden behind the count', () => {
  const t = dbTiles(many(20, 8, {15: {missing: true}}), false);
  assert.ok(keys(t).includes('O:15'));
  assert.strictEqual(t.before + t.list.length + t.after, 20);
});
test('the word on each database', () => {
  const g = {...many(4, 2, {2: {printing: true}, 4: {missing: true}}), next: {to_key: 'O:3'}};
  assert.deepStrictEqual(g.files.map(f => dbTileState(g, f).word), ['Done', 'In use', 'Next', 'Missing']);
  assert.strictEqual(dbTileState(many(2, 1), many(2, 1).files[0]).word, 'Load first');
});
test('a roll that starts one database and switches to the next names both', () => {
  const g = {...G, changes: [{roll_number: 3, at: 1, inside: false, to_key: 'O:1'}, {roll_number: 3, at: 1001, inside: true, to_key: 'O:2'}]};
  assert.strictEqual(dbRowBadge(g, 3).line, 'Load DB 1 before roll 3, then switch to DB 2 at label 1,001');
  assert.strictEqual(dbRowBadge(G, 2).line, 'Switch to DB 2 at label 101 of roll 2');
});
