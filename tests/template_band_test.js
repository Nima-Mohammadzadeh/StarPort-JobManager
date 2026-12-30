// The warning on a job with an older copy of its template (templates/index.html, template-band block).
const test = require('node:test');
const assert = require('node:assert');
const fs = require('node:fs');
const path = require('node:path');

const html = fs.readFileSync(path.join(__dirname, '..', 'templates', 'index.html'), 'utf8');
const m = html.match(/\/\* template-band:start \*\/([\s\S]*?)\/\* template-band:end \*\//);
assert.ok(m, 'template-band markers not found in templates/index.html');
const templateBand = new Function('const esc = s => String(s).replace(/</g, "&lt;");' + m[1] + '; return templateBand;')();
const t = o => ({id: 7, old_template: {name: 'Acme_2x3', changed: '2026-12-29 10:15', edited: false, started: false, kept: false, ...o}});

test('nothing shows for the current template, or one that was kept', () => {
  assert.strictEqual(templateBand({id: 7, old_template: null}), '');
  assert.strictEqual(templateBand({id: 7}), '');
  assert.strictEqual(templateBand(t({kept: true})), '');
});
test('a job that has not started can take the new one or keep its copy', () => {
  const h = templateBand(t());
  assert.match(h, /changed 12\/29 10:15, after/);
  assert.match(h, /templateNewest\(7, false, this\)/); assert.match(h, /templateKeep\(7, this\)/); assert.ok(!h.includes('edited by hand'));
});
test('a job that started is only warned', () => {
  const h = templateBand(t({started: true}));
  assert.ok(!h.includes('templateNewest')); assert.match(h, /Check it before printing more/);
});
test('an edited copy is said, and passed on so the swap asks first', () => {
  const h = templateBand(t({edited: true}));
  assert.match(h, /edited by hand/); assert.match(h, /templateNewest\(7, true, this\)/);
});
