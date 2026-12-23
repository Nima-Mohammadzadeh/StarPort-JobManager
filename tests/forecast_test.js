// Tests for how a forecast reads on screen (templates/index.html).
const test = require('node:test');
const assert = require('node:assert');
const fs = require('node:fs');
const path = require('node:path');

const html = fs.readFileSync(path.join(__dirname, '..', 'templates', 'index.html'), 'utf8');
const m = html.match(/\/\* forecast-logic:start \*\/([\s\S]*?)\/\* forecast-logic:end \*\//);
assert.ok(m, 'forecast-logic markers not found in templates/index.html');
const {fcRow, fcBox, fcHours} = new Function(m[1] + '; return {fcRow, fcBox, fcHours};')();
const esc = s => String(s).replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/"/g, '&quot;');
const F = {state: 'behind', label: 'Behind Schedule', finish: '2026-12-22 10:30', hours_left: 12.34, confidence: 'high', pace: 1000,
  based_on: "this job's 4 finished rolls", assumes: 'it keeps running on 1 printer', reasons: ['1 roll paused'], missing: []};
const NONE = {...F, state: 'insufficient', label: 'Insufficient Data', finish: null, hours_left: null, confidence: null, pace: null,
  based_on: null, assumes: null, reasons: [], missing: ['The job has no due date.']};

test('the list shows the state and an estimated finish', () => {
  const h = fcRow(F, true, esc);
  assert.match(h, /fc-behind">Behind Schedule/);
  assert.match(h, /est\. Tue, 12\/22 10:30 AM/);
});
test('the list is quiet for jobs without a forecast and until the hours are set', () => {
  assert.strictEqual(fcRow(undefined, true, esc), '');
  assert.strictEqual(fcRow(NONE, false, esc), '');
  assert.match(fcRow(NONE, true, esc), /title="The job has no due date\."/);
});
test('the block says it is an estimate, how sure it is, and when it was worked out', () => {
  const h = fcBox(F, '2026-12-21 09:00:00', esc);
  for (const t of ['not a confirmed schedule', 'Confidence: high', '1,000 labels an hour', '1 roll paused.', 'Worked out Mon, 12/21 9:00 AM', 'about 12 production hours left'])
    assert.ok(h.includes(t), t);
});
test('missing data is named, with no finish time', () => {
  const h = fcBox(NONE, '2026-12-21 09:00:00', esc);
  assert.match(h, /The job has no due date\./);
  assert.ok(!h.includes('Estimated finish') && !h.includes('Confidence') && !h.includes('null'));
});
test('typed text is escaped', () => {
  assert.ok(!fcBox({...F, reasons: ['On hold: <img>']}, null, esc).includes('<img>'));
});
test('short times are not rounded to 0', () => {
  assert.strictEqual(fcHours(0.4), 'under 1 production hour');
  assert.strictEqual(fcHours(2.5), '2.5 production hours');
});
