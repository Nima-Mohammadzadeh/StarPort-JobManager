// The warning on a job whose proof is no longer the approved one (templates/index.html, proof-band block).
const test = require('node:test');
const assert = require('node:assert');
const fs = require('node:fs');
const path = require('node:path');

const html = fs.readFileSync(path.join(__dirname, '..', 'templates', 'index.html'), 'utf8');
const m = html.match(/\/\* proof-band:start \*\/([\s\S]*?)\/\* proof-band:end \*\//);
assert.ok(m, 'proof-band markers not found in templates/index.html');
const {proofBand, proofWords} = new Function('const esc = s => String(s).replace(/</g, "&lt;");' + m[1] + '; return {proofBand, proofWords};')();
const p = o => ({state: 'outdated', stale: true, kept: false, title: 'This job has an outdated proof', text: 'The job has v1, but v2 is approved now', ...o});

test('nothing shows without a proof, or when it is current or kept', () => {
  assert.strictEqual(proofBand({id: 1, proof: null}), '');
  assert.strictEqual(proofBand({id: 1, proof: p({stale: false})}), '');
});
test('an outdated proof can be replaced or kept', () => {
  const h = proofBand({id: 7, proof: p()});
  assert.match(h, /proofGet\(7, this\)/); assert.match(h, /proofKeep\(7, this\)/); assert.match(h, /v2 is approved now/);
});
test('with no approved proof there is nothing to get', () => {
  const h = proofBand({id: 7, proof: p({state: 'unapproved'})});
  assert.ok(!h.includes('proofGet(')); assert.match(h, /proofKeep\(7, this\)/);
});
test('Job info says when the proof was kept', () => {
  assert.strictEqual(proofWords(null), '');
  assert.match(proofWords(p({kept: true, stale: false})), /Kept for this job$/);
});
