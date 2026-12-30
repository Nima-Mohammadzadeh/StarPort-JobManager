// The closeout report's line in the job pane and what its window starts with (static/closeout.js, closeout-logic block).
const test = require('node:test');
const assert = require('node:assert');
const fs = require('node:fs');
const path = require('node:path');

const js = fs.readFileSync(path.join(__dirname, '..', 'static', 'closeout.js'), 'utf8');
const m = js.match(/closeout-logic:start[^\n]*\n([\s\S]*?)\/\* closeout-logic:end \*\//);
assert.ok(m, 'closeout-logic markers not found in static/closeout.js');
const {closeoutWords, closeoutStart} = new Function(m[1] + '; return {closeoutWords, closeoutStart};')();
const c = more => ({complete: true, sent_to: 'Stacie', saved_at: null, changed: false, ...more});

test('what the job says about its report', () => {
  assert.match(closeoutWords(c()).text, /ready to read.*Stacie/);
  assert.strictEqual(closeoutWords(c({saved_at: 'x'})).tone, 'ok');
  assert.match(closeoutWords(c({saved_at: 'x', changed: true})).text, /changed after/);
  assert.match(closeoutWords(c({saved_at: 'x', changed: true, complete: false})).text, /reopened/);
});
test('the window starts with the newest text that still fits the job', () => {
  const kept = [{body: 'fixed', draft: 'A'}];
  assert.strictEqual(closeoutStart({draft: 'A', copies: []}), 'A');
  assert.strictEqual(closeoutStart({draft: 'A', copies: kept}), 'fixed');
  assert.strictEqual(closeoutStart({draft: 'B', copies: kept}), 'B');
  assert.strictEqual(closeoutStart({draft: 'A', copies: kept}, {text: 'typed', over: 'A'}), 'typed');
  assert.strictEqual(closeoutStart({draft: 'B', copies: []}, {text: 'typed', over: 'A'}), 'B');
});
