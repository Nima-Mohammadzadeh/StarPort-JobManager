// Tests for the "You may already have this order" question (templates/index.html, same-order-logic block).
const test = require('node:test');
const assert = require('node:assert');
const fs = require('node:fs');
const path = require('node:path');

const html = fs.readFileSync(path.join(__dirname, '..', 'templates', 'index.html'), 'utf8');
const block = html.match(/\/\* same-order-logic:start \*\/([\s\S]*?)\/\* same-order-logic:end \*\//)[1];
const esc = s => String(s ?? '').replace(/&/g, '&amp;').replace(/</g, '&lt;');
const draw = new Function('esc', 'fmt', block + '; return sameOrderHtml;')(esc, n => Number(n).toLocaleString('en-US'));
const job = o => ({id: 7, job_number: 'JOB-0007', job_ticket: '40133', title: 'Hang tag', po_number: '88213', quantity: 12000, status: 'Pending', created_at: '2026-12-21 09:00:00', created_by: 'Sam', ...o});

test('New job: one earlier job, with what tells it apart and a way to open it', () => {
  const h = draw([{row: 0, jobs: [job()]}]);
  assert.match(h, /<b>40133<\/b> Hang tag, PO 88213, 12,000 labels\. Pending, made on 12\/21\/2026 by Sam\./);
  assert.match(h, /data-open="7">Open 40133</);
  assert.doesNotMatch(h, /Row/);
});
test('a job with no ticket, quantity or name goes by its job number', () => {
  const h = draw([{row: 0, jobs: [job({job_ticket: null, quantity: null, created_by: null})]}]);
  assert.match(h, /<b>JOB-0007<\/b> Hang tag, PO 88213\. Pending, made on 12\/21\/2026\./);
});
test('a PO typed with PO in front is not shown twice', () => assert.match(draw([{row: 0, jobs: [job({po_number: 'PO# 88213'})]}]), /, PO 88213,/));
test('Batch add: each row is named and a long list is cut short', () => {
  const h = draw(Array.from({length: 10}, (_, i) => ({row: i + 1, jobs: [job(), job({id: 8})]})));
  assert.strictEqual((h.match(/data-open/g) || []).length, 8);
  assert.match(h, /Row 8<[\s\S]*And 1 more\.[\s\S]*And 2 more rows\./);
  assert.doesNotMatch(h, /Row 9</);
});
test('what people typed is escaped', () => assert.doesNotMatch(draw([{row: 0, jobs: [job({title: '<img src=x>'})]}]), /<img/));
