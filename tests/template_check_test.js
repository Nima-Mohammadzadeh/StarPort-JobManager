// The job's template next to its approved proof (templates/index.html, template-check block).
const test = require('node:test');
const assert = require('node:assert');
const fs = require('node:fs');
const path = require('node:path');

const html = fs.readFileSync(path.join(__dirname, '..', 'templates', 'index.html'), 'utf8');
const m = html.match(/\/\* template-check:start \*\/([\s\S]*?)\/\* template-check:end \*\//);
assert.ok(m, 'template-check markers not found in templates/index.html');
const tcHtml = new Function('const esc = s => String(s).replace(/</g, "&lt;");' + m[1] + '; return tcHtml;')();
const job = {id: 7, job_ticket: '40133', customer: 'Acme', upc: '012345678905', label_size: '2" x 1"'};
const d = (t, p) => ({template: {id: 3, name: 'Acme_2x1', has: true, why: null, notes: [], ...t}, proof: {file: 'PF-1 a#b.pdf', text: 'v1', stale: false, ...p}});

test('shows the picture and the PDF, with odd file names kept whole', () => {
  const h = tcHtml(d(), job);
  assert.match(h, /src="\/api\/templates\/3\/thumbnail/);
  assert.match(h, /iframe[^>]*src="\/api\/jobs\/7\/file\/Proof\/PF-1%20a%23b\.pdf#toolbar=0/);
  assert.match(h, /40133 · Acme · UPC 012345678905/);
  assert.doesNotMatch(h, /warnbox/);
});
test('says so when the PDF is missing', () => {
  const h = tcHtml(d({}, {file: null}), job);
  assert.match(h, /PDF is not in the job folder/);
  assert.doesNotMatch(h, /<iframe/);
});
test('warnings come first and are escaped', () => {
  const h = tcHtml(d({notes: ['newer <file>']}, {stale: true, text: 'The job has v1, but v2 is approved now'}), job);
  assert.match(h, /v2 is approved now\./); assert.match(h, /newer &lt;file>/);
  assert.ok(h.indexOf('warnbox') < h.indexOf('tc-two'));
});
