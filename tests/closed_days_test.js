// Tests for the closed day warning on due dates (templates/index.html).
const test = require('node:test');
const assert = require('node:assert');
const fs = require('node:fs');
const path = require('node:path');

const html = fs.readFileSync(path.join(__dirname, '..', 'templates', 'index.html'), 'utf8');
const m = html.match(/\/\* closed-days-logic:start \*\/([\s\S]*?)\/\* closed-days-logic:end \*\//);
assert.ok(m, 'closed-days-logic markers not found in templates/index.html');
const {closedWarn, lastWorkDay} = new Function(m[1] + '; return {closedWarn, lastWorkDay};')();
const one = (from, name = '', to = from, shift = 'both', kind = 'closed') => ({from, to, kind, shift, name});
const extra = (from, shift = 'both') => one(from, '', from, shift, 'overtime');
const LIST = [one('2026-12-24', 'Shutdown', '2026-12-28'), one('2027-01-01', "New Year's Day")];   // 1 January 2027 is a Friday

test('a due date on a closed day offers the last working day before it', () => {
  assert.deepStrictEqual(closedWarn('2027-01-01', LIST, '2026-12-30'), {use: '2026-12-31',
    text: "We are closed Friday, Jan 1 (New Year's Day). The last working day before it is Thursday, Dec 31."});
});
test('the day before skips weekends and other closed days', () => {
  assert.strictEqual(lastWorkDay('2026-12-28', LIST), '2026-12-23');
  assert.strictEqual(lastWorkDay('2027-01-04', [one('2027-01-04')]), '2027-01-01');
});
test('no warning on a working day, a plain weekend, a past date, a blank or half-typed date, or with no list', () => {
  for (const d of ['2026-12-31', '2027-01-02', '', '0002-01-01', undefined, null]) assert.strictEqual(closedWarn(d, LIST, '2026-12-30'), null, d);
  assert.strictEqual(closedWarn('2027-01-01', LIST, '2027-01-02'), null);
  assert.strictEqual(closedWarn('2027-01-01', [], '2026-12-30'), null);
  assert.strictEqual(closedWarn('2027-01-01', undefined, '2026-12-30'), null);
});
test('today can be the day to use, and a passed one is not offered', () => {
  assert.match(closedWarn('2027-01-01', LIST, '2026-12-31').text, /before it is today\.$/);
  const w = closedWarn('2026-12-28', LIST, '2026-12-25');
  assert.strictEqual(w.use, null); assert.match(w.text, /no working day left/);
});
test('one shift closed is only a note, and the day still counts as a working day', () => {
  const night = one('2027-01-01', 'Night off', '2027-01-01', 'night'), day = one('2027-01-01', '', '2027-01-01', 'day');
  assert.deepStrictEqual(closedWarn('2027-01-01', [night], '2026-12-30'),
    {use: null, note: true, text: 'Night shift is closed Friday, Jan 1 (Night off). Day shift is working.'});
  assert.match(closedWarn('2027-01-01', [day], '2026-12-30').text, /^Day shift is closed .* Night shift is working\.$/);
  assert.strictEqual(closedWarn('2027-01-02', [one('2027-01-02', '', '2027-01-02', 'day')], '2026-12-30'), null);   // a Saturday
  assert.strictEqual(lastWorkDay('2027-01-04', [night]), '2027-01-01');
  assert.strictEqual(lastWorkDay('2027-01-04', [night, day]), '2026-12-31');
  assert.strictEqual(closedWarn('2027-01-01', [night, day], '2026-12-30').use, '2026-12-31');
});
test('the day to use says when only one shift works then', () => {
  const w = closedWarn('2027-01-01', [one('2026-12-31', '', '2026-12-31', 'night'), one('2027-01-01')], '2026-12-30');
  assert.strictEqual(w.use, '2026-12-31'); assert.match(w.text, /Thursday, Dec 31\. Only Day shift works that day\.$/);
});
test('an overtime day can be the day to use', () => {
  const mon = one('2027-01-04'), text = l => closedWarn('2027-01-04', [mon, ...l], '2026-12-30');
  assert.strictEqual(text([]).use, '2027-01-01');
  assert.strictEqual(text([extra('2027-01-02')]).use, '2027-01-02');
  assert.match(text([extra('2027-01-02')]).text, /Saturday, Jan 2\. That is an overtime day\.$/);
  assert.match(text([extra('2027-01-02', 'day')]).text, /That is an overtime day for Day shift\.$/);
  assert.match(text([extra('2027-01-01')]).text, /Friday, Jan 1\.$/);   // overtime on a normal work day changes nothing
});
test('overtime on a closed day opens it for that shift', () => {
  const day = one('2027-01-01');
  assert.strictEqual(closedWarn('2027-01-01', [day, extra('2027-01-01')], '2026-12-30'), null);
  assert.deepStrictEqual(closedWarn('2027-01-01', [day, extra('2027-01-01', 'night')], '2026-12-30'),
    {use: null, note: true, text: 'Day shift is closed Friday, Jan 1. Night shift is working overtime.'});
});
test('Batch add shows it as a note on the row, not an error', () => {
  const b = html.match(/\/\* batch-logic:start \*\/([\s\S]*?)\/\* batch-logic:end \*\//);
  const {batchCheck} = new Function(b[1] + '; return {batchCheck};')();
  const ctx = {closed: iso => closedWarn(iso, LIST, '2026-12-30')}, row = due_date => ({customer: 'Acme', title: 'Tag', due_date});
  const [bad, ok, junk] = batchCheck([row('1/1/27'), row('12/31/2026'), row('soon')], ctx);
  assert.deepStrictEqual([bad.errors, bad.warns.map(w => w.k)], [[], ['due_date']]);
  assert.deepStrictEqual(ok.warns, []); assert.deepStrictEqual(junk.warns, []);
});
