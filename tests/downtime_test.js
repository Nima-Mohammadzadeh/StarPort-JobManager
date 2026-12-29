// Tests for the downtime copy: how old it says it is, and the message the screens show when the app stops answering.
const test = require('node:test');
const assert = require('node:assert');
const fs = require('node:fs');
const path = require('node:path');

const read = f => fs.readFileSync(path.join(__dirname, '..', 'templates', f), 'utf8');
const block = (f, name, out) => {
  const m = read(f).match(new RegExp(`/\\* ${name}:start \\*/([\\s\\S]*?)/\\* ${name}:end \\*/`));
  assert.ok(m, name + ' markers not found in ' + f);
  return new Function(m[1] + '; return ' + out)();
};
const age = block('downtime_copy.html', 'age-logic', 'copyAge');
const alertHtml = block('index.html', 'down-logic', 'downAlertHtml');
const esc = s => String(s).replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/"/g, '&quot;');
const MIN = 60000;

test('age in plain words, old from ten minutes', () => {
  const at = m => age(0, m * MIN, 10);
  assert.deepStrictEqual(at(0), {text: 'less than a minute old', old: false});
  assert.deepStrictEqual(at(1), {text: '1 minute old', old: false});
  assert.deepStrictEqual(at(9), {text: '9 minutes old', old: false});
  assert.deepStrictEqual(at(10), {text: '10 minutes old', old: true});
  assert.strictEqual(at(60).text, '1 hour old');
  assert.strictEqual(at(47 * 60).text, '47 hours old');
  assert.strictEqual(at(72 * 60).text, '3 days old');
});
test('a PC clock behind the host gives no age instead of a wrong one', () => {
  assert.strictEqual(age(60 * MIN, 0, 10).text, '');
});

const copy = {path: 'Z:\\Jobs\\Job list <1>.html', at: '2026-12-29 14:05:00', error: null};
test('one missed answer says nothing', () => {
  assert.strictEqual(alertHtml(0, copy, false, esc), '');
  assert.strictEqual(alertHtml(1, copy, false, esc), '');
});
test('two missed answers say where the copy is', () => {
  const h = alertHtml(2, copy, false, esc);
  assert.ok(h.includes("isn't answering") && h.includes('Z:\\Jobs\\Job list &lt;1>.html') && h.includes('Copy path'));
  assert.ok(!h.includes('<1>') && !h.includes('Open its folder'));
  assert.ok(alertHtml(2, copy, true, esc).includes('data-path="Z:\\Jobs\\"'));
});
test('no copy: no path to look for', () => {
  for (const none of [null, {path: null, at: null, error: 'x'}])
    assert.ok(alertHtml(3, none, true, esc).includes('Encoding Lead') && !alertHtml(3, none, true, esc).includes('Copy path'));
});

const marks = block('downtime_copy.html', 'marks-logic', '{marksLeft, marksLink, markKey, localTime}');
const fromHash = block('index.html', 'down-logic', 'marksFromHash');
const A = {job: 12, roll: 4, who: 'Zoë & Sam', note: '50% #2 "loose"', at: '2026-12-29 14:05:00'}, B = {...A, roll: 5};
const both = {'12:4': A, '12:5': B};

test('a mark leaves only when that roll is done in Job Manager', () => {
  assert.deepStrictEqual(marks.marksLeft(both, {12: [4]}), {'12:5': B});
  assert.deepStrictEqual(marks.marksLeft(both, {13: [4, 5]}), both);
  assert.deepStrictEqual(marks.marksLeft(both, {}), both);
});
test('the link carries every mark into the app unchanged', () => {
  const url = new URL(marks.marksLink('http://10.0.0.5:5050', both));
  assert.strictEqual(url.origin, 'http://10.0.0.5:5050');
  assert.deepStrictEqual(fromHash(url.hash), [A, B]);
});
test('other links are left alone, and a damaged one brings no rolls', () => {
  assert.strictEqual(fromHash('#help/jm/server'), null);
  assert.deepStrictEqual(fromHash('#downtime=%7B'), []);
  assert.deepStrictEqual(fromHash('#downtime=5'), []);
});
test('the time is the PC\'s own', () => {
  assert.strictEqual(marks.localTime(new Date(2026, 11, 29, 14, 5, 9)), '2026-12-29 14:05:09');
});
