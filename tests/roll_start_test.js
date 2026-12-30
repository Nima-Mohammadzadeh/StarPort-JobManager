// The checks before a roll starts, in their window (templates/index.html, roll-start-logic block).
const test = require('node:test');
const assert = require('node:assert');
const fs = require('node:fs');
const path = require('node:path');

const html = fs.readFileSync(path.join(__dirname, '..', 'templates', 'index.html'), 'utf8');
const m = html.match(/\/\* roll-start-logic:start \*\/([\s\S]*?)\/\* roll-start-logic:end \*\//);
assert.ok(m, 'roll-start-logic markers not found in templates/index.html');
const esc = s => String(s).replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/"/g, '&quot;');
const {rsNext, rsStepHtml, rsCanSkip, rsAnswer} = new Function('esc', m[1] + '; return {rsNext, rsStepHtml, rsCanSkip, rsAnswer};')(esc);
const steps = [{key: 'ribbon', title: 'Ribbon', detail: 'AXR1', value: 'AXR1', scan: false}, {key: 'tag', title: 'First tag', detail: 'Scan it', scan: true}];
const rs = (done = {}, more = {}) => ({n: 6, steps, done, said: {}, ...more});

test('the checks pass in order, and the tag box opens only when the ribbon is done', () => {
  assert.strictEqual(rsNext(rs()).key, 'ribbon');
  assert.ok(!rsStepHtml(rs(), steps[1], 1).includes('rs-tag'));
  const later = rs({ribbon: 'AXR1'});
  assert.strictEqual(rsNext(later).key, 'tag');
  assert.match(rsStepHtml(later, steps[1], 1), /id="rs-tag"/);
  assert.match(rsStepHtml(later, steps[0], 0), /data-rs="undo"/);
  assert.strictEqual(rsNext(rs({ribbon: 'AXR1', tag: '0A3F1'})), null);
});
test('a refused tag is shown as text, never as markup', () => {
  const h = rsStepHtml(rs({ribbon: 'AXR1'}, {bad: '<b>no</b>', typed: '"><i>'}), steps[1], 1);
  assert.ok(h.includes('&lt;b>no') && !h.includes('<b>no') && !h.includes('"><i>'));
});
test('the data file sits between the ribbon and the tag, and a reason never covers it', () => {
  const file = {key: 'file', title: 'Database', detail: 'DB2', value: '0:2', scan: false, must: true, note: 'P1 last had <DB1>.'};
  const all = (done, why = '') => ({...rs(done), steps: [steps[0], file, steps[1]], why});
  assert.strictEqual(rsNext(all({ribbon: 'AXR1'})).key, 'file');
  assert.strictEqual(rsNext(all({ribbon: 'AXR1', file: '0:2'})).key, 'tag');
  assert.ok(rsStepHtml(all({}), file, 1).includes('P1 last had &lt;DB1>.'));
  const why = all({}, 'No scanner here');
  assert.strictEqual(rsNext(why).key, 'file');
  assert.match(rsStepHtml(why, steps[1], 2), /Not checked: No scanner here/);
  const ready = all({file: '0:2'}, 'No scanner here');
  assert.strictEqual(rsNext(ready), null);
  assert.deepStrictEqual(rsAnswer(ready), {file: '0:2', skip: 'No scanner here'});
  assert.ok(rsCanSkip(all({file: '0:2'})) && !rsCanSkip(all({ribbon: 'AXR1', tag: '0A3F1'})));
});
