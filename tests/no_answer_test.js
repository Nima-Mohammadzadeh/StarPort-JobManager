// Tests for what people read when the connection drops (api() in templates/index.html).
const test = require('node:test');
const assert = require('node:assert');
const fs = require('node:fs');
const path = require('node:path');

const html = fs.readFileSync(path.join(__dirname, '..', 'templates', 'index.html'), 'utf8');
const m = html.match(/\/\* api:start \*\/([\s\S]*?)\/\* api:end \*\//);
assert.ok(m, 'api markers not found in templates/index.html');
const load = fetch => new Function('fetch', 'localStorage', m[1] + '; return {api, noAnswer};')(fetch, {getItem: () => ''});
const dropped = async () => { throw new TypeError('Failed to fetch'); };
const caught = p => p.then(() => assert.fail('should have failed'), e => e);

test('reading: says no answer and to try again', async () => {
  const e = await caught(load(dropped).api('/api/jobs'));
  assert.strictEqual(e.message, 'No answer from the server. Check the network, then try again.');
  assert.strictEqual(e.status, undefined);   // loadErr() uses this to tell a dropped connection from a server error
});

test('saving: says to check whether it was saved first', async () => {
  for (const method of ['POST', 'PATCH', 'DELETE']) {
    const e = await caught(load(dropped).api('/api/jobs/1', {method, body: {a: 1}}));
    assert.strictEqual(e.message, 'No answer from the server. Check the network and whether this was saved before you try again.');
  }
});

test('dropped partway through the answer is not taken as an empty answer', async () => {
  const cut = async () => ({ok: true, status: 200, json: async () => { throw new TypeError('network error'); }});
  assert.match((await caught(load(cut).api('/api/jobs'))).message, /^No answer from the server/);
});

test('the server\'s own message is kept', async () => {
  const bad = async () => ({ok: false, status: 409, json: async () => ({error: 'Ticket already used'})});
  const e = await caught(load(bad).api('/api/jobs', {method: 'POST', body: {}}));
  assert.strictEqual(e.message, 'Ticket already used');
  assert.strictEqual(e.status, 409);
});

test('an answer with no JSON still counts as an answer', async () => {
  const empty = async () => ({ok: true, status: 200, json: async () => JSON.parse('')});
  assert.deepStrictEqual(await load(empty).api('/api/x', {method: 'POST'}), {});
});

test('taking new serials: says where to look before trying again', () => {
  assert.strictEqual(load(dropped).noAnswer(true, 'Look this UPC up.').message, 'No answer from the server. Look this UPC up.');
});
