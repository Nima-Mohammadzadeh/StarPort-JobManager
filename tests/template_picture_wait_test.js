// What the Templates page says when it stops waiting for BarTender (templates/index.html).
const test = require('node:test');
const assert = require('node:assert');
const fs = require('node:fs');
const path = require('node:path');

const html = fs.readFileSync(path.join(__dirname, '..', 'templates', 'index.html'), 'utf8');
const m = html.match(/async function tlWaitPicture[\s\S]*?\r?\n}\r?\n/);
assert.ok(m, 'tlWaitPicture not found in templates/index.html');

async function said(answer, tries) {
  let toast = null;
  const run = new Function('TL', 'api', 'toast', 'tlRefresh', 'tlSelect', m[0] + 'return tlWaitPicture;')(
    {sel: 1}, async () => answer, t => { toast = t; }, async () => {}, async () => {});
  await run(1, tries);
  return toast;
}

test('still making after the last look: does not say the picture was made', async () => {
  assert.match(await said({making: true, why: null}, 60), /still working/);
});

test('done: says made, or why not', async () => {
  assert.strictEqual(await said({making: false, why: null}, 3), 'Picture made');
  assert.strictEqual(await said({making: false, why: 'The picture is blank.'}, 3), 'No picture: The picture is blank.');
});
