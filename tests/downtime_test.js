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

test('one missed answer says nothing', () => {
  assert.strictEqual(alertHtml(0, 'Tue', 0, esc), '');
  assert.strictEqual(alertHtml(1, 'Tue', 0, esc), '');
});
test('two missed answers offer the copy on this PC', () => {
  const h = alertHtml(2, 'Tue <1>', 3, esc);
  assert.ok(h.includes("isn't answering") && h.includes('saved Tue &lt;1>') && h.includes("window.open('/downtime')"));
  assert.ok(!h.includes('Check and save'));                  // they can't be saved now
});
test('no copy on this PC: none is offered', () => {
  const h = alertHtml(3, '', 0, esc);
  assert.ok(h.includes('Encoding Lead') && !h.includes('/downtime'));
});
test('rolls marked while it was down are offered once it answers', () => {
  assert.ok(alertHtml(0, 'Tue', 1, esc).includes('1 roll marked') && alertHtml(0, 'Tue', 2, esc).includes('2 rolls marked'));
  assert.ok(alertHtml(1, '', 2, esc).includes('marksCheck()'));
});

const marks = block('downtime_copy.html', 'marks-logic', '{markKey, localTime}');
const marksLeft = block('index.html', 'down-logic', 'marksLeft');
const A = {job: 12, roll: 4, who: 'Zoë', at: '2026-12-29 14:05:00'}, B = {...A, roll: 5};
const both = {[marks.markKey(A)]: A, [marks.markKey(B)]: B};

test('a mark leaves only when Job Manager has that roll', () => {
  assert.deepStrictEqual(marksLeft(both, [{...A, state: 'saved'}, {...B, state: 'no'}]), {'12:5': B});
  assert.deepStrictEqual(marksLeft(both, [{...A, state: 'done'}]), {'12:5': B});
  assert.deepStrictEqual(marksLeft(both, [{...A, state: 'new'}, {...A, job: 13, state: 'saved'}]), both);
  assert.deepStrictEqual(marksLeft(both, []), both);
});
test('a mark made again since then stays', () => {
  const later = {'12:4': {...A, at: '2026-12-29 15:00:00'}};
  assert.deepStrictEqual(marksLeft(later, [{...A, state: 'saved'}]), later);
});
test('the time is the PC\'s own', () => {
  assert.strictEqual(marks.localTime(new Date(2026, 11, 29, 14, 5, 9)), '2026-12-29 14:05:09');
});
