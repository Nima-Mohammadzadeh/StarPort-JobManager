// Tests for the Proofs list state text (templates/index.html).
const test = require('node:test');
const assert = require('node:assert');
const fs = require('node:fs');
const path = require('node:path');

const html = fs.readFileSync(path.join(__dirname, '..', 'templates', 'index.html'), 'utf8');
const m = html.match(/\/\* proofs-logic:start \*\/([\s\S]*?)\/\* proofs-logic:end \*\//);
assert.ok(m, 'proofs-logic markers not found in templates/index.html');
const {proofStateText, proofStateClass} = new Function(m[1] + '; return {proofStateText, proofStateClass};')();

const p = (approved_n, pending_n, pending_state, versions) => ({approved_n, pending_n, pending_state, versions});

test('proofStateText', () => {
  assert.strictEqual(proofStateText(p(1, null, null, 1)), 'Approved');
  assert.strictEqual(proofStateText(p(2, null, null, 3)), 'Approved (v2)');
  assert.strictEqual(proofStateText(p(2, 3, 'awaiting', 3)), 'Approved (v2), v3 awaiting approval');
  assert.strictEqual(proofStateText(p(2, 3, 'draft', 3)), 'Approved (v2), v3 in draft');
  assert.strictEqual(proofStateText(p(null, 1, 'awaiting', 1)), 'Awaiting approval');
  assert.strictEqual(proofStateText(p(null, 2, 'awaiting', 2)), 'Awaiting approval (v2)');
  assert.strictEqual(proofStateText(p(null, 1, 'draft', 1)), 'Draft');
  assert.strictEqual(proofStateText(p(null, null, null, 2)), 'Superseded');
});

test('proofStateClass', () => {
  assert.strictEqual(proofStateClass(p(2, 3, 'awaiting', 3)), 'wait');
  assert.strictEqual(proofStateClass(p(null, 1, 'draft', 1)), 'draft');
  assert.strictEqual(proofStateClass(p(1, null, null, 1)), 'ok');
});
