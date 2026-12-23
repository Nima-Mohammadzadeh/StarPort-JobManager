// Tests for the Templates page logic (templates/index.html): how long ago, and what an import will save.
const test = require('node:test');
const assert = require('node:assert');
const fs = require('node:fs');
const path = require('node:path');

const html = fs.readFileSync(path.join(__dirname, '..', 'templates', 'index.html'), 'utf8');
const m = html.match(/\/\* tpl-logic:start \*\/([\s\S]*?)\/\* tpl-logic:end \*\//);
assert.ok(m, 'tpl-logic markers not found in templates/index.html');
const {tlAge, tlZipPlan} = new Function(m[1] + '; return {tlAge, tlZipPlan};')();

test('how long ago a template changed', () => {
  const now = new Date(2026, 11, 22, 9, 0);
  const said = {'2026-12-22 08:00': 'today', '2026-12-21 23:59': 'yesterday', '2026-12-10 10:00': '12 days ago',
    '2026-09-20 10:00': '3 months ago', '2024-12-20 10:00': '2 years ago', '': ''};
  for (const [ts, words] of Object.entries(said)) assert.strictEqual(tlAge(ts, now), words);
});
test('pictures already there only count when they are replaced', () => {
  const d = {new: [1], had: [2, 3]};
  assert.deepStrictEqual(tlZipPlan(d, false), {n: 1, label: 'Import 1 picture'});
  assert.deepStrictEqual(tlZipPlan(d, true), {n: 3, label: 'Import 3 pictures'});
  assert.deepStrictEqual(tlZipPlan({new: [], had: [2]}, false), {n: 0, label: 'Nothing to import'});
});
