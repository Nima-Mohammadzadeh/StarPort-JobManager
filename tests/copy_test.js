// Tests for the copy buttons (templates/index.html).
const test = require('node:test');
const assert = require('node:assert');
const fs = require('node:fs');
const path = require('node:path');

const html = fs.readFileSync(path.join(__dirname, '..', 'templates', 'index.html'), 'utf8');
function logic(name) {
  const m = html.match(new RegExp(`/\\* ${name}:start \\*/([\\s\\S]*?)/\\* ${name}:end \\*/`));
  assert.ok(m, name + ' markers not found in templates/index.html');
  return m[1];
}

/* ── copying ── */
/* clipboard: 'works', 'refuses' or 'none'. byHand: what execCommand does: true, false or an Error to throw. */
function page(clipboard, byHand) {
  const p = {boxes: 0, wrote: null, said: []};
  const navigator = clipboard === 'none' ? {} : {clipboard: {writeText: async t => { if (clipboard === 'refuses') throw new Error('denied'); p.wrote = t; }}};
  let box = null;
  const document = {
    activeElement: null, body: {appendChild: () => { p.boxes++; }},
    createElement: () => (box = {style: {}, select() {}, remove: () => { p.boxes--; }}),
    execCommand: () => { if (byHand instanceof Error) throw byHand; if (byHand) p.wrote = box.value; return byHand; },
  };
  const copy = new Function('navigator', 'window', 'document', 'toast', logic('copy-logic') + '; return copyAndSay;')(
    navigator, {isSecureContext: clipboard !== 'none'}, document, (text, bad) => p.said.push([text, !!bad]));
  p.copy = (...a) => copy(...a);
  return p;
}

test('copying says so only once it worked, with or without the browser\'s clipboard', async () => {
  for (const [clipboard, byHand] of [['works', false], ['refuses', true], ['none', true]]) {
    const p = page(clipboard, byHand);
    assert.strictEqual(await p.copy('Z:\\a.xlsx', 'Path copied'), true);
    assert.deepStrictEqual([p.wrote, p.said, p.boxes], ['Z:\\a.xlsx', [['Path copied', false]], 0], clipboard);
  }
});

test('a copy that did not work says so and never claims success', async () => {
  for (const clipboard of ['refuses', 'none']) {
    for (const byHand of [false, new Error('blocked')]) {
      const p = page(clipboard, byHand);
      assert.strictEqual(await p.copy('Z:\\a.xlsx', 'Path copied'), false);
      assert.deepStrictEqual([p.wrote, p.said, p.boxes], [null, [['Could not copy. Select the path and copy it by hand.', true]], 0]);
      await p.copy('1-500', 'Copied', 'text');
      assert.deepStrictEqual(p.said[1], ['Could not copy. Select the text and copy it by hand.', true]);
    }
  }
});

test('every copy button goes through the one that checks', () => {
  assert.strictEqual(html.replace(logic('copy-logic'), '').match(/copyText|copyByHand|execCommand|writeText/g), null);
});
