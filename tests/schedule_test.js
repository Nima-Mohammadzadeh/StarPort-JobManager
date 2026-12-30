// Tests for Match schedule's page logic (static/schedule.js): which lines are compared, and what New job is filled in with.
const test = require('node:test');
const assert = require('node:assert');
const fs = require('node:fs');
const path = require('node:path');

const js = fs.readFileSync(path.join(__dirname, '..', 'static', 'schedule.js'), 'utf8');
const m = js.match(/\/\* schedule-logic:start[\s\S]*?\*\/([\s\S]*?)\/\* schedule-logic:end \*\//);
assert.ok(m, 'schedule-logic markers not found');
const {schedLines, schedHeading, schedProblem, schedIn, schedNewJob, schedShort} = new Function(m[1] + '; return {schedLines, schedHeading, schedProblem, schedIn, schedNewJob, schedShort};')();

const table = [['Schedule', '', ''], ['Job', 'Dept', 'Qty'], ['1', 'RFID', '5'], ['2', 'Press', '6'], ['3', 'rfid enc', '']];
test('only the lines under the headings, and only those asked for', () => {
  assert.deepStrictEqual(schedLines(table, 1, {ticket: 0, quantity: 2}, null), {rows: [{ticket: '1', quantity: '5'}, {ticket: '2', quantity: '6'}, {ticket: '3'}], others: []});
  assert.deepStrictEqual(schedLines(table, 1, {ticket: 0}, {column: 1, text: ' rfid '}), {rows: [{ticket: '1'}, {ticket: '3'}], others: ['2']});
});
test('a column without a heading goes by its letter', () => {
  assert.strictEqual(schedHeading(table, 0, 0), 'Schedule');
  assert.strictEqual(schedHeading(table, 0, 2), 'Column C');
  assert.strictEqual(schedHeading([Array(30).fill('')], 0, 27), 'Column AB');
});
test('the ticket column is needed, and no column is used twice', () => {
  assert.match(schedProblem({}, null), /job ticket/);
  assert.match(schedProblem({ticket: 0, quantity: 0}, null), /same column/);
  assert.match(schedProblem({ticket: 0}, {column: 1, text: ' '}), /All lines/);
  assert.strictEqual(schedProblem({ticket: 0, quantity: 1}, {column: 2, text: 'x'}), '');
});
test('a ticket shows under each thing that is different', () => {
  const t = {kinds: ['quantity', 'due']};
  assert.deepStrictEqual(['fix', 'missing', 'quantity', 'due', 'match'].map(k => schedIn(t, k)), [true, false, true, true, false]);
  assert.ok(schedIn({kinds: []}, 'match'));
});
test('New job: our spelling of the customer, and the first 0 Excel drops from a UPC', () => {
  const t = {ticket: '40162', due_date: null, customer: 'CONTOSO', title: 'Tag', po_number: '', part_number: '', label_size: '', upc: '36000291452', quantity: 8000};
  const v = schedNewJob(t, ['Contoso'], u => u === '036000291452' ? null : 'bad');
  assert.deepStrictEqual([v.customer, v.upc, v.qty, v.due], ['Contoso', '036000291452', '8000', '']);
  assert.strictEqual(schedNewJob({...t, upc: '12345678901'}, [], () => 'bad').upc, '12345678901');
});
test('missing labels count what was added, and never go below 0', () => {
  assert.strictEqual(schedShort({quantity: 1500, job: {quantity: 1000, added: 200}}), 300);
  assert.strictEqual(schedShort({quantity: 500, job: {quantity: 1000, added: 0}}), 0);
  assert.strictEqual(schedShort({quantity: 500, job: null}), 0);
});
