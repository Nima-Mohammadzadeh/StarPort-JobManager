// Tests for the Where is my order? page (templates/orders.html).
const test = require('node:test');
const assert = require('node:assert');
const fs = require('node:fs');
const path = require('node:path');

const html = fs.readFileSync(path.join(__dirname, '..', 'templates', 'orders.html'), 'utf8');
const logic = html.match(/\/\* orders-logic:start[\s\S]*?\*\/([\s\S]*?)\/\* orders-logic:end \*\//)[1];
const esc = html.match(/^const esc = .*$/m)[0];
const {orderCard, foundText} = new Function(`${esc} ${logic}; return {orderCard, foundText};`)();
const order = more => ({po: '88120', ticket: '40133', customer: 'Northwind Retail', kind: 'running', where: 'Printing now, 14 of 24 rolls done',
  due: '2027-01-08', proof: 'Proof approved', proof_date: '2026-12-22', rolls_done: 14, rolls: 24, quantity: 12000, ...more});

test('an order that is printing', () => {
  const card = orderCard(order(), 2026);
  for (const words of ['PO 88120, Northwind Retail', 'Printing now, 14 of 24 rolls done', 'Due Jan 8, 2027', 'Proof approved Dec 22', '12,000 labels', 'width:58%'])
    assert.ok(card.includes(words), words);
});
test('a hold says why, or that nobody said', () => {
  const hold = {kind: 'hold', where: 'On hold', rolls: null};
  assert.match(orderCard(order({...hold, hold: {reason: 'Missing info', since: '2026-12-28'}}), 2026), /Reason: Missing info, since Dec 28/);
  assert.match(orderCard(order({...hold, hold: {reason: null, since: null}}), 2026), /No reason given yet</);
});
test('no PO, late, and nothing else known', () => {
  const card = orderCard({ticket: 'JOB-0007', customer: 'Acme', kind: 'waiting', where: 'Not started yet', due: '2026-12-01', late: true}, 2026);
  assert.match(card, /<h2>Acme<\/h2>/);
  assert.match(card, /class="late">Was due Dec 1</);
  assert.doesNotMatch(card, /undefined|null|NaN/);
});
test('typed text is never read as markup', () => {
  const card = orderCard(order({customer: '<img src=x>', item: '"><u>', po: '<b>'}), 2026);
  for (const tag of ['<img', '<u>', '<b>']) assert.ok(!card.includes(tag), tag);
});
test('the line above the list', () => {
  assert.match(foundText({total: 0, orders: []}, '9', '1:00 PM'), /Nothing found for "9"/);
  assert.equal(foundText({total: 1, orders: [1]}, '9', '1:00 PM'), '1 order. Updated 1:00 PM.');
  assert.match(foundText({total: 1200, orders: [1, 2]}, '9', '1:00 PM'), /first 2 of 1,200 orders/);
});
