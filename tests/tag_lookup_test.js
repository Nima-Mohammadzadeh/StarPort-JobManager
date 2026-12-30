// Tests for what the "What is this tag?" window shows (templates/index.html).
const test = require('node:test');
const assert = require('node:assert');
const fs = require('node:fs');
const path = require('node:path');

const html = fs.readFileSync(path.join(__dirname, '..', 'templates', 'index.html'), 'utf8');
const m = html.match(/\/\* tag-logic:start \*\/([\s\S]*?)\/\* tag-logic:end \*\//);
assert.ok(m, 'tag-logic markers not found in templates/index.html');
const {tagView, tagIsFull, saysText} = new Function(m[1] + '; return {tagView, tagIsFull, saysText};')();
const ROLL = {job_id: 7, job_ticket: '40133', customer: 'Northwind', title: 'Hang tag', roll_number: 4, rolls_total: 12, label_no: 212,
  quantity: 1000, status: 'running', job_status: 'In Progress', serial: 3212, upc: '719195001340', archived: false};

test('a found tag shows its roll and label, and goes to the roll', () => {
  const v = tagView({result: 'found', message: '', epc: 'E', roll: ROLL});
  assert.strictEqual(v.chip, 'Found');
  const [c] = v.cards;
  assert.deepStrictEqual([c.ticket, c.roll, c.rolls, c.label, c.labels, c.toRoll], ['40133', 4, 12, 212, 1000, true]);
});
test('an archived or cancelled job has no roll to go to', () => {
  assert.strictEqual(tagView({result: 'found', roll: {...ROLL, archived: true}}).cards[0].toRoll, false);
  assert.strictEqual(tagView({result: 'found', roll: {...ROLL, job_status: 'Cancelled'}}).cards[0].toRoll, false);
});
test('a wrong filter value keeps the reason and the roll', () => {
  const v = tagView({result: 'wrong_filter', message: 'Wrong EPC filter value', roll: ROLL});
  assert.deepStrictEqual([v.chip, v.text, v.cards.length], ['Wrong filter value', 'Wrong EPC filter value', 1]);
});
test('a tag on several rolls lists them, without telling anyone to open the job first', () => {
  const v = tagView({result: 'ambiguous', message: 'Open the job first, then scan.', rolls: [ROLL, {...ROLL, job_id: 8}]});
  assert.strictEqual(v.cards.length, 2);
  assert.ok(!/first, then scan/.test(v.text));
});
test('a ticket or a GO2 tag shows the job only', () => {
  const [c] = tagView({result: 'job', job_id: 7, job_ticket: 'G7', status: 'On Hold'}).cards;
  assert.deepStrictEqual([c.job_id, c.roll, c.toRoll, c.job_status], [7, null, false, 'On Hold']);
  assert.strictEqual(tagView({result: 'job_archived', job_id: 7, message: 'x'}).cards[0].archived, true);
});
test('anything else shows the message and no job', () => {
  for (const result of ['not_issued', 'tid', 'invalid', 'something new']) {
    const v = tagView({result, message: 'Why'});
    assert.deepStrictEqual([v.text, v.cards.length], ['Why', 0]);
  }
});
test('the tag is shown back only when it is a number, not plain words', () => {
  assert.strictEqual(tagView({result: 'invalid', epc: 'HELLOTHERE'}).epc, '');
  assert.strictEqual(tagView({result: 'invalid', epc: '30342BE56C00'}).epc, '30342BE56C00');
});
test('only a whole EPC looks itself up', () => {
  assert.ok(tagIsFull('30342be56c0021860db88401') && tagIsFull('0x3034 2BE5 6C00 2186 0DB8 8401'));
  for (const v of ['', '40133', '30342BE56C0021860DB8840', '30342BE56C0021860DB88401F']) assert.ok(!tagIsFull(v), v);
});
const SAYS = {kind: 'SGTIN-96', about: 'an item', prefix_digits: 6, rows: [['UPC', '614141123452'], ['Serial', '007']], problem: null};
test('a good EPC that is not ours says so, and is taken apart', () => {
  const v = tagView({result: 'invalid', message: 'Why', epc: '3034F4F4E4F4F4F4F4F4F4F4', says: SAYS});
  assert.deepStrictEqual([v.chip, v.says], ['Not made here', SAYS]);
  assert.strictEqual(saysText(v), 'EPC: 3034F4F4E4F4F4F4F4F4F4F4\nKind: SGTIN-96, an item\nUPC: 614141123452\nSerial: 007');
});
test('a found tag stays found, and a broken EPC has nothing to take apart', () => {
  assert.strictEqual(tagView({result: 'found', roll: ROLL, says: SAYS}).chip, 'Found');
  const v = tagView({result: 'invalid', message: 'Misread', says: {...SAYS, rows: [], problem: 'x'}});
  assert.deepStrictEqual([v.chip, v.says], ['Not found', null]);
});
