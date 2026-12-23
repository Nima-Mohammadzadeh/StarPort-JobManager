// Tests for the copy buttons and for when a change on the server is drawn (templates/index.html).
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

/* ── when a change is drawn ── */
const {refreshPlan} = new Function(logic('refresh-logic') + '; return {refreshPlan};')();
const NONE = {work: null, pane: null};
const plan = extra => refreshPlan({seen: 'a', stamp: 'a', late: NONE, windowOpen: false, work: 'free', pane: 'free', ...extra});

test('nothing is loaded at the first check or without a change', () => {
  for (const seen of [null, 'a']) assert.deepStrictEqual(plan({seen}), {seen: 'a', late: NONE, lists: false, work: false, pane: false});
});

test('a change loads the lists and draws what is free', () => {
  assert.deepStrictEqual(plan({stamp: 'b'}), {seen: 'b', late: {work: 'b', pane: 'b'}, lists: true, work: true, pane: true});
  assert.deepStrictEqual(plan({stamp: 'b', work: 'off', pane: 'off'}), {seen: 'b', late: NONE, lists: true, work: false, pane: false});
});

test('while a window is open nothing moves, and the change is still found afterwards', () => {
  const p = plan({stamp: 'b', windowOpen: true});
  assert.deepStrictEqual(p, {seen: 'a', late: NONE, lists: false, work: false, pane: false});
  assert.strictEqual(plan({...p, stamp: 'b'}).lists, true);
  const late = {work: 'b', pane: 'b'};
  assert.deepStrictEqual(plan({late, windowOpen: true}), {seen: 'a', late, lists: false, work: false, pane: false});
});

test('a field in use holds back only its own part, and the lists load once', () => {
  for (const [busy, other] of [['work', 'pane'], ['pane', 'work']]) {
    const first = plan({stamp: 'b', [busy]: 'busy'});
    assert.deepStrictEqual([first.seen, first.lists, first[busy], first[other]], ['b', true, false, true]);
    const late = {...NONE, [busy]: first.late[busy]};                      // drawing clears the other one
    const still = plan({seen: 'b', stamp: 'b', late, [busy]: 'busy'});
    assert.deepStrictEqual([still.lists, still[busy], still.late], [false, false, late]);
    const free = plan({seen: 'b', stamp: 'b', late});
    assert.deepStrictEqual([free.lists, free[busy], free[other]], [false, true, false]);
  }
});

/* openJob and openWork when /api/jobs/<id> fails: what becomes of the redraw that was waiting. */
for (const [name, part] of [['openJob', 'pane'], ['openWork', 'work']]) {
  test(`${name}: only a 404 drops the waiting redraw`, async () => {
    const fn = html.match(new RegExp(`^async function ${name}\\([\\s\\S]*?^}`, 'm'));
    assert.ok(fn, name + ' not found');
    for (const [status, dropped] of [[404, true], [500, false], [503, false], [undefined, false]]) {
      const calls = [];
      const run = new Function('api', 'lateDrawn', 'toast', 'LATE', 'let OPEN_SEQ = 0, NAV_ID;' + fn[0] + `; return ${name};`)(
        async () => { throw Object.assign(new Error('no'), {status}); }, (...a) => calls.push(a), () => {}, {work: 'b', pane: 'b'});
      await run(7);
      assert.deepStrictEqual(calls, dropped ? [[part, 'b']] : [], String(status));
    }
  });
}
