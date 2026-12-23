// Tests for static/rewind_page.js: rewinding one roll, from the first scan to Finish and Send, without a browser.
const test = require('node:test');
const assert = require('node:assert');
const {createRewinder, cardHtml, rowsHtml, noticeHtml} = require('../static/rewind_page.js');

const epc = n => '3000000000000000' + String(n).padStart(8, '0');
const KEY = {operator: 'jm_rewind_operator', roll: 'jm_rewind_roll', outbox: 'jm_rewind_outbox', db: 'jm_rewind_db',
             removals: 'jm_rewind_removals'};
const NO_NET = new Error('no connection');
const tick = () => new Promise(resolve => setImmediate(resolve));
/* An answer that arrives when the test says so. */
function held() {
  let answer;
  const reply = new Promise(resolve => answer = resolve);
  return {reply, answer};
}

/* Job 7: roll 3 holds serials 1001 to 3500, roll 4 the next 2500. */
const roll = (n, extra) => ({roll_number: n, quantity: 2500, serial_start: n * 2500 - 6499, serial_end: n * 2500 - 4000,
  epc_start: epc(n * 2500 - 6499), epc_end: epc(n * 2500 - 4000), status: 'complete', rewound_at: null, resets: 0, can_mark: true, bad_labels: 0, ...extra});
const job = (rolls = [roll(3), roll(4)], extra) => ({job: {id: 7, customer: 'Acme', job_ticket: '40133', status: 'In Progress', archived_at: null, ...extra}, rolls});
const label = n => ({status: 200, data: {result: 'found', message: '', epc: epc(1000 + n),
  roll: {job_id: 7, roll_number: n > 2500 ? 4 : 3, label_no: n > 2500 ? n - 2500 : n, quantity: 2500, position: n === 1 ? 'first' : 'middle'}}});
const item = (uid, n, extra) => ({uid, roll_number: 3, serial_from: 1000 + n, serial_to: 1000 + n, label_from: n, label_to: n, reason: null, warning: null, ...extra});
const draft = (items, who = 'Dana') => ({id: 1, seq: null, status: 'draft', created_by: who, items});

/* A device and its server. `d.on` answers a call by method and path; the default server knows labels and saves marks. */
function device({stored = {}, on = {}, pinned = true} = {}) {
  const d = {stored: {[KEY.operator]: 'Dana', ...stored}, calls: [], went: [], sounds: [], offline: false, clock: 1000, refreshed: 0, broken: false};
  const answers = {
    'GET /api/rewind/config': () => ({status: 200, data: {rewinders: ['Dana', 'Lee'], db_id: 'db-1'}}),
    'POST /api/rewind/lookup': b => label(Number(b.raw.slice(-8)) - 1000),
    'POST /api/jobs/7/reprints/marks': b => ({status: 200, data: item(b.uid, b.label_from || 0, {label_to: b.label_to})}),
    'POST /api/jobs/7/rolls/3/rewound': () => ({status: 200, data: {success: true}}),
    'POST /api/jobs/7/reprints/send': () => ({status: 200, data: {seq: 2, labels: 1}}),
    DELETE: () => ({status: 200, data: {success: true}}), ...on};
  d.on = answers;
  let ids = 0;
  d.open = () => createRewinder({
    get: k => { if (d.broken) throw new Error('blocked'); return k in d.stored ? d.stored[k] : null; },
    set: (k, v) => { if (d.broken) throw new Error('full'); if (v === null) delete d.stored[k]; else d.stored[k] = v; },
    request: async (method, url, body, ms) => {
      d.calls.push({call: method + ' ' + url, body, ms});
      if (d.offline) throw NO_NET;
      const got = await (answers[method + ' ' + url] || answers[method])(body, url);
      if (got instanceof Error) throw got;
      return got;
    },
    now: () => d.clock, newId: () => 'u' + ++ids, isOffline: () => d.offline, changed: () => {},
    feedback: good => d.sounds.push(good), refresh: () => { d.refreshed++; }, go: h => d.went.push(h)});
  d.r = d.open();
  d.calledTo = part => d.calls.filter(c => c.call.includes(part));
  d.scan = async text => { d.r.scan(text); d.clock += 400; d.r.tick(); await tick(); await tick(); };
  d.next = async text => { d.clock += 2000; await d.scan(text); };
  d.ready = async (data = job(), requests = []) => {
    await d.r.connect();
    d.r.sync(data, requests, d.clock);
    if (pinned) d.r.start(data, 3);
    d.calls.length = 0;
    return d;
  };
  return d;
}
const rows = d => d.r.state().rows.map(r => [r.text, r.state]);
const settle = async () => { for (let i = 0; i < 8; i++) await tick(); };

/* ── scanning ── */
test('a label on the roll shows green and can be marked, and is looked up in this job within 5 seconds', async () => {
  const d = await device().ready();
  await d.scan(epc(1204));
  const s = d.r.state();
  assert.deepStrictEqual([s.card.tone, s.card.title, s.card.detail, s.canMark, s.canRange], ['good', 'Right roll', 'Label 204 of 2,500', true, true]);
  assert.deepStrictEqual(d.calls, [{call: 'POST /api/rewind/lookup', body: {raw: epc(1204), job_id: 7}, ms: 5000}]);
  assert.deepStrictEqual(d.sounds, [true]);
});

test('from the moment a new tag is read, the label before it can no longer be marked', async () => {
  const d = await device().ready();
  await d.scan(epc(1204));
  d.r.scan(epc(1205));
  assert.strictEqual(d.r.state().canMark, false);
  assert.strictEqual(d.r.state().card.title, 'Checking…');
  d.r.markBad();
  assert.deepStrictEqual(rows(d), []);
});

test('a slow reply never replaces a newer scan', async () => {
  const slow = held();
  const d = await device().ready();
  const normal = d.on['POST /api/rewind/lookup'];
  d.on['POST /api/rewind/lookup'] = b => b.raw === epc(1001) ? slow.reply : normal(b);
  await d.scan(epc(1001));
  await d.scan(epc(1205));
  slow.answer(label(1));
  await settle();
  assert.strictEqual(d.r.state().card.detail, 'Label 205 of 2,500');
});

test('a slow reply that arrives after a refused pull, or after leaving, shows nothing', async () => {
  for (const next of [d => d.scan(epc(1001) + '\n' + epc(1002)), async d => d.r.leave()]) {
    const slow = held();
    const d = await device({on: {'POST /api/rewind/lookup': () => slow.reply}}).ready();
    await d.scan(epc(1204));
    await next(d);
    slow.answer(label(204));
    await settle();
    assert.notStrictEqual((d.r.state().card || {}).tone, 'good');
    assert.strictEqual(d.r.state().canMark, false);
  }
});

test('several labels in one pull are never good and none is used, however they arrive', async () => {
  for (const text of [epc(1204) + '\r\n' + epc(1205), epc(1204) + epc(1205)]) {
    const d = await device().ready();
    await d.scan(epc(1300));
    await d.scan(text);
    const s = d.r.state();
    assert.deepStrictEqual([s.card.tone, s.card.title, s.canMark, s.canRange], ['bad', 'Several labels', false, false]);
    assert.strictEqual(d.calledTo('lookup').length, 1);
  }
});

test('typing keeps the pull open, so two tags typed slowly are refused', async () => {
  const d = await device().ready();
  d.r.scan(epc(1204));
  for (let i = 0; i < 25; i++) { d.clock += 50; d.r.activity(); d.r.tick(); }
  await d.scan(epc(1205));
  assert.strictEqual(d.r.state().card.title, 'Several labels');
});

test('with no connection, or a server error, the tag is not checked and its raw EPC can be marked', async () => {
  for (const reply of [NO_NET, {status: 500, data: {error: 'Server error'}}]) {
    const d = await device({on: {'POST /api/rewind/lookup': () => reply}}).ready();
    await d.scan(epc(1204));
    assert.strictEqual(d.r.state().card.title, 'Not checked');
    d.offline = true;
    assert.strictEqual(d.r.state().canMark, true);
    assert.strictEqual(d.r.state().canRange, false);
    d.r.markBad();
    await settle();
    assert.strictEqual(d.calledTo('/marks')[0].body.epc_from, epc(1204));
    assert.deepStrictEqual(rows(d), [['Tag ending 01204', 'waiting']]);
  }
});

test('a job ticket is not opened while rewinding, and says to leave first', async () => {
  const d = await device({on: {'POST /api/rewind/lookup': () => ({status: 200, data: {result: 'job', message: '', epc: '40133', job_id: 7}})}}).ready();
  await d.scan('40133');
  assert.strictEqual(d.r.state().card.detail, 'That\'s a job ticket. Leave this roll to open it.');
  assert.deepStrictEqual(d.went, []);
});

test('a label from another roll of the job offers to leave and open that roll', async () => {
  const d = await device().ready();
  await d.scan(epc(3540));
  assert.strictEqual(d.r.state().card.title, 'Label 40 is from roll 4');
  assert.strictEqual(d.r.state().canMark, false);
  d.r.openOther();
  assert.strictEqual(d.r.state().pin, null);
  assert.deepStrictEqual(d.went, ['#/job/7/roll/4']);
});

/* ── marks ── */
test('a mark carries its name, reason, roll and reset count, and reaches the server once however fast the taps', async () => {
  const d = await device().ready(job([roll(3, {resets: 2})]));
  await d.scan(epc(1204));
  d.r.setReason('Other'); d.r.setOther(' smudged ');
  d.r.markBad(); d.r.markBad();
  assert.deepStrictEqual(rows(d), [['Label 204', 'waiting']]);
  assert.strictEqual(d.r.state().canMark, false);
  assert.strictEqual(d.r.state().card.title, 'Marked bad');
  assert.strictEqual(d.r.state().reason, '');
  await settle();
  const sent = d.calledTo('/marks');
  assert.strictEqual(sent.length, 1);
  assert.strictEqual(sent[0].ms, 10000);
  const {uid, db_id, operator, roll_number, epc_from, reason, resets} = sent[0].body;
  assert.deepStrictEqual({uid, db_id, operator, roll_number, epc_from, reason, resets},
    {uid: 'u1', db_id: 'db-1', operator: 'Dana', roll_number: 3, epc_from: epc(1204), reason: 'Other: smudged', resets: 2});
  assert.deepStrictEqual(rows(d), [['Label 204', 'saved']]);              // shown until the server's list has it
  assert.strictEqual(d.refreshed, 1);
});

test('a mark keeps the name it was made under when the name changes', async () => {
  const d = await device().ready();
  await d.scan(epc(1204));
  d.offline = true;
  d.r.markBad();
  await settle();
  d.r.setOperator('Lee');
  d.offline = false;
  await d.r.flush();
  assert.deepStrictEqual(d.calledTo('/marks').map(c => c.body.operator), ['Dana', 'Dana']);
});

test('a mark made offline survives a reload and is saved once when the connection is back', async () => {
  const d = await device().ready();
  await d.scan(epc(1204));
  d.offline = true;
  d.r.markBad();
  await settle();
  d.r = d.open();                                                          // reloaded with no connection
  await assert.rejects(d.r.connect());
  assert.deepStrictEqual(rows(d), [['Label 204', 'waiting']]);
  await d.next(epc(1300));
  assert.strictEqual(d.r.state().canMark, true);                           // and marking still works
  d.offline = false;
  await d.r.connect();
  await d.r.flush(); await d.r.flush();
  assert.deepStrictEqual(d.calledTo('/marks').map(c => c.body.uid), ['u1', 'u1']);
  assert.strictEqual(d.r.pending(), false);
});

test('a mark the device cannot save says so and is not listed', async () => {
  const d = await device().ready();
  await d.scan(epc(1204));
  d.broken = true;
  d.r.markBad();
  const s = d.r.state();
  assert.deepStrictEqual([s.card.tone, s.card.title, s.canMark], ['bad', 'Not saved on this device. Scan it again.', false]);
  assert.deepStrictEqual(s.rows, []);
  assert.deepStrictEqual(d.sounds, [true, false]);
});

test('saved marks that cannot be read are reported', async () => {
  const d = await device({stored: {[KEY.outbox]: '{broken'}}).ready();
  assert.strictEqual(d.r.state().unreadable, true);
  assert.strictEqual((await device().ready()).r.state().unreadable, false);
});

test('marking is hidden on a roll whose label numbers are not certain, even for a green or unchecked tag', async () => {
  const d = await device().ready(job([roll(3, {can_mark: false})]));
  for (const offline of [false, true]) {
    d.offline = offline;
    await d.next(epc(1204));
    assert.deepStrictEqual([d.r.state().marking, d.r.state().canMark, d.r.state().canRange], [false, false, false]);
    d.r.markBad();
  }
  assert.deepStrictEqual(d.calledTo('/marks'), []);
});

test('with no database known yet, marking is off and says why', async () => {
  const d = device();
  d.offline = true;
  d.r.start(job(), 3);
  await d.scan(epc(1204));
  const s = d.r.state();
  assert.strictEqual(s.canMark, false);
  assert.match(s.markWhy, /hasn't connected to Job Manager/);
  d.r.markBad();
  assert.strictEqual(d.stored[KEY.outbox], undefined);
  d.offline = false;
  await d.r.connect();
  assert.strictEqual(d.r.state().canMark, true);
});

test('with the name lost from the device, marking is off and says so', async () => {
  const d = await device().ready();
  delete d.stored[KEY.operator];
  d.r = d.open();
  await d.scan(epc(1204));
  assert.strictEqual(d.r.state().canMark, false);
  assert.match(d.r.state().markWhy, /name/);
  d.r.setOperator('Dana');
  assert.strictEqual(d.r.state().canMark, true);
});

test('marks made on another database are refused in red and never sent', async () => {
  const d = await device().ready();
  await d.scan(epc(1204));
  d.offline = true;
  d.r.markBad();
  await settle();
  d.offline = false; d.calls.length = 0;
  d.on['GET /api/rewind/config'] = () => ({status: 200, data: {rewinders: [], db_id: 'db-2'}});
  d.r = d.open();
  await d.r.connect();
  await d.r.flush();
  const s = d.r.state();
  assert.strictEqual(s.pin, null);                                         // job 7 there is another job
  assert.match(s.notice.text, /different Job Manager database/);
  assert.deepStrictEqual(s.elsewhere.map(r => [r.state, r.note]), [['refused', 'Saved for a different Job Manager database. Scan the label again.']]);
  assert.deepStrictEqual(d.calledTo('/marks'), []);
  assert.strictEqual(d.stored[KEY.db], 'db-2');
});

test('a refused mark stays with the server\'s reason until dismissed, and does not hold up Finish', async () => {
  const d = await device({on: {'POST /api/jobs/7/reprints/marks': () => ({status: 409, data: {error: 'That label is already in your draft.'}})}}).ready();
  await d.scan(epc(1204));
  d.r.markBad();
  await settle();
  assert.deepStrictEqual(d.r.state().rows.map(r => [r.state, r.note]), [['refused', 'That label is already in your draft.']]);
  assert.strictEqual(d.r.state().finishWhy, '');
  await d.r.remove('u1');
  assert.deepStrictEqual(d.r.state().rows, []);
  assert.deepStrictEqual(d.calledTo('DELETE'), []);
});

test('the list shows this rewinder\'s marks on this roll, with warnings, newest first', async () => {
  const d = await device().ready(job([roll(3, {bad_labels: 5})]), [
    draft([item('a', 10), item('b', 20, {label_to: 22, serial_to: 1022, reason: 'No read', warning: 'Also marked in Lee\'s draft.'}), item('c', 9, {roll_number: 4})]),
    draft([item('x', 50)], 'Lee'), {...draft([item('y', 60)]), status: 'ready', seq: 1}]);
  const s = d.r.state();
  assert.deepStrictEqual(s.rows.map(r => [r.uid, r.text, r.reason, r.note]),
    [['b', 'Labels 20 to 22', 'No read', 'Also marked in Lee\'s draft.'], ['a', 'Label 10', '', '']]);
  assert.strictEqual(s.badCount, 5);
  assert.deepStrictEqual(d.r.draft(7), {labels: 5, rolls: [3, 4]});
});

test('a saved mark stays listed when an older list arrives, and shows once when the new one does', async () => {
  const d = await device().ready();
  const before = d.clock;
  await d.scan(epc(1204));
  d.r.markBad();
  await settle();
  d.r.sync(job(), [], before);                                             // asked for before the mark was saved
  assert.deepStrictEqual(rows(d), [['Label 204', 'saved']]);
  assert.strictEqual(d.r.draft(7).labels, 1);
  d.r.sync(job(), [draft([item('u1', 204)])], d.clock + 1);
  assert.deepStrictEqual(rows(d), [['Label 204', 'saved']]);
  d.r.sync(job(), [], d.clock + 2);                                        // removed on another device
  assert.deepStrictEqual(rows(d), []);
});

/* ── ranges ── */
test('a range takes two scans in either order and one confirmation', async () => {
  const d = await device().ready();
  await d.scan(epc(1318));
  d.r.rangeFrom();
  assert.strictEqual(d.r.state().rangeFrom, 318);
  await d.scan(epc(3540));                                                 // a label from roll 4 leaves it open
  assert.strictEqual(d.r.state().rangeFrom, 318);
  await d.scan(epc(1310));
  const s = d.r.state();
  assert.deepStrictEqual([s.rangeFrom, s.confirm], [null, 'Mark labels 310 to 318 (9 labels)']);
  assert.deepStrictEqual([s.canMark, s.canRange], [false, false]);
  d.r.setReason('Bad print');
  d.r.confirmRange(); d.r.confirmRange();
  await settle();
  const sent = d.calledTo('/marks').map(c => c.body);
  assert.deepStrictEqual(sent.map(b => [b.epc_from, b.epc_to, b.reason]), [[epc(1318), epc(1310), 'Bad print']]);
  assert.strictEqual(d.r.state().confirm, '');
});

test('a range given up by Cancel, Leave or another scan marks nothing', async () => {
  for (const [stop, notice] of [[d => d.r.cancelRange(), null], [d => d.r.leave(), null],
                                [d => d.scan(epc(1400)), 'Labels 310 to 318 were not marked.']]) {
    const d = await device().ready();
    await d.scan(epc(1310));
    d.r.rangeFrom();
    await d.scan(epc(1318));
    await stop(d);
    d.r.confirmRange();
    await settle();
    assert.deepStrictEqual(d.calledTo('/marks'), []);
    assert.strictEqual((d.r.state().notice || {text: null}).text, notice);
  }
});

test('Finish waits while a range is open, so it is not forgotten', async () => {
  const d = await device().ready();
  await d.scan(epc(1310));
  d.r.rangeFrom();
  assert.match(d.r.state().finishWhy, /range/);
  d.r.cancelRange();
  assert.strictEqual(d.r.state().finishWhy, '');
});

/* ── removing ── */
const SAVED = [draft([item('a', 10)])];

test('removing a saved mark deletes it on the server, and an older list does not bring it back', async () => {
  const d = await device().ready(job(), SAVED);
  await d.r.remove('a');
  assert.deepStrictEqual(d.calledTo('DELETE').map(c => [c.call, c.body]), [['DELETE /api/jobs/7/reprints/marks/a', {operator: 'Dana'}]]);
  d.r.sync(job(), SAVED, d.clock);
  assert.deepStrictEqual(rows(d), []);
  assert.strictEqual(d.r.pending(), false);
});

test('a removal that cannot reach the server says Removing, survives a reload, holds Send and is tried again', async () => {
  const d = await device().ready(job(), SAVED);
  d.offline = true;
  await d.r.remove('a');
  assert.deepStrictEqual(rows(d), [['Label 10', 'removing']]);
  d.r = d.open();
  assert.deepStrictEqual(rows(d), [['Label 10', 'removing']]);
  assert.strictEqual(d.r.pending(), true);
  d.offline = false;
  d.r.sync(job(), SAVED, d.clock);
  await d.r.connect();
  assert.match(d.r.state().finishWhy, /removed/);
  assert.match(d.r.sendWhy(), /removed/);
  await d.r.flush();
  assert.strictEqual(d.calledTo('DELETE').length, 1);
  assert.deepStrictEqual(rows(d), []);
  assert.strictEqual(d.r.state().finishWhy, '');
});

test('a removal is never sent to another database, and waits for its own', async () => {
  const d = await device().ready(job(), SAVED);
  d.offline = true;
  await d.r.remove('a');
  d.offline = false;
  d.on['GET /api/rewind/config'] = () => ({status: 200, data: {rewinders: [], db_id: 'db-2'}});
  await d.r.flush();                                                       // the host was swapped while the page was open
  assert.strictEqual(d.calledTo('DELETE').length, 0);
  d.on['GET /api/rewind/config'] = () => ({status: 200, data: {rewinders: [], db_id: 'db-1'}});
  await d.r.connect();
  await d.r.flush();
  assert.strictEqual(d.calledTo('DELETE').length, 1);
});

test('a page in between that answers the removal does not count, and a refusal is shown', async () => {
  const d = await device({on: {DELETE: () => ({status: 200, data: {}})}}).ready(job(), SAVED);
  await d.r.remove('a');
  assert.deepStrictEqual(rows(d), [['Label 10', 'removing']]);
  d.on.DELETE = () => ({status: 409, data: {error: 'That mark isn\'t in your draft.'}});
  await d.r.flush();
  assert.deepStrictEqual(rows(d), [['Label 10', 'saved']]);
  assert.strictEqual(d.r.state().notice.text, 'Label 10 wasn\'t removed. That mark isn\'t in your draft.');
});

test('a mark never sent is removed on the device alone', async () => {
  const blocked = held();
  const d = await device({on: {'POST /api/jobs/7/reprints/marks': () => blocked.reply}}).ready();
  await d.scan(epc(1204)); d.r.markBad(); await settle();
  await d.scan(epc(1205)); d.r.markBad(); await settle();
  await d.r.remove('u2');
  blocked.answer({status: 200, data: item('u1', 204)});
  await settle();
  assert.deepStrictEqual(d.calledTo('/marks').map(c => c.body.uid), ['u1']);
  assert.strictEqual(d.r.pending(), false);
});

test('a mark removed while it is being sent is deleted on the server under the name it was made with', async () => {
  const slow = held();
  const d = await device({on: {'POST /api/jobs/7/reprints/marks': () => slow.reply}}).ready();
  await d.scan(epc(1204)); d.r.markBad(); await settle();
  d.r.setOperator('Lee');
  const gone = d.r.remove('u1');
  assert.deepStrictEqual(rows(d), [['Label 204', 'removing']]);
  slow.answer({status: 200, data: item('u1', 204)});
  await gone;
  assert.deepStrictEqual(d.calledTo('DELETE').map(c => c.body), [{operator: 'Dana'}]);
  assert.deepStrictEqual(rows(d), []);
});

test('a mark that may already be saved is not dropped while offline, and says so', async () => {
  const d = await device().ready();
  await d.scan(epc(1204));
  d.offline = true;
  d.r.markBad(); await settle();
  await d.r.remove('u1');
  assert.deepStrictEqual(rows(d), [['Label 204', 'waiting']]);
  assert.strictEqual(d.r.state().notice.text, 'This mark may already be saved. It can be removed once you\'re back online.');
});

test('a removal the device cannot note is not started', async () => {
  const d = await device().ready(job(), SAVED);
  d.broken = true;
  await d.r.remove('a');
  assert.deepStrictEqual(d.calls, []);
  assert.match(d.r.state().notice.text, /not removed/i);
});

/* ── Finish, Send and Undo ── */
test('Finish and Send wait until every mark has reached the server', async () => {
  const d = await device().ready(job(), SAVED);
  d.offline = true;
  await d.scan(epc(1204));
  d.r.markBad(); await settle();
  assert.match(d.r.state().finishWhy, /connection/);
  d.offline = false;
  assert.match(d.r.state().finishWhy, /1 mark/);
  assert.match(d.r.sendWhy(), /1 mark/);
  await d.r.finish(true);
  await d.r.send(7);
  assert.deepStrictEqual(d.calledTo('/rewound').concat(d.calledTo('/send')), []);
  await d.r.flush();
  assert.strictEqual(d.r.state().finishWhy, '');
});

test('Finish roll is sent once however fast the taps, then leaves for the job', async () => {
  const d = await device().ready();
  const first = d.r.finish(false);
  assert.strictEqual(d.r.state().busy, true);
  await Promise.all([first, d.r.finish(false), d.r.finish(true)]);
  assert.deepStrictEqual(d.calls.map(c => [c.call, c.body]), [['POST /api/jobs/7/rolls/3/rewound', {operator: 'Dana'}]]);
  assert.strictEqual(d.r.state().pin, null);
  assert.strictEqual(d.stored[KEY.roll], undefined);
  assert.deepStrictEqual(d.went, ['#/job/7']);
  assert.strictEqual(d.r.state().notice.text, 'Roll 3 finished.');
});

test('Finish and send finishes first, then sends; if Send fails the roll stays finished and it says so', async () => {
  const d = await device().ready(job(), SAVED);
  assert.strictEqual(d.r.state().sendLabels, 1);
  await d.r.finish(true);
  assert.deepStrictEqual(d.calls.map(c => [c.call, c.body]), [['POST /api/jobs/7/rolls/3/rewound', {operator: 'Dana'}],
                                                             ['POST /api/jobs/7/reprints/send', {operator: 'Dana'}]]);
  assert.strictEqual(d.r.state().notice.text, 'Roll 3 finished. Reprint 2 sent (1 label).');
  for (const [reply, text] of [
      [{status: 409, data: {error: 'Nothing to send.'}}, 'Roll 3 finished, but the reprint request wasn\'t sent. Nothing to send.'],
      [NO_NET, 'Roll 3 finished, but Job Manager didn\'t answer about the reprint request. If Send is still shown, send it again.']]) {
    const e = await device({on: {'POST /api/jobs/7/reprints/send': () => reply}}).ready(job(), SAVED);
    await e.r.finish(true);
    assert.strictEqual(e.r.state().pin, null);
    assert.strictEqual(e.r.state().notice.tone, 'bad');
    assert.strictEqual(e.r.state().notice.text, text);
    assert.strictEqual(e.r.draft(7).labels, 1);
  }
});

test('a roll encoding has not marked done is asked about once, and only a yes finishes it', async () => {
  const d = await device({on: {'POST /api/jobs/7/rolls/3/rewound': b => b.not_done_ok ? {status: 200, data: {success: true}} : {status: 409, data: {error: 'x', not_done: true}}}}).ready();
  assert.strictEqual(await d.r.finish(false), 'not_done');
  assert.strictEqual(d.r.state().pin.roll, 3);
  await d.r.finish(false, true);
  assert.strictEqual(d.r.state().pin, null);
});

test('a Finish that gets no answer keeps the roll open and can be tried again', async () => {
  const d = await device({on: {'POST /api/jobs/7/rolls/3/rewound': () => NO_NET}}).ready();
  await d.r.finish(false);
  assert.strictEqual(d.r.state().pin.roll, 3);
  assert.match(d.r.state().notice.text, /No answer from Job Manager/);
  assert.strictEqual(d.r.state().busy, false);
});

test('Send from the job screen goes once, and Undo carries the name', async () => {
  const d = await device({pinned: false}).ready(job(), SAVED);
  await Promise.all([d.r.send(7), d.r.send(7)]);
  assert.strictEqual(d.calledTo('/send').length, 1);
  assert.strictEqual(d.r.state().notice.text, 'Reprint 2 sent (1 label).');
  assert.strictEqual(d.r.draft(7).labels, 0);                              // not offered again before the list is read
  await d.r.undo(7, 3);
  assert.deepStrictEqual(d.calledTo('/rewound')[0].body, {operator: 'Dana', undo: true});
});

/* ── the roll being rewound ── */
test('the roll survives a reload', async () => {
  const d = await device().ready();
  const s = d.open().state();
  assert.deepStrictEqual([s.pin.job, s.pin.roll, s.pin.customer, s.pin.ticket, s.pin.rolls], [7, 3, 'Acme', '40133', 2]);
});

test('a roll that is no longer available is left, saying why, and waiting marks stay', async () => {
  const cases = [[r => r.sync(job(undefined, {archived_at: '2026-12-22'}), [], 0), /archived/],
                 [r => r.sync(job(undefined, {status: 'Cancelled'}), [], 0), /cancelled/],
                 [r => r.sync(job([roll(4)]), [], 0), /no longer in the job/],
                 [r => r.sync(job([roll(3, {epc_start: epc(9)})]), [], 0), /labels were changed/],
                 [r => r.gone(7), /deleted/]];
  for (const [change, why] of cases) {
    const d = await device().ready();
    await d.scan(epc(1204));
    d.offline = true;
    d.r.markBad(); await settle();
    d.r = d.open();
    change(d.r);
    const s = d.r.state();
    assert.strictEqual(s.pin, null);
    assert.match(s.notice.text, why);
    assert.deepStrictEqual(s.elsewhere.map(r => [r.text, r.where, r.state]), [['Label 204', 'Roll 3, ticket 40133', 'waiting']]);
  }
});

test('a roll reset in encoding clears the label on screen, and later marks carry the new count', async () => {
  const d = await device().ready();
  await d.scan(epc(1204));
  d.r.sync(job([roll(3, {resets: 1})]), [], d.clock);
  assert.strictEqual(d.r.state().canMark, false);
  assert.match(d.r.state().notice.text, /reset/);
  await d.next(epc(1204));
  d.r.markBad(); await settle();
  assert.strictEqual(d.calledTo('/marks')[0].body.resets, 1);
});

test('the name is asked for when none is known or it is no longer in Settings', async () => {
  const d = await device({stored: {[KEY.operator]: 'Zed'}, pinned: false}).ready();
  assert.strictEqual(d.r.needsName(), true);
  d.r.setOperator('Lee');
  assert.strictEqual(d.r.needsName(), false);
  assert.strictEqual(d.open().state().operator, 'Lee');
});

/* ── drawing ── */
test('names, reasons, messages and tags are escaped', () => {
  const bad = '<img src=x onerror=alert(1)>"\'';
  const html = cardHtml({tone: 'bad', title: bad, detail: bad, tail: bad, open: {job: 7, roll: bad}}) +
    rowsHtml([{uid: bad, text: bad, reason: bad, note: bad, where: bad, state: 'refused'}, {uid: bad, text: bad, reason: bad, note: bad, where: '', state: 'saved'}]) +
    noticeHtml({tone: 'bad', text: bad});
  assert.ok(!html.includes('<img'), html);
  assert.ok(!html.includes('"\''), html);
});

test('every result and every waiting mark says what it is in words, not by colour alone', () => {
  for (const [state, words] of [['waiting', 'Not sent yet'], ['refused', 'Dismiss'], ['removing', 'Removing…']]) {
    assert.ok(rowsHtml([{uid: 'u1', text: 'Label 1', reason: '', note: '', where: '', state}]).includes(words), state);
  }
});
