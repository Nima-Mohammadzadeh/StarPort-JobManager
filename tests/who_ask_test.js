// Who do I ask?: who shows for a shift, and the message that is copied (static/who-ask.js).
const test = require('node:test');
const assert = require('node:assert');
const fs = require('node:fs');
const path = require('node:path');

const js = fs.readFileSync(path.join(__dirname, '..', 'static', 'who-ask.js'), 'utf8');
const m = js.match(/\/\* who-ask-logic:start[^\n]*\n([\s\S]*?)\/\* who-ask-logic:end \*\//);
assert.ok(m, 'who-ask-logic markers not found');
const {waSteps, waMessage} = new Function(m[1] + '; return {waSteps, waMessage};')();

const p = (role, name, shift, phone = '') => ({role, name, shift, phone, email: '', note: ''});
const data = {roles: [{key: 'lead', name: 'Encoding Lead'}, {key: 'tech', name: 'Quality technician'}, {key: 'boss', name: 'Quality manager'}],
  people: [p('lead', 'Ann', 'day', '1'), p('lead', 'Bo', 'night', '2'), p('tech', 'Cy', 'day', '3')], now: null};
const topic = {steps: ['lead', 'tech', 'boss']};
const names = s => s.map(x => x.people.map(y => y.name));

test('only people of the picked shift show, and both shifts until one is picked', () => {
  assert.deepStrictEqual(names(waSteps(topic, data, 'day')), [['Ann'], ['Cy'], []]);
  assert.deepStrictEqual(names(waSteps(topic, data, '')), [['Ann', 'Bo'], ['Cy'], []]);
});
test('a gap on this shift is told apart from a role nobody has', () => {
  assert.deepStrictEqual(waSteps(topic, data, 'night').map(s => s.other), [false, true, false]);
});
test("the shift board's lead comes first, with the phone number from the list when it has one", () => {
  const on = leads => ({...data, now: {day: '2027-01-04', shift: 'day', leads}});
  assert.strictEqual(waSteps(topic, on(['bo']), 'day')[0].people[0].phone, '2');
  assert.deepStrictEqual(names(waSteps(topic, on(['Zed']), 'day'))[0], ['Zed']);
  assert.deepStrictEqual(names(waSteps(topic, on([]), 'day'))[0], ['Ann']);
  assert.deepStrictEqual(names(waSteps(topic, on(['Zed']), 'night'))[0], ['Bo']);      // the board spoke of the other shift
});
test('the message holds the job details that are known, and nothing blank', () => {
  const job = {job_ticket: '40121', job_number: 'JOB-0001', customer: 'Acme', title: 'Tag', upc: null, po_number: '', quantity: 12000, due_date: '2027-01-08', status: 'In Progress'};
  assert.strictEqual(waMessage({topic: 'Quality', text: ' Faint print ', job, roll: {number: 4, of: 12, printer: 'P1'}, from: 'Sam'}),
    'I need help with: Quality\n\nFaint print\n\nTicket: 40121\nJob: JOB-0001\nCustomer: Acme\nItem: Tag\nQuantity ordered: 12,000\nDue: 2027-01-08\nStatus: In Progress\nRoll: 4 of 12, P1\n\nFrom Sam');
  assert.strictEqual(waMessage({topic: 'Proof', text: '', job: null, roll: null, from: ''}), 'I need help with: Proof');
});
