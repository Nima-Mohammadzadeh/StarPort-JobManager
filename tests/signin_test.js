// Tests for the optional sign-in on the main screen (templates/index.html).
const test = require('node:test');
const assert = require('node:assert');
const fs = require('node:fs');
const path = require('node:path');

const html = fs.readFileSync(path.join(__dirname, '..', 'templates', 'index.html'), 'utf8').replace(/\r\n/g, '\n');
function source(start) {
  const m = html.match(new RegExp(`\\n(${start}[\\s\\S]*?\\n\\})\\n`));
  assert.ok(m, start + ' not found in templates/index.html');
  return m[1];
}

test('every check asks who is signed in, also when nobody was', async () => {
  for (const ME of [null, 'Kim']) {
    let asked = 0;
    const el = {textContent: '', classList: {contains: () => false}};
    const poll = new Function('ME', 'api', 'loadMe', '$', 'showUpdateAlert', 'showSerialStatus', 'showBackupStatus', 'proofsOpenCount',
      'let STAMP = null, NOTED = null; ' + source('async function poll\\(\\)') + ' return poll;')(
      ME, async () => ({stamp: 's'}), () => { asked++; }, () => el, () => {}, () => {}, () => {}, () => {});
    await poll();
    assert.strictEqual(asked, 1, `signed in: ${ME}`);
  }
});

test('closing the sign-in window, by Cancel or Esc, empties it', () => {
  let resets = 0;
  const $ = s => ({classList: {remove: () => {}}, reset: () => { assert.strictEqual(s, '#si-form'); resets++; }});
  const page = new Function('$', 'setTimeout', source('function closeOv\\(id\\)') + '\n' + source('function dismissOv\\(id\\)')
    + ' return {closeOv, dismissOv};')($, () => {});
  page.closeOv('ov-signin');                       // Cancel
  page.dismissOv('ov-signin');                     // Esc
  assert.strictEqual(resets, 2);
  page.closeOv('ov-edit');
  assert.strictEqual(resets, 2);
});
