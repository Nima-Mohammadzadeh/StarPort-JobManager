// Fill from ticket # on the Encoding database never leaves an earlier pick to be downloaded (templates/index.html).
const test = require('node:test');
const assert = require('node:assert');
const fs = require('node:fs');
const path = require('node:path');

const html = fs.readFileSync(path.join(__dirname, '..', 'templates', 'index.html'), 'utf8');
const m = html.match(/\/\* tool-fill:start \*\/([\s\S]*?)\/\* tool-fill:end \*\//);
assert.ok(m, 'tool-fill markers not found in templates/index.html');

const job = (n, has) => ({job_id: n, job_number: 'J-' + n, status: 'Pending', others: [], added: 0, missing: [], has_serials: has,
  fields: {customer: 'Acme', job_ticket: 'T' + n}});

function page(api) {
  const els = {}, calls = [];
  const $ = sel => els[sel] || (els[sel] = {value: '', textContent: '', className: '', focus() {},
    classList: {add() {}, remove() {}, toggle() {}}, addEventListener() {}});
  const doc = {querySelector: sel => ({click: () => calls.push(sel)})};
  const fns = new Function('$', 'api', 'document', 'TF', 'fmt', 'toolJobLabel',
    m[1] + '; return {toolFill, picked: () => DB_FILLED};')($, api, doc, [], String, j => j.job_number);
  return {$, calls, ...fns};
}
const fill = (p, ticket) => { p.$('#db-fill').value = ticket; return p.toolFill('db'); };

test('a job with serials is picked under For an existing job', async () => {
  const p = page(async () => job(1, true));
  await fill(p, 'T1');
  assert.deepStrictEqual(p.calls, ['#db-mode button[data-m="job"]']);
  assert.strictEqual(p.picked().id, 1);
  assert.strictEqual(p.$('#db-jobq').value, 'J-1');
});
for (const [what, next] of [['no serials', async () => job(2, false)],
  ['no such ticket', async () => { throw Object.assign(new Error('No job'), {status: 404}); }]]) {
  test(`then a ticket with ${what} drops that pick`, async () => {
    let answer = async () => job(1, true);
    const p = page(() => answer());
    await fill(p, 'T1');
    answer = next;
    await fill(p, 'T2');
    assert.strictEqual(p.picked(), null);
    assert.strictEqual(p.$('#db-jobq').value, '');
  });
}
