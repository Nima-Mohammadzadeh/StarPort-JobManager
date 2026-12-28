// The suggestions hub and the box keep what someone is typing (templates/index.html).
const test = require('node:test');
const assert = require('node:assert');
const fs = require('node:fs');
const path = require('node:path');

const html = fs.readFileSync(path.join(__dirname, '..', 'templates', 'index.html'), 'utf8');
const m = html.match(/\/\* suggestions:start \*\/([\s\S]*?)\/\* suggestions:end \*\//);
assert.ok(m, 'suggestions markers not found in templates/index.html');

const row = id => ({id, text: 'x', name: null, created_at: '2026-01-01 10:00:00'});
const lists = (...ids) => ({open: ids.map(row), completed: [], cleared: [], keep_days: 30});

// A fake page: the complete form exists only while the list's HTML holds it, and every render makes a new one.
function page(api) {
  const els = {};
  let form = {};
  const el = () => ({value: '', textContent: '', className: '', hidden: false, focus() {}});
  const $ = sel => {
    if (sel === '#sgc-by' || sel === '#sgc-on') return form[sel] || null;
    return els[sel] || (els[sel] = el());
  };
  Object.defineProperty($('#sgh-list'), 'innerHTML', {set(h) {
    const id = (h.match(/data-id="(\d+)"/) || [])[1];
    form = id ? {'#sgc-by': {...el(), dataset: {id}}, '#sgc-on': {...el(), value: 'today'}} : {};
  }});
  const fns = new Function('$', 'api', 'esc', 'toast', 'openOv', 'loadEncoders', 'confirm', 'document', 'let ENCODERS = [];'
    + m[1] + '; return {suggestSubmit, suggestDoing, suggestClear, setSuggestions, renderSuggestHub};')(
    $, api, String, () => {}, () => {}, async () => {}, () => true, {activeElement: null});
  return {$, ...fns};
}
const type = (p, by, on) => { p.$('#sgc-by').value = by; p.$('#sgc-on').value = on; };

test('clearing another suggestion keeps the half-filled complete form', async () => {
  const p = page(async () => lists(1));
  p.setSuggestions(lists(2, 1));
  await p.suggestDoing(1);
  type(p, 'Nim', '2026-01-02');
  await p.suggestClear([2]);
  assert.strictEqual(p.$('#sgc-by').value, 'Nim');
  assert.strictEqual(p.$('#sgc-on').value, '2026-01-02');
});
test('the form closes once its own suggestion is gone', async () => {
  const p = page(async () => lists(2));
  p.setSuggestions(lists(2, 1));
  await p.suggestDoing(1);
  await p.suggestClear([1]);
  assert.strictEqual(p.$('#sgc-by'), null);
});
test('what is typed while a suggestion is being sent stays in the box', async () => {
  let done;
  const p = page(() => new Promise(r => { done = r; }));
  p.$('#sg-text').value = 'first';
  p.$('#sg-name').value = 'Sam';
  const sent = p.suggestSubmit({});
  p.$('#sg-text').value = 'first, and more';
  done(lists(1));
  await sent;
  assert.strictEqual(p.$('#sg-text').value, 'first, and more');
  assert.strictEqual(p.$('#sg-name').value, '');
});
