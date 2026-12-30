// The "data file was changed" window (templates/index.html, data-file-logic block).
const test = require('node:test');
const assert = require('node:assert');
const fs = require('node:fs');
const path = require('node:path');

const html = fs.readFileSync(path.join(__dirname, '..', 'templates', 'index.html'), 'utf8');
const m = html.match(/\/\* data-file-logic:start \*\/([\s\S]*?)\/\* data-file-logic:end \*\//);
assert.ok(m, 'data-file-logic markers not found in templates/index.html');
const ask = new Function(m[1] + '; return dataFileAsk;')();
const j = {job_ticket: '40133', job_number: 'JOB-0002'};
const d = more => ({label: 'DB2', source: 'app', state: 'changed', can_put_back: true, examples: [], ...more});

test('the app\'s own file can only be made again', () => {
  const w = ask(j, d());
  assert.strictEqual(w.title, '40133: DB2 was changed');
  assert.strictEqual(w.fix, 'Make it again');
  assert.strictEqual(w.keep, '');
  assert.match(w.after, /same serials/);
});
test('a customer\'s file can be put back or kept', () => {
  const w = ask(j, d({source: 'file'}));
  assert.deepStrictEqual([w.fix, w.keep], ['Put the old file back', 'Use the changed file']);
});
test('without a copy the floor is not stuck', () => {
  assert.deepStrictEqual(['fix', 'keep'].map(k => ask(j, d({can_put_back: false}))[k]), ['', 'Use the changed file']);
  assert.deepStrictEqual(['fix', 'keep'].map(k => ask(j, d({can_put_back: false, state: 'missing'}))[k]), ['', 'Start without it']);
});
test('the differences in words', () => {
  const w = ask(j, d({examples: [{row: 1214, column: 'UPC', was: '036', now: '36', kind: ''}, {row: 9, column: 'UPC', was: '81', now: '81', kind: 'number'}, {row: 10, column: 'EPC', was: 'A', now: '', kind: ''}]}));
  assert.deepStrictEqual(w.lines, ['Row 1,214, UPC: was 036, now 36', 'Row 9, UPC: was 81, now 81 (saved as number)', 'Row 10, EPC: was A, now empty']);
});
