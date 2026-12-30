// The Ready to run checklist opens in its own window; pages only show a button (templates/index.html, ready-logic block).
const test = require('node:test');
const assert = require('node:assert');
const fs = require('node:fs');
const path = require('node:path');

const html = fs.readFileSync(path.join(__dirname, '..', 'templates', 'index.html'), 'utf8');
const m = html.match(/\/\* ready-logic:start \*\/([\s\S]*?)\/\* ready-logic:end \*\//);
assert.ok(m, 'ready-logic markers not found in templates/index.html');
const {readyWords, readyBtn, readyShort, firstBand} = new Function('const esc = s => String(s);' + m[1] + '; return {readyWords, readyBtn, readyShort, firstBand};')();
const r = (state, done, at = null) => ({state, done, total: 6, at});

test('what the button says', () => {
  assert.deepStrictEqual(readyWords(r('open', 5)), {text: 'Ready to run', count: '5 of 6', ok: false});
  assert.deepStrictEqual(readyWords(r('open', 6)), {text: 'Ready to run', count: 'Ready', ok: true});
  assert.deepStrictEqual(readyWords(r('passed', 6, '2026-12-21 14:05:09')), {text: 'Checked', count: '12/21 14:05', ok: true});
});
test('a job with no checklist has no button', () => {
  assert.strictEqual(readyBtn({id: 1, ready: null}, 'd'), '');
  assert.match(readyBtn({id: 1, ready: r('open', 5)}, 'd'), /onclick="readyOpen\('d', 1\)"/);
});
test('the jobs table shows it only before the job starts, and a click does not open the job', () => {
  const j = status => ({id: 4, status, ready: r('open', 5)});
  assert.strictEqual(readyShort(j('In Progress')), '');
  assert.match(readyShort(j('Pending')), /event\.stopPropagation\(\); readyOpen\('t', 4\)[^>]*>5 of 6 ready</);
  assert.match(readyShort({id: 4, status: 'On Hold', ready: r('open', 6)}), />Ready to run</);
});
test('a first run says so until someone looked at the label', () => {
  const j = done => ({id: 4, status: 'Pending', ready: {...r('open', 1), first: {kind: 'new', title: 'First run', text: 'Not found', done}}});
  assert.match(readyShort(j(false)), />First run, 1 of 6 ready</);
  assert.match(readyShort(j(true)), />1 of 6 ready</);
  assert.match(firstBand(j(false)), /<b>First run<\/b>Not found\./);
  assert.strictEqual(firstBand(j(true)) + firstBand({ready: null}) + firstBand({ready: r('open', 1)}), '');
});
test('no page lays the checklist out on itself', () => {
  assert.ok(!html.includes('readyBox(') && !html.includes('<details class="rdy"'));
});
test('no script or style is read as template code', () => {
  for (const f of ['index.html', '_proof_builder.html', '_proof_many.html']) {
    const t = fs.readFileSync(path.join(__dirname, '..', 'templates', f), 'utf8');
    assert.deepStrictEqual([...t.matchAll(/\{#.{0,30}|\$\{\{.{0,30}/g)].map(x => x[0]), [], f);     // Jinja: a comment, and an expression
  }
});
