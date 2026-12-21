// Tests for the Backups health card summary (templates/index.html).
const test = require('node:test');
const assert = require('node:assert');
const fs = require('node:fs');
const path = require('node:path');

const html = fs.readFileSync(path.join(__dirname, '..', 'templates', 'index.html'), 'utf8');
const m = html.match(/\/\* backups-logic:start \*\/([\s\S]*?)\/\* backups-logic:end \*\//);
assert.ok(m, 'backups-logic markers not found in templates/index.html');
const {bkSummary} = new Function(m[1] + '; return {bkSummary};')();

const base = {dir: 'Z:\\Backups', explicit: true, auto: true, interval_hours: 6, keep: 60, count: 3,
  newest: {file: 'backup_1.zip', size: '1.2 MB'}, age_text: '2 h ago', verify: null};
const ok = {level: 'ok', text: 'Backed up 2 h ago'};

test('title follows the level', () => {
  assert.strictEqual(bkSummary(base, ok, []).title, '✓ Backups are healthy');
  assert.strictEqual(bkSummary(base, {level: 'warn'}, []).title, '⚠ Backups need attention');
  assert.strictEqual(bkSummary(base, {level: 'bad'}, []).title, '✗ Backups are not safe');
  assert.strictEqual(bkSummary(base, {level: 'warn', text: 'Backups are on this PC only'}, []).title, '⚠ Backups are on this PC only');
  assert.strictEqual(bkSummary(base, {level: 'ok', text: 'Backed up 1 h ago'}, []).title, '✓ Backups are healthy');
  assert.strictEqual(bkSummary(base, {level: 'bad'}, []).level, 'bad');
});
test('last backup line', () => {
  const l = bkSummary(base, ok, []).lines[0];
  assert.ok(l.includes('2 h ago') && l.includes('backup_1.zip') && l.includes('1.2 MB'), l);
  assert.strictEqual(bkSummary({...base, newest: null, count: 0}, ok, []).lines[0], 'No backups yet');
});
test('where backups go', () => {
  assert.ok(bkSummary(base, ok, []).lines.some(l => l.includes('Z:\\Backups') && l.includes('on the share')));
  assert.ok(bkSummary({...base, explicit: false}, ok, []).lines.some(l => l.includes('on this PC only')));
});
test('schedule line', () => {
  assert.ok(bkSummary(base, ok, []).lines.includes('Automatic every 6 h, keeping the newest 60'));
  assert.ok(bkSummary({...base, auto: false}, ok, []).lines.includes('Automatic backups are off'));
});
test('last check line', () => {
  assert.ok(bkSummary({...base, verify: {ok: true, file: 'b.zip'}}, ok, []).lines.some(l => l.startsWith('Last check passed')));
  assert.ok(bkSummary({...base, verify: {ok: false, file: 'b.zip', error: 'bad zip'}}, ok, []).lines.some(l => l.startsWith('Last check failed') && l.includes('bad zip')));
});
test('warnings come through with their level', () => {
  assert.deepStrictEqual(bkSummary(base, {level: 'warn'}, [{level: 'warn', text: 'Set a folder.'}]).warnings, [{level: 'warn', text: 'Set a folder.'}]);
});
test('a failed check makes the card not safe, even when health says ok', () => {
  const s = bkSummary({...base, verify: {ok: false, error: 'bad zip'}}, ok, []);
  assert.strictEqual(s.level, 'bad');
  assert.strictEqual(s.title, '✗ Backups are not safe');
});
test('says when no check has run yet', () => {
  assert.ok(bkSummary(base, ok, []).lines.includes('Not checked since the app started'));
});
test('warnings keep their level and drop ones that repeat a card line', () => {
  const w = bkSummary({...base, auto: false, newest: null}, {level: 'warn'},
    [{level: 'warn', text: 'Automatic backups are off.'}, {level: 'bad', text: 'No backup yet.'}, {level: 'warn', text: 'Disk is low.'}]).warnings;
  assert.deepStrictEqual(w, [{level: 'warn', text: 'Disk is low.'}]);
});
