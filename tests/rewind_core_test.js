// Tests for static/rewind_core.js: what a rewinder is told about a scan, and what happens to the marks.
const test = require('node:test');
const assert = require('node:assert');
const {verdict, createCollector, createRange, createOutbox} = require('../static/rewind_core.js');

const A = '300000000000000000000001';
const B = '300000000000000000000002';
const GO2 = 'E2004' + '0'.repeat(19);

/* ── what a scan is shown as ── */
const PIN = {job: 7, roll: 3};
const found = (extra = {}, result = 'found') => ({result, message: '', epc: A,
  roll: {job_id: 7, roll_number: 3, label_no: 204, quantity: 2500, position: 'middle', ...extra}});

test('a label on the pinned roll shows green with its number, and can be marked', () => {
  assert.deepStrictEqual(verdict(found(), PIN),
    {tone: 'good', title: 'Right roll', detail: 'Label 204 of 2,500', canMark: true, open: null});
});

test('the first and last label of a roll are called out, so the operator can match the sheet', () => {
  assert.strictEqual(verdict(found({label_no: 1, position: 'first'}), PIN).detail, 'Label 1 of 2,500 · FIRST');
  assert.strictEqual(verdict(found({label_no: 2500, position: 'last'}), PIN).detail, 'Label 2,500 of 2,500 · LAST');
});

test('a label from another roll of the job shows red, names the roll and offers to open it', () => {
  const v = verdict(found({roll_number: 4, label_no: 40}), PIN);
  assert.strictEqual(v.tone, 'bad');
  assert.strictEqual(v.title, 'Label 40 is from roll 4');
  assert.strictEqual(v.canMark, false);
  assert.deepStrictEqual(v.open, {job: 7, roll: 4});
});

test('a label found in a different job never shows green, even on the same roll number', () => {
  const v = verdict(found({job_id: 8}), PIN);
  assert.strictEqual(v.tone, 'bad');
  assert.strictEqual(v.canMark, false);
  assert.strictEqual(v.title, 'Other job');
  assert.strictEqual(v.detail, 'This label is from another job.');
  assert.strictEqual(verdict(found({job_id: 8, customer: 'Acme', job_ticket: '40133'}), PIN).detail,
                     'This label is from Acme, ticket 40133.');
});

test('a wrong or unusable tag shows red with the server\'s reason and cannot be marked', () => {
  for (const status of ['other_job', 'wrong_product', 'not_issued', 'invalid', 'tid', 'ambiguous', 'job_archived']) {
    const v = verdict({...found({}, status), message: 'Why ' + status}, PIN);
    assert.strictEqual(v.tone, 'bad', status);
    assert.strictEqual(v.detail, 'Why ' + status);
    assert.strictEqual(v.canMark, false, status);
    assert.strictEqual(v.open, null, status);
  }
});

test('an answer the page does not know about never shows green', () => {
  const v = verdict({...found({}, 'recalled'), message: 'Recalled by the customer.'}, PIN);
  assert.strictEqual(v.tone, 'bad');
  assert.strictEqual(v.detail, 'Recalled by the customer.');
  assert.strictEqual(v.canMark, false);
  assert.strictEqual(verdict({result: 'recalled'}, PIN).tone, 'bad');
  assert.strictEqual(verdict({result: 'found'}, PIN).tone, 'bad');          // found, but no roll to check
  assert.strictEqual(verdict(found(), {}).tone, 'bad');                     // nothing pinned to check against
});

test('a GO2 tag of this job shows amber, because it does not say which roll', () => {
  const v = verdict({result: 'job', message: '', epc: GO2, job_id: 7, status: null}, PIN);
  assert.strictEqual(v.tone, 'warn');
  assert.strictEqual(v.title, 'Right job. A GO2 tag doesn\'t say which roll');
  assert.strictEqual(v.canMark, false);
});

test('a GO2 tag of another job, or a job ticket, shows red and cannot be marked', () => {
  for (const [r, detail] of [
      [{result: 'job', message: '', epc: GO2, job_id: 8, customer: 'Acme'}, 'This GO2 tag is from Acme.'],
      [{result: 'job', message: '', epc: '40133', job_id: 7, customer: 'Acme'}, 'That\'s a job ticket. Leave this roll to open it.']]) {
    const v = verdict(r, PIN);
    assert.strictEqual(v.tone, 'bad');
    assert.strictEqual(v.canMark, false);
    assert.strictEqual(v.detail, detail);
  }
});

test('with no connection or a server error the scan says Not checked, never green, and can still be marked', () => {
  for (const r of [null, undefined, {error: 'Server error: boom'}]) {
    const v = verdict(r, PIN);
    assert.strictEqual(v.tone, 'unknown');
    assert.strictEqual(v.title, 'Not checked');
    assert.strictEqual(v.canMark, true);
    assert.strictEqual(v.open, null);
  }
});

/* ── one label per trigger pull ── */
test('two tags from one pull are refused, whether sent in one message or 100 ms apart', () => {
  let c = createCollector();
  c.push(A + '\r\n' + B + '\n', 0);
  assert.strictEqual(c.due(399), null);
  assert.deepStrictEqual(c.due(400), {kind: 'many', epcs: [A, B]});
  c = createCollector();
  c.push(A, 0); c.push(B, 100);
  assert.deepStrictEqual(c.due(500), {kind: 'many', epcs: [A, B]});
});

test('the same tag read twice in a pull counts once', () => {
  const c = createCollector();
  c.push(A + '\n' + A, 0); c.push(' ' + A + ' ', 100);
  assert.deepStrictEqual(c.due(500), {kind: 'one', epc: A});
});

test('a held trigger does not repeat the label for 1.5 s, but the next label is taken at once', () => {
  const c = createCollector();
  c.push(A, 0);
  assert.strictEqual(c.due(400).kind, 'one');
  assert.strictEqual(c.push(A, 1899), false);
  assert.strictEqual(c.due(3000), null);
  assert.strictEqual(c.push(B, 500), true);
  assert.deepStrictEqual(c.due(900), {kind: 'one', epc: B});
  assert.strictEqual(c.push(B, 2400), true);
});

test('one message with two different tags is refused even when one of them was just used', () => {
  for (const text of [A + '\n' + B, B + '\r\n' + A]) {
    const c = createCollector();
    c.push(A, 0);
    assert.strictEqual(c.due(400).kind, 'one');
    assert.strictEqual(c.push(text, 500), true);
    assert.deepStrictEqual(c.due(900), {kind: 'many', epcs: text.split(/\r?\n/)});
    assert.strictEqual(c.push(A + '\n' + A, 1000), false);    // the held trigger still says nothing by itself
  }
});

test('two tags typed slowly in one pull are still refused', () => {
  const c = createCollector();
  c.push(A, 0);
  for (let t = 50; t <= 1250; t += 50) { c.activity(t); assert.strictEqual(c.due(t), null); }
  c.push(B, 1250);
  assert.deepStrictEqual(c.due(1650), {kind: 'many', epcs: [A, B]});
  c.activity(2000); c.activity(2050);                        // typing with nothing read yet starts nothing
  assert.strictEqual(c.due(9000), null);
});

test('an empty read does nothing', () => {
  const c = createCollector();
  assert.strictEqual(c.push(' \n ', 0), false);
  assert.strictEqual(c.push(null, 0), false);
  assert.strictEqual(c.due(1000), null);
});

/* ── range ── */
const at = (label_no, extra) => found({label_no, ...extra});

test('a range covers both ends whichever one is scanned first', () => {
  for (const [a, b] of [[310, 318], [318, 310]]) {
    const r = createRange(), first = at(a);
    r.start(first);
    assert.strictEqual(r.state, first);
    assert.deepStrictEqual(r.step(at(b)), {from: 310, to: 318, count: 9});
    assert.strictEqual(r.state, null);
  }
});

test('a wrong second scan marks nothing and leaves the range open', () => {
  const r = createRange(), first = at(310);
  r.start(first);
  for (const wrong of [at(40, {roll_number: 4}), at(318, {job_id: 8}), {...at(318), result: 'other_job'}, null]) {
    assert.strictEqual(r.step(wrong), null);
    assert.strictEqual(r.state, first);
  }
  assert.strictEqual(r.step(at(318)).count, 9);
});

test('after Cancel, or with no first end, a scan does not make a range', () => {
  const r = createRange();
  assert.strictEqual(r.step(at(318)), null);
  r.start(at(310));
  r.cancel();
  assert.strictEqual(r.state, null);
  assert.strictEqual(r.step(at(318)), null);
  r.start(null);
  assert.strictEqual(r.state, null);
});

/* ── outbox ── */
const mark = (uid, operator = 'Dana') => ({uid, job_id: 7, body: {operator, roll_number: 3, epc_from: A}});

/* A device: its storage, the server's answers (one per post, default: saved; an Error means no reply) and what was sent. */
function device({stored = null, dbId = 'db-1', replies = []} = {}) {
  const d = {stored, sent: [], replies, full: false, changes: []};
  d.open = (id = dbId) => createOutbox({
    load: () => d.stored,
    save: text => { if (d.full) throw new Error('storage full'); d.stored = text; },
    post: async item => {
      d.sent.push(item);
      const reply = d.replies.length ? d.replies.shift() : ok(item.uid);
      const got = await (typeof reply === 'function' ? reply(item) : reply);
      if (got instanceof Error) throw got;
      return got;
    },
    dbId: id,
    onChange: () => d.changes.push(d.box.items().map(i => i.uid + ':' + i.state).join()),
  });
  d.box = d.open();
  return d;
}
const lost = new Error('no connection');
const ok = uid => ({status: 200, data: {uid}});
const refuse = (status, error, extra) => ({status, data: {error, ...extra}});
const uids = list => list.map(i => i.uid);
/* A reply that arrives when the test says so. */
function held() {
  let answer;
  const reply = new Promise(resolve => answer = resolve);
  return {reply: () => reply, answer};
}
const tick = () => new Promise(resolve => setImmediate(resolve));

test('a mark is kept with its database and operator, and survives a reload', () => {
  const d = device();
  const m = mark('u1');
  d.box.add(m);
  m.body.operator = 'Sam';                                   // the name is changed while the mark waits
  const want = [{uid: 'u1', db_id: 'db-1', job_id: 7, state: 'waiting', error: null,
                 body: {operator: 'Dana', roll_number: 3, epc_from: A, uid: 'u1', db_id: 'db-1'}}];
  assert.deepStrictEqual(d.box.items(), want);
  assert.deepStrictEqual(d.open().items(), want);
  assert.strictEqual(d.box.waiting(), 1);
});

test('a mark the device cannot save is not shown as saved', () => {
  const d = device();
  d.full = true;
  assert.throws(() => d.box.add(mark('u1')), /storage full/);
  assert.deepStrictEqual(d.box.items(), []);
  assert.strictEqual(d.box.waiting(), 0);
  assert.deepStrictEqual(d.changes, []);
});

test('marks are sent in the order made and cleared once saved', async () => {
  const d = device();
  d.box.add(mark('u1')); d.box.add(mark('u2'));
  await d.box.flush();
  assert.deepStrictEqual(uids(d.sent), ['u1', 'u2']);
  assert.deepStrictEqual(d.box.items(), []);
  assert.deepStrictEqual(d.open().items(), []);
  assert.deepStrictEqual(d.changes, ['u1:waiting', 'u1:waiting,u2:waiting', 'u2:waiting', '']);
});

test('no connection keeps the mark and those behind it, and the same ID is sent again', async () => {
  for (const reply of [lost, refuse(408), refuse(429)]) {
    const d = device({replies: [reply]});
    d.box.add(mark('u1')); d.box.add(mark('u2'));
    assert.strictEqual(await d.box.flush(), 'offline');
    assert.deepStrictEqual(uids(d.sent), ['u1']);
    assert.strictEqual(d.box.waiting(), 2);
    assert.strictEqual(await d.box.flush(), 'done');
    assert.deepStrictEqual(uids(d.sent), ['u1', 'u1', 'u2']);
    assert.strictEqual(d.box.waiting(), 0);
  }
});

test('a mark the server keeps failing on does not stop the others, and can be dismissed', async () => {
  const boom = refuse(500, 'boom');
  const d = device({replies: [boom]});
  d.box.add(mark('u1')); d.box.add(mark('u2'));
  assert.strictEqual(await d.box.flush(), 'server');
  assert.deepStrictEqual(uids(d.sent), ['u1', 'u2']);        // each tried once
  assert.deepStrictEqual(uids(d.box.items()), ['u1']);
  assert.strictEqual(d.box.waiting(), 1);
  d.replies.push(boom);
  assert.deepStrictEqual(await d.box.dismiss('u1'), {removed: true, onServer: null});
  assert.deepStrictEqual(d.open().items(), []);
});

test('a login or proxy page does not clear a mark', async () => {
  for (const data of [undefined, {}, '<html>', {uid: 'other'}]) {
    const d = device({replies: [{status: 200, data}]});
    d.box.add(mark('u1')); d.box.add(mark('u2'));
    assert.strictEqual(await d.box.flush(), 'server');
    assert.deepStrictEqual(uids(d.box.items()), ['u1']);
    assert.strictEqual(d.box.waiting(), 1);
  }
});

test('a refused mark stays in red with the server\'s reason, holds nothing up and is not resent', async () => {
  const d = device({replies: [refuse(400, 'Enter your name first'), refuse(409, 'That roll isn\'t in this job')]});
  d.box.add(mark('u1')); d.box.add(mark('u2')); d.box.add(mark('u3'));
  await d.box.flush();
  await d.box.flush();
  assert.deepStrictEqual(uids(d.sent), ['u1', 'u2', 'u3']);
  assert.deepStrictEqual(d.open().items().map(i => [i.uid, i.state, i.error]),
    [['u1', 'refused', 'Enter your name first'], ['u2', 'refused', 'That roll isn\'t in this job']]);
  assert.strictEqual(d.box.waiting(), 0);
});

test('a mark that was removed on the server or whose roll was reset says so and is never retried', async () => {
  const d = device({replies: [refuse(409, 'This mark was removed.', {dropped: true})]});
  d.box.add(mark('u1'));
  await d.box.flush();
  await d.open().flush();
  assert.strictEqual(d.sent.length, 1);
  const [item] = d.open().items();
  assert.deepStrictEqual([item.state, item.error, item.dropped], ['refused', 'This mark was removed.', true]);
});

test('sending twice at once saves each mark once, including one made while sending', async () => {
  const first = held();
  const d = device({replies: [first.reply]});
  d.box.add(mark('u1'));
  const one = d.box.flush(), two = d.box.flush();
  await tick();
  d.box.add(mark('u2'));
  const three = d.box.flush();
  first.answer(ok('u1'));
  await Promise.all([one, two, three]);
  assert.deepStrictEqual(uids(d.sent), ['u1', 'u2']);
  d.box.add(mark('u3'));                                     // and sending still works afterwards
  await d.box.flush();
  assert.deepStrictEqual(uids(d.sent), ['u1', 'u2', 'u3']);
});

test('sending an empty outbox does not stop later marks from being sent', async () => {
  const d = device();
  await d.box.flush();
  d.box.add(mark('u1'));
  await d.box.flush();
  assert.deepStrictEqual(uids(d.sent), ['u1']);
});

test('a mark saved by the server but not cleared on the device stays waiting and is sent again', async () => {
  const d = device();
  d.replies.push(item => { d.full = true; return ok(item.uid); });
  d.box.add(mark('u1')); d.box.add(mark('u2'));
  assert.strictEqual(await d.box.flush(), 'storage');
  assert.deepStrictEqual(uids(d.sent), ['u1']);
  assert.strictEqual(d.box.waiting(), 2);
  d.full = false;
  assert.strictEqual(await d.box.flush(), 'done');
  assert.deepStrictEqual(uids(d.sent), ['u1', 'u1', 'u2']);
  assert.strictEqual(d.box.waiting(), 0);
});

test('a mark is not sent when the device cannot note that it was', async () => {
  const d = device();
  d.box.add(mark('u1'));
  d.full = true;
  assert.strictEqual(await d.box.flush(), 'storage');
  assert.deepStrictEqual(d.sent, []);
  assert.strictEqual(d.box.waiting(), 1);
});

test('a mark that could not be read back after a reload is refused when made', () => {
  for (const [dbId, m] of [['db-1', mark(undefined)], ['db-1', mark('')], [null, mark('u1')], ['', mark('u1')]]) {
    const d = device({dbId});
    assert.throws(() => d.box.add(m), /can't be saved/);
    assert.strictEqual(d.stored, null);
    assert.deepStrictEqual(d.box.items(), []);
  }
});

/* ── two pages open on one device ── */
const two = opts => { const d = device(opts); return [d, d.box, d.open()]; };

test('a mark made in one page is not wiped by a mark made in the other', () => {
  const [d, a, b] = two();
  b.add(mark('u2'));
  a.add(mark('u3'));
  assert.deepStrictEqual(uids(d.open().items()), ['u2', 'u3']);
  assert.deepStrictEqual(uids(b.items()), ['u2', 'u3']);
  assert.strictEqual(b.waiting(), 2);
});

test('a mark dismissed in one page is not sent by the other', async () => {
  const [d, a, b] = two();
  a.add(mark('u1'));
  const c = d.open();                                        // a page opened while the mark was still waiting
  assert.deepStrictEqual(await a.dismiss('u1'), {removed: true, onServer: false});
  await c.flush();
  await b.flush();
  assert.deepStrictEqual(d.sent, []);
  assert.deepStrictEqual(b.items(), []);
});

test('a mark the other page is sending is not reported as never sent', async () => {
  const first = held();
  const [d, a, b] = two({replies: [first.reply]});
  b.add(mark('u1'));
  const sending = b.flush();
  await tick();
  assert.deepStrictEqual(await a.dismiss('u1'), {removed: true, onServer: true});
  first.answer(ok('u1'));
  await sending;
  assert.deepStrictEqual(d.open().items(), []);
});

test('a mark the other page already sent may be on the server', async () => {
  const [, a, b] = two();
  a.add(mark('u1'));
  await b.flush();
  assert.deepStrictEqual(await a.dismiss('u1'), {removed: true, onServer: null});
});

test('a mark made on a different database is shown in red and never sent', async () => {
  const d = device();
  d.box.add(mark('u1'));
  const other = d.open('db-2');
  d.box = other;
  assert.deepStrictEqual(other.items().map(i => [i.state, i.error]),
    [['refused', 'Saved for a different Job Manager database. Scan the label again.']]);
  assert.strictEqual(other.waiting(), 0);
  await other.flush();
  assert.deepStrictEqual(d.sent, []);
  assert.deepStrictEqual(await other.dismiss('u1'), {removed: true, onServer: false});
});

test('dismissing a mark that was never sent removes it and it is never sent', async () => {
  const first = held();
  const d = device({replies: [first.reply]});
  d.box.add(mark('u1')); d.box.add(mark('u2'));
  const sending = d.box.flush();
  await tick();
  assert.deepStrictEqual(await d.box.dismiss('u2'), {removed: true, onServer: false});
  first.answer(ok('u1'));
  await sending;
  assert.deepStrictEqual(uids(d.sent), ['u1']);
});

test('dismissing a refused mark removes it', async () => {
  const d = device({replies: [refuse(409, 'No')]});
  d.box.add(mark('u1'));
  await d.box.flush();
  assert.deepStrictEqual(await d.box.dismiss('u1'), {removed: true, onServer: false});
  assert.deepStrictEqual(d.open().items(), []);
});

test('dismissing a mark while it is being sent waits, then says whether the server has it', async () => {
  for (const [reply, want, left] of [
      [ok('u1'), {removed: true, onServer: true}, []],
      [refuse(409, 'No'), {removed: true, onServer: false}, []],
      [lost, {removed: false, onServer: null}, ['u1']],
      [refuse(500, 'boom'), {removed: true, onServer: null}, []]]) {
    const first = held();
    const d = device({replies: [first.reply]});
    d.box.add(mark('u1'));
    d.box.flush();
    await tick();
    let answer;
    const gone = d.box.dismiss('u1').then(a => answer = a);
    await tick();
    assert.strictEqual(answer, undefined);
    first.answer(reply);
    await gone;
    assert.deepStrictEqual(answer, want);
    assert.deepStrictEqual(uids(d.box.items()), left);
    await d.box.flush();
    assert.strictEqual(d.sent.length, left.length ? 2 : 1);
  }
});

test('dismissing a mark just after the server saved it tells the page to delete it there too', async () => {
  const d = device();
  d.box.add(mark('u1'));
  await d.box.flush();
  assert.deepStrictEqual(await d.box.dismiss('u1'), {removed: true, onServer: true});
});

test('a mark whose reply was lost is not dropped from the device alone, even after a reload', async () => {
  const d = device({replies: [lost, lost]});
  d.box.add(mark('u1'));
  await d.box.flush();                                       // the server may have saved it
  const box = d.box = d.open();
  assert.deepStrictEqual(await box.dismiss('u1'), {removed: false, onServer: null});
  assert.strictEqual(box.waiting(), 1);
  assert.deepStrictEqual(await box.dismiss('u1'), {removed: true, onServer: true});   // connection back
  assert.deepStrictEqual(box.items(), []);
});

test('a removal the device cannot save is reported and the mark stays', async () => {
  const d = device();
  d.box.add(mark('u1'));
  d.full = true;
  await assert.rejects(d.box.dismiss('u1'), /storage full/);
  assert.deepStrictEqual(uids(d.box.items()), ['u1']);
});

test('unreadable saved marks are reported and kept until a new mark is made', async () => {
  for (const bad of ['{not json', '{"a":1}', '[null]', '[{"uid":"u1"}]']) {
    const d = device({stored: bad});
    assert.deepStrictEqual(d.box.items(), []);
    assert.strictEqual(d.box.unreadable, bad);
    await d.box.flush();
    await d.box.dismiss('u1');
    assert.strictEqual(d.stored, bad);
    d.box.add(mark('u2'));
    assert.deepStrictEqual(uids(d.open().items()), ['u2']);
  }
  for (const nothing of [null, undefined, '']) {
    assert.strictEqual(device({stored: nothing}).box.unreadable, undefined);
  }
});

test('storage that cannot be read does not stop the page from opening', () => {
  const box = createOutbox({load: () => { throw new Error('blocked'); }, save: () => {}, post: async () => {},
                            dbId: 'db-1', onChange: () => {}});
  assert.deepStrictEqual(box.items(), []);
  assert.ok(box.unreadable);
  assert.throws(() => box.add(mark('u1')), /blocked/);       // never written over what can't be read
});
