/* The rewind page's own logic: rewinding one roll, from "Rewind this roll" to Finish or Leave, and what the
   screen does with scans, dialogs, the reason box and a lost connection.
   Everything outside is passed in, so Node can test it (tests/rewind_page_test.js). Needs rewind_core.js first.

   createRewinder({get, set, request, now, newId, isOffline, changed, feedback, refresh, go})
     get(key), set(key, text or null)       the device's storage; either may throw
     request(method, url, body, ms)         resolves {status, data}; rejects when there is no answer within ms
     changed()                              something shown may have changed: draw state() again
     feedback(good)                         sound and vibration for a scan
     refresh()                              load the job again, ending in sync()
     go(hash, reply)                        open another screen, with the scan that led there
   createScreen({rewinder, view, now, feedback, lookup, onList})
     every scan comes in at scan({text, source}); call tick() every 50 ms
     view: show(html), hide(), warn(text) for the dialog; several(), reason(text) for the reason box, focusScan(),
           takeTyped(whole) empties the scan box and gives its text when whole(text), else ''
     lookup(raw, fromList, quiet, stale)    look a tag up outside rewinding; drop the answer when stale()
   createConnection(draw)                   offline, and set(offline), which draws when the screen shows otherwise
   nextFocus(count, at, back)               the button Tab goes to inside a dialog
   cardHtml, rowsHtml, noticeHtml           state() as HTML, with everything escaped */
(function (root) {
  'use strict';
  const core = typeof module !== 'undefined' && module.exports ? require('./rewind_core.js') : root;

  const KEYS = {operator: 'jm_rewind_operator', roll: 'jm_rewind_roll', outbox: 'jm_rewind_outbox',
                db: 'jm_rewind_db', removals: 'jm_rewind_removals'};
  const LOOKUP_MS = 5000, SAVE_MS = 10000;
  const REASONS = ['No read', 'Bad print', 'Damaged', 'Other'];
  const NOT_SAVED = 'Not saved on this device. Scan it again.';
  const MAYBE_SAVED = 'This mark may already be saved. It can be removed once you\'re back online.';
  const NO_ANSWER = 'No answer from Job Manager. Check the connection and try again.';
  const BUSY = 'Job Manager is still busy with the last tap. Try again.';
  const SEVERAL = {tone: 'bad', title: 'Several labels', detail: 'Move closer to one label and pull again. None of them was used.'};

  const num = n => Number(n).toLocaleString('en-US');
  const plural = (n, word) => `${num(n)} ${word}${n === 1 ? '' : 's'}`;
  const sameName = (a, b) => String(a).toLowerCase() === String(b).toLowerCase();
  const isOk = r => r.status >= 200 && r.status < 300;
  const why = r => r.data.error || `Job Manager didn't accept it (HTTP ${r.status}).`;
  const labels = (from, to) => from === to ? `Label ${num(from)}` : `Labels ${num(from)} to ${num(to)}`;
  /* What a mark covers. One made without a connection has no label number yet. */
  const covers = m => m.label_from ? labels(m.label_from, m.label_to) : `Tag ending ${String(m.epc_from || '').slice(-5)}`;
  /* Tags typed back to back without Enter are several tags. */
  const splitTags = text => String(text == null ? '' : text).split(/[\r\n]+/).map(line => line.trim())
    .map(t => /^[0-9a-f]+$/i.test(t) && t.length > 24 && t.length % 24 === 0 ? t.match(/.{24}/g).join('\n') : t).join('\n');

  function createRewinder({get, set, request, now, newId, isOffline, changed, feedback, refresh, go}) {
    const read = key => { try { return get(key); } catch (e) { return null; } };
    const keep = (key, text) => { try { set(key, text); } catch (e) {} };       // only for what the operator can redo
    const parse = (text, fallback) => { try { return JSON.parse(text) || fallback; } catch (e) { return fallback; } };

    let operator = read(KEYS.operator) || '', names = null;
    let dbId = read(KEYS.db), connected = false;          // connected: the server has said which database it is
    let pin = parse(read(KEYS.roll), null);               // the roll being rewound, as last seen
    if (pin && !(pin.job && pin.roll)) pin = null;
    let collector = core.createCollector(), range = core.createRange();
    let seq = 0, cur = null, confirm = null;              // cur: the scan on screen {card, reply, raw, used}
    let reason = '', other = '', notice = null, busy = false, storageFailed = false;
    let reqs = null;                                      // {job, list}: the job's requests, as last loaded
    let accepted = 0;                                     // marks the server took since the page opened
    const saved = new Map();                              // uid -> a mark the server took that reqs may not have yet
    const dropped = new Set(), settling = new Set();      // uids removed on the server; removals under way
    let outbox = null;

    function say(tone, text) { notice = {tone, text}; }

    /* ── connection, name and database ── */
    function openOutbox() {
      outbox = core.createOutbox({
        load: () => get(KEYS.outbox), save: text => set(KEYS.outbox, text), dbId, onChange: changed,
        post: async item => {
          const r = await request('POST', `/api/jobs/${item.job_id}/reprints/marks`, item.body, SAVE_MS);
          if (isOk(r) && r.data.uid === item.uid) {
            accepted++;
            saved.set(item.uid, {job: item.job_id, operator: item.body.operator, item: r.data, at: now()});
          }
          return r;
        },
      });
    }
    if (dbId) openOutbox();

    /* Ask the server who can mark, and which database this is. Rejects with no connection.
       names stay null until a real answer came. */
    async function connect() {
      const r = await request('GET', '/api/rewind/config', undefined, SAVE_MS);
      if (!isOk(r) || !r.data.db_id) return;
      names = r.data.rewinders || [];
      connected = true;
      if (r.data.db_id !== dbId || !outbox) {
        dbId = r.data.db_id;
        keep(KEYS.db, dbId);
        openOutbox();
      }
      if (pin && pin.db_id && pin.db_id !== dbId) {
        lost('This device was rewinding a roll on a different Job Manager database.');
      } else if (pin) {
        setPin({...pin, db_id: dbId});
      }
      changed();
    }
    const needsName = () => !operator || !!(names && names.length && !names.includes(operator));
    function setOperator(name) {
      operator = name;
      keep(KEYS.operator, name);
      changed();
    }

    /* ── the roll ── */
    function setPin(next) {
      const text = next && JSON.stringify(next);
      if (text !== (pin && JSON.stringify(pin))) keep(KEYS.roll, text);
      pin = next;
    }
    function seen(d, r) {                                 // enough to go on rewinding when a reload finds no connection
      const pick = {};
      for (const k of ['quantity', 'serial_start', 'serial_end', 'epc_start', 'epc_end', 'resets', 'can_mark', 'bad_labels']) pick[k] = r[k];
      return {job: d.job.id, roll: r.roll_number, db_id: dbId, customer: d.job.customer,
              ticket: d.job.job_ticket || d.job.job_number, rolls: d.rolls.length, ...pick};
    }
    function forgetScan() {
      seq++;
      cur = confirm = null;
      range.cancel();
      collector = core.createCollector();
      reason = other = '';
    }
    function start(d, rollNumber) {
      const r = d.rolls.find(x => x.roll_number === rollNumber);
      if (!r) return;
      forgetScan();
      notice = null;
      setPin(seen(d, r));
      changed();
    }
    function leave(hash, reply) {
      const at = pin;
      forgetScan();
      setPin(null);
      if (at) go(hash || `#/job/${at.job}/roll/${at.roll}`, reply);
      changed();
    }
    function lost(text) {
      leave('#/');
      say('bad', text);
    }
    /* A fresh copy of a job and its requests, asked for at startedAt. */
    function sync(d, requests, startedAt) {
      reqs = {job: d.job.id, list: requests};
      for (const [uid, s] of saved) if (s.job === d.job.id && s.at < startedAt) saved.delete(uid);
      if (pin && pin.job === d.job.id) checkRoll(d);
      changed();
    }
    function checkRoll(d) {
      const r = d.rolls.find(x => x.roll_number === pin.roll), name = `Roll ${pin.roll} of ticket ${pin.ticket}`;
      const moved = r && ['quantity', 'serial_start', 'serial_end', 'epc_start', 'epc_end'].some(k => (r[k] || null) !== (pin[k] || null));
      const problem = d.job.archived_at ? 'the job was archived' : d.job.status === 'Cancelled' ? 'the job was cancelled'
        : !r ? 'it is no longer in the job' : moved ? 'its labels were changed in Job Manager' : '';
      if (problem) { lost(`${name} can't be rewound now: ${problem}.`); return; }
      if (r.resets !== pin.resets) {                      // what was scanned belongs to the roll as it was before
        forgetScan();
        say('warn', `Roll ${pin.roll} was reset in encoding, so its marks were removed. Scan again.`);
      }
      setPin(seen(d, r));
    }
    function gone(jobId) {
      if (pin && pin.job === jobId) lost(`Roll ${pin.roll} of ticket ${pin.ticket} can't be rewound now: the job was deleted.`);
    }

    /* ── scanning ── */
    /* False when it was only the label already in hand, read again by a held trigger. */
    function scan(text, {keepReason = false} = {}) {
      if (!pin || !collector.push(splitTags(text), now())) return false;
      seq++;                                              // from here on the label before can't be marked
      if (!range.state && !keepReason) reason = other = '';
      cur = {card: {tone: 'wait', title: 'Checking…', detail: ''}};
      if (notice && notice.tone !== 'bad') notice = null;
      if (confirm) {
        say('warn', `${labels(confirm.from, confirm.to)} ${confirm.count === 1 ? 'was' : 'were'} not marked.`);
        confirm = null;
      }
      changed();
      return true;
    }
    function tick() {
      const got = pin && collector.due(now());
      if (!got) return;
      if (got.kind === 'one') { lookup(got.epc); return; }
      cur = {card: SEVERAL};
      feedback(false);
      changed();
    }
    async function lookup(raw) {
      const my = ++seq;
      let reply = null;
      try {
        const r = await request('POST', '/api/rewind/lookup', {raw, job_id: pin.job}, LOOKUP_MS);
        if (isOk(r)) reply = r.data;
      } catch (e) {
        // no answer in time: shown as not checked
      }
      if (my !== seq) return;                             // a newer scan, or the roll was left
      const v = core.verdict(reply, pin), good = v.tone === 'good';
      cur = {raw, reply: good ? reply : null, markable: v.canMark,
             card: {tone: v.tone, title: v.title, detail: v.detail, tail: String((reply && reply.epc) || raw).slice(-5), open: v.open},
             openReply: v.open ? reply : null};
      if (good && range.state) {
        const first = range.state.epc, ends = range.step(reply);
        if (ends) confirm = {...ends, epc_from: first, epc_to: reply.epc};
      }
      feedback(good);
      changed();
    }
    function openOther() {
      const to = cur && cur.card.open;
      if (to) leave(`#/job/${to.job}/roll/${to.roll}`, cur.openReply);
    }

    /* ── marks ── */
    const marking = () => !!(pin && pin.can_mark);
    const canMark = () => !!(marking() && cur && cur.markable && !cur.used && outbox && operator && !busy && !range.state && !confirm);
    const canRange = () => !!(canMark() && cur.reply && cur.reply.roll.label_no && !isOffline());
    function markWhy() {
      if (!marking()) return '';
      if (!operator) return 'Marking is off: pick your name first.';
      if (!outbox) return 'Marking is off: this device hasn\'t connected to Job Manager yet.';
      return isOffline() ? 'A range needs a connection.' : '';
    }

    function save(what) {
      const text = other.trim();
      const body = {operator, roll_number: pin.roll, reason: reason === 'Other' && text ? 'Other: ' + text : reason,
                    resets: pin.resets, ticket: pin.ticket, ...what};
      cur = {...cur, used: true};
      try {
        outbox.add({uid: newId(), job_id: pin.job, body});
      } catch (e) {
        cur.card = {tone: 'bad', title: NOT_SAVED, detail: covers(what)};
        feedback(false);
        changed();
        return;
      }
      cur.card = {tone: 'marked', title: 'Marked bad', detail: covers(what)};
      reason = other = '';
      changed();
      flush();
    }
    function markBad() {
      if (!canMark()) return;
      const n = cur.reply && cur.reply.roll.label_no;
      save({epc_from: cur.reply ? cur.reply.epc : cur.raw, ...(n ? {label_from: n, label_to: n} : {})});
    }
    function rangeFrom() {
      if (!canRange()) return;
      range.start(cur.reply);
      changed();
    }
    function confirmRange() {
      if (!confirm || busy || !outbox || !operator) return;
      const {from, to, epc_from, epc_to} = confirm;
      confirm = null;
      save({epc_from, epc_to, label_from: from, label_to: to});
    }
    function cancelRange() {
      range.cancel();
      confirm = null;
      if (cur) cur = {...cur, used: true};                // Mark bad comes back with the next scan
      changed();
    }

    /* Marks made while this runs go in the same pass or the next. */
    async function flush() {
      const removing = settleRemovals();                  // first, so a mark that was never sent isn't sent now
      if (!outbox) return;
      const before = accepted;
      storageFailed = await outbox.flush() === 'storage';
      changed();
      if (accepted !== before) refresh();
      await removing;
    }

    /* ── removing ── */
    /* Noted on the device before anything is asked, so a reload can't lose it. */
    const noted = () => { const got = parse(get(KEYS.removals), []); return Array.isArray(got) ? got : []; };
    const removals = () => { try { return noted(); } catch (e) { return []; } };
    const mine = () => removals().filter(r => r.db_id === dbId);
    function forget(uid) {
      try { set(KEYS.removals, JSON.stringify(noted().filter(r => r.uid !== uid))); } catch (e) {}      // asked again later
    }

    async function remove(uid) {
      const row = allRows().find(r => r.uid === uid);
      if (!row || row.state === 'removing') return;
      if (busy) {                                         // a request being sent may already hold it
        say('warn', `${row.text} was not removed: ${BUSY}`);
        changed();
        return;
      }
      const note = {uid, db_id: dbId, job_id: row.job, roll: row.roll, ticket: row.ticket, operator: row.operator, text: row.text};
      try {
        set(KEYS.removals, JSON.stringify([...noted(), note]));
      } catch (e) {
        say('bad', `${row.text} was not removed: this device can't save changes. Try again.`);
        changed();
        return;
      }
      await settle(note);
    }
    const settleRemovals = () => Promise.all(mine().map(settle));
    async function settle(r) {
      if (settling.has(r.uid)) return;
      settling.add(r.uid);
      changed();
      try {
        await removeNow(r);
      } catch (e) {
        // no answer: it stays noted and is tried again
      } finally {
        settling.delete(r.uid);
        changed();
      }
    }
    async function removeNow(r) {
      if (outbox && outbox.items().some(i => i.uid === r.uid)) {
        let gone;
        try {
          gone = await outbox.dismiss(r.uid);
        } catch (e) {
          say('bad', `${r.text} was not removed: this device can't save changes. Try again.`);
          forget(r.uid);
          return;
        }
        if (!gone.removed) say('warn', MAYBE_SAVED);
        if (!gone.removed || gone.onServer === false) { forget(r.uid); return; }
      }
      await connect();                                    // it must go to the database the mark was made on
      if (!connected || r.db_id !== dbId) return;
      const res = await request('DELETE', `/api/jobs/${r.job_id}/reprints/marks/${r.uid}`, {operator: r.operator}, SAVE_MS);
      if (isOk(res) && res.data.success === true) dropped.add(r.uid);
      else if (res.status >= 400 && res.status < 500 && res.status !== 408 && res.status !== 429) say('bad', `${r.text} wasn't removed. ${why(res)}`);
      else return;                                        // no real answer: try again later
      saved.delete(r.uid);
      forget(r.uid);
      refresh();
    }

    /* Something still has to reach the server. */
    const pending = () => !!(outbox && outbox.waiting()) || mine().length > 0;

    /* ── lists ── */
    /* This rewinder's draft on a job, with marks saved since it was loaded. */
    function draftItems(jobId) {
      const own = reqs && reqs.job === jobId && reqs.list.find(q => q.status === 'draft' && sameName(q.created_by, operator));
      const items = own ? own.items.slice() : [];
      for (const [uid, s] of saved) {
        if (s.job === jobId && sameName(s.operator, operator) && !items.some(i => i.uid === uid)) items.push(s.item);
      }
      return items.filter(i => !dropped.has(i.uid));
    }
    function draft(jobId) {
      const items = draftItems(jobId);
      return {labels: items.reduce((n, i) => n + i.serial_to - i.serial_from + 1, 0),
              rolls: [...new Set(items.map(i => i.roll_number))].sort((a, b) => a - b)};
    }
    /* Every mark this device can show: refused first, then the newest. */
    function allRows() {
      const removing = new Map(mine().map(r => [r.uid, r])), used = new Set(), rows = [];
      const add = row => { used.add(row.uid); rows.push(removing.has(row.uid) ? {...row, state: 'removing'} : row); };
      const items = outbox ? outbox.items() : [];
      for (const i of [...items.filter(x => x.state === 'refused').reverse(), ...items.filter(x => x.state === 'waiting').reverse()]) {
        const b = i.body;
        add({uid: i.uid, job: i.job_id, roll: b.roll_number, ticket: b.ticket, operator: b.operator, text: covers(b),
             reason: b.reason || '', note: i.error || '', state: i.state});
      }
      for (const i of pin ? draftItems(pin.job).filter(x => x.roll_number === pin.roll).reverse() : []) {
        if (!used.has(i.uid)) {
          add({uid: i.uid, job: pin.job, roll: pin.roll, ticket: pin.ticket, operator, text: covers(i), reason: i.reason || '', note: i.warning || '', state: 'saved'});
        }
      }
      for (const r of removing.values()) {
        if (!used.has(r.uid)) add({uid: r.uid, job: r.job_id, roll: r.roll, ticket: r.ticket, operator: r.operator, text: r.text, reason: '', note: '', state: 'removing'});
      }
      return rows.map(r => ({...r, where: `Roll ${r.roll}, ticket ${r.ticket}`}));
    }

    /* ── Finish, Send and Undo ── */
    /* Why Send can't be pressed now, or ''. */
    function sendWhy() {
      const n = outbox ? outbox.waiting() : 0;
      if (isOffline()) return 'Finish and Send need a connection.';
      if (!connected) return 'Connecting to Job Manager…';
      if (mine().length) return 'Waiting for a mark to be removed.';
      if (n) return `Waiting for ${plural(n, 'mark')} to be sent.`;
      return '';
    }
    function finishWhy() {
      if (range.state || confirm) return 'Mark or cancel the range first.';
      if (cur && cur.card.tone === 'wait') return 'The last label is still being checked.';
      return sendWhy() || (!reqs || reqs.job !== pin.job ? 'Loading this job\'s marks…' : '');
    }
    /* One Finish, Send or Undo at a time. */
    async function once(work) {
      if (busy) {
        say('warn', BUSY);
        changed();
        return undefined;
      }
      busy = true;
      changed();
      try {
        return await work();
      } catch (e) {
        say('bad', NO_ANSWER);
      } finally {
        busy = false;
        changed();
        refresh();
      }
      return undefined;
    }
    /* Send the draft. Resolves {text} when it went, {problem} when it didn't. */
    async function sendDraft(jobId) {
      let r;
      try {
        r = await request('POST', `/api/jobs/${jobId}/reprints/send`, {operator}, SAVE_MS);
      } catch (e) {
        return {problem: 'Job Manager didn\'t answer about the reprint request. If Send is still shown, send it again.'};
      }
      if (!isOk(r) || !r.data.seq) return {problem: `the reprint request wasn't sent. ${why(r)}`};
      for (const [uid, s] of saved) if (s.job === jobId && sameName(s.operator, operator)) saved.delete(uid);
      if (reqs && reqs.job === jobId) reqs.list = reqs.list.filter(q => !(q.status === 'draft' && sameName(q.created_by, operator)));
      return {text: `Reprint ${r.data.seq} sent (${plural(r.data.labels, 'label')}).`};
    }
    /* Resolves 'not_done' when encoding hasn't marked the roll done: ask, then call again with notDoneOk. */
    async function finish(andSend, notDoneOk) {
      if (!pin || busy || finishWhy()) return undefined;
      const {job, roll} = pin, asked = seq;
      return once(async () => {
        const r = await request('POST', `/api/jobs/${job}/rolls/${roll}/rewound`, {operator, ...(notDoneOk ? {not_done_ok: true} : {})}, SAVE_MS);
        if (r.data.not_done && seq === asked) return 'not_done';
        if (r.data.not_done) {                            // the question would land on another label or roll
          say('warn', `Roll ${roll} isn't finished: encoding hasn't marked it done. Tap Finish again if it is ready.`);
          return undefined;
        }
        if (!isOk(r) || r.data.success !== true) { say('bad', `Roll ${roll} wasn't finished. ${why(r)}`); return undefined; }
        const sent = andSend ? await sendDraft(job) : {text: ''};
        let missed = '';
        if (pin && pin.job === job && pin.roll === roll) {
          if (cur && cur.card.tone === 'wait') missed = ' The last label was not checked.';    // scanned after the tap
          leave(`#/job/${job}`);
        }
        if (sent.problem) say('bad', `Roll ${roll} finished, but ${sent.problem}${missed}`);
        else say(missed ? 'warn' : 'ok', `Roll ${roll} finished. ${sent.text}`.trim() + missed);
        return 'done';
      });
    }
    async function send(jobId) {
      if (busy || sendWhy()) return;
      await once(async () => {
        const sent = await sendDraft(jobId);
        if (sent.problem) say('bad', sent.problem[0].toUpperCase() + sent.problem.slice(1));
        else say('ok', sent.text);
      });
    }
    async function undo(jobId, roll) {
      await once(async () => {
        const r = await request('POST', `/api/jobs/${jobId}/rolls/${roll}/rewound`, {operator, undo: true}, SAVE_MS);
        if (isOk(r) && r.data.success === true) say('ok', `Roll ${roll} is no longer marked rewound.`);
        else say('bad', `Undo didn't work. ${why(r)}`);
      });
    }

    function state() {
      const rows = allRows(), here = r => !!pin && r.job === pin.job && r.roll === pin.roll;
      return {
        operator, names, pin, notice, busy, reason, other,
        unreadable: !!(outbox && outbox.unreadable), storageFailed,
        card: cur && cur.card, marking: marking(), canMark: canMark(), canRange: canRange(), markWhy: markWhy(),
        rangeFrom: range.state ? range.state.roll.label_no : null,
        confirm: !confirm ? '' : confirm.count === 1 ? `Mark label ${num(confirm.from)} (1 label)`
          : `Mark labels ${num(confirm.from)} to ${num(confirm.to)} (${num(confirm.count)} labels)`,
        rows: rows.filter(here), elsewhere: rows.filter(r => !here(r) && r.state !== 'saved'),
        badCount: pin ? pin.bad_labels || 0 : 0,
        sendLabels: pin ? draft(pin.job).labels : 0, finishWhy: pin ? finishWhy() : '',
      };
    }

    return {
      connect, needsName, setOperator, start, leave, sync, gone, scan, tick, openOther, markBad, rangeFrom, confirmRange,
      cancelRange, flush, remove, pending, draft, sendWhy, finish, send, undo, state,
      activity: () => collector.activity(now()),
      setReason(name) { reason = reason === name ? '' : name; other = ''; changed(); },
      setOther(text) { other = text; },
      clearNotice() { notice = null; changed(); },
      get pinned() { return pin; },
      get connected() { return connected; },
    };
  }

  /* ── the screen ── */
  const TAP_MS = 500, PAUSE_MS = 200, REASON_MAX = 70;
  const CLOSE_FIRST = 'Close this first, then scan again.';
  const TICKET_LIKE = 4;                                    // this many keys and Enter in a dialog is a scan
  const plain = text => String(text).replace(/[\s:\-]/g, '');
  const wholeTags = text => /^(0x)?([0-9a-f]{24})+$/i.test(plain(text));
  const tagLike = text => /^((0x)?[0-9a-f]{24}|[0-9a-f]{20,})$/i.test(plain(text));

  function createScreen({rewinder, view, now, feedback, lookup, onList}) {
    /* ── dialogs ── */
    let dialog = null, keys = '', keyAt = 0;                // dialog: {at, act} while one is open
    function open(html, act) {
      const mine = dialog = {at: now(), act};
      keys = '';
      view.show(html);
      return mine;
    }
    function close() {
      dialog = null;
      keys = '';
      view.hide();
    }
    /* data: the tapped button's data attributes. Right after opening, a tap was meant for what was underneath. */
    function tap(data) {
      if (!dialog || now() - dialog.at < TAP_MS) return;
      if (wholeTags(keys)) {                                // typed a moment ago: the tag comes first
        const mine = dialog;
        key('Enter');
        if (!rewinder.pinned || dialog !== mine) return;    // else it was the label already in hand
      }
      const {act} = dialog;
      close();
      view.focusScan();
      act(data);
    }
    const heading = text => `<h3 id="dlgname">${esc(text)}</h3>`;
    const row = buttons => `<div class="row">${buttons}</div>`;
    function ask(text, yes, act) {
      open(heading(text) + row(`<button data-no="1">Cancel</button><button class="main" data-yes="1">${esc(yes)}</button>`),
        d => { if (d.yes) act(); });
    }
    async function pickName(then) {
      let shown, had;
      const show = failed => {
        const {names, operator} = rewinder.state();
        had = JSON.stringify(names);
        shown = open(failed ? heading('The names couldn\'t be loaded. Check the connection to Job Manager.') +
              row('<button>Close</button><button class="main" data-again="1">Try again</button>')
          : names === null ? heading('Loading names…') + row('<button>Close</button>')
          : !names.length ? heading('No rewinder names are set up. Add them in Settings, Tablets and handhelds.') + row('<button>Close</button>')
          : heading('Who is rewinding?') + `<div class="names">${names.map(n => `<button class="${n === operator ? 'on' : ''}" data-name="${esc(n)}">${esc(n)}</button>`).join('')}</div>`,
          d => {
            if (d.again) { pickName(then); return; }
            if (!d.name) return;
            rewinder.setOperator(d.name);
            if (then) then();
          });
      };
      show(false);
      try { await rewinder.connect(); } catch (e) {}        // seen below: there are still no names
      if (dialog !== shown) return;
      const {names} = rewinder.state();
      if (names === null) show(true);
      else if (JSON.stringify(names) !== had) show(false);  // changed in Settings since
    }
    const withName = act => { if (rewinder.needsName()) pickName(act); else act(); };

    /* A fob types into a dialog too. True: the key was the end of a scan, so it must not press a button. */
    function key(k) {
      if (now() - keyAt > 1000) keys = '';
      if (k === 'Enter') {
        const text = keys;
        keys = '';
        if (text.length < TICKET_LIKE) return false;
        scan({text, source: 'typed'});
        return true;
      }
      if (k.length !== 1 || (k === ' ' && !keys)) return false;       // a lone space presses the button
      keys += k;
      keyAt = now();
      return k === ' ';
    }

    /* ── scans ── */
    let collector = core.createCollector(), pulls = 0;      // for RFID outside rewinding; the rewinder has its own
    function refuse() {
      collector = core.createCollector();                   // so the same label can be scanned again at once
      feedback(false);
      view.warn(CLOSE_FIRST);
    }
    function lookUp(raw, quiet) {
      const mine = pulls;
      lookup(raw, onList(), quiet, () => mine !== pulls);
    }
    function several() {
      view.several();
      feedback(false);
    }
    /* Every scan. source: rfid, barcode or typed. None is dropped without a word. */
    function scan({text, source} = {}, options) {
      const tags = [...new Set(String(text == null ? '' : text).split(/[\r\n]+/).map(t => t.trim()).filter(Boolean))];
      if (!tags.length) return;
      if (rewinder.pinned) {
        const other = rewinder.state().reason === 'Other';
        if (!rewinder.scan(text, options)) return;
        if (dialog) close();                                // its question was about the label before
        else if (!other || rewinder.state().reason === 'Other') return;
        view.focusScan();                                   // the dialog or the reason box had the focus
      } else if (dialog) {
        refuse();
      } else if (source === 'rfid') {                       // one label per pull: tick() has the answer
        if (collector.push(splitTags(text), now())) pulls++;
      } else if (tags.length > 1) {
        several();
      } else {
        lookUp(tags[0], onList() && source === 'typed' && !tagLike(tags[0]));
      }
    }
    function tick() {
      if (dialog && wholeTags(keys) && now() - keyAt >= PAUSE_MS) key('Enter');
      if (typing && now() - typedAt >= PAUSE_MS) takeReason();
      rewinder.tick();
      const got = collector.due(now());
      if (!got) return;
      if (rewinder.pinned) scan({text: got.kind === 'one' ? got.epc : got.epcs.join('\n'), source: 'rfid'});
      else if (dialog) refuse();
      else if (got.kind === 'one') lookUp(got.epc, false);
      else several();
    }

    /* ── the reason box, which a fob can type a tag into ── */
    let typing = false, typedText = '', typedAt = 0;
    function reasonInput(text) {
      typing = true;
      typedText = text;
      typedAt = now();
      rewinder.activity();
      rewinder.setOther(text.slice(0, REASON_MAX));
    }
    /* What was typed, once it is whole: the tags at its end are a scan, the rest is the reason. */
    function takeReason() {
      if (!typing) return;
      typing = false;
      const digits = typedText.match(/[0-9a-f]*$/i)[0].length, end = typedText.length - Math.floor(digits / 24) * 24;
      const text = typedText.slice(0, end).slice(0, REASON_MAX), tags = typedText.slice(end);
      if (rewinder.state().reason === 'Other') {            // not when another scan has cleared it
        rewinder.setOther(text);
        if (text !== typedText) view.reason(text);
      }
      if (!tags) return;
      scan({text: tags, source: 'typed'}, {keepReason: true});
      view.focusScan();
    }

    /* A tag typed a moment ago, in either box, comes before what a button does. */
    function takeTyped() {
      takeReason();
      const text = view.takeTyped(wholeTags);
      if (text) scan({text, source: 'typed'});
    }

    return {
      scan, tick, tap, close, key, ask, pickName, withName, reasonInput,
      reasonEnter() { takeReason(); view.focusScan(); },
      markBad() { takeTyped(); rewinder.markBad(); },
      rangeFrom() { takeTyped(); rewinder.rangeFrom(); },
      confirmRange() { takeTyped(); rewinder.confirmRange(); },
      async finishRoll(andSend) {
        takeTyped();
        if (await rewinder.finish(andSend) !== 'not_done') return;
        ask('Encoding hasn\'t marked this roll done. Finish anyway?', 'Finish anyway', () => rewinder.finish(andSend, true));
      },
      get dialogOpen() { return !!dialog; },
    };
  }

  /* Several calls notice the connection come and go, so what counts is what the screen shows now. */
  function createConnection(draw) {
    let offline = false, drawn = false;
    return {
      get offline() { return offline; },
      set(value) {
        offline = value;
        if (offline === drawn) return;
        drawn = offline;
        draw();
      },
    };
  }

  /* at: the focused button's place, or -1 when none is. */
  function nextFocus(count, at, back) {
    if (!count) return -1;
    return back ? (at <= 0 ? count : at) - 1 : (at + 1) % count;
  }

  /* ── drawing ── */
  const esc = v => String(v == null ? '' : v).replace(/[&<>"']/g, c => ({'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'}[c]));
  const SIGN = {good: '✓', bad: '✕', warn: '!', unknown: '?', marked: '✕', wait: '…'};

  function cardHtml(card) {
    if (!card) return '<div class="rwcard t-wait"><b>Scan a label</b><span>Pull the trigger on a label of this roll.</span></div>';
    return `<div class="rwcard t-${esc(card.tone)}"><b><i aria-hidden="true">${SIGN[card.tone] || ''}</i>${esc(card.title)}</b>` +
      (card.detail ? `<span>${esc(card.detail)}</span>` : '') +
      (card.tail ? `<span class="data">…${esc(card.tail)}</span>` : '') +
      (card.open ? `<button data-act="open">Leave and open roll ${esc(card.open.roll)}</button>` : '') + '</div>';
  }
  /* where is shown for marks of another roll than the one on screen. */
  function rowsHtml(rows, withPlace) {
    const words = {waiting: 'Not sent yet', removing: 'Removing…', refused: 'Not saved', saved: ''};
    return rows.map(r => `<div class="rwrow r-${esc(r.state)}"><div><b>${esc(r.text)}</b>${r.reason ? ` <span>${esc(r.reason)}</span>` : ''}` +
      (withPlace ? `<small>${esc(r.where)}</small>` : '') +
      (words[r.state] ? `<em>${words[r.state]}</em>` : '') + (r.note ? `<small>${esc(r.note)}</small>` : '') + '</div>' +
      (r.state === 'refused' ? `<button data-act="dismiss" data-uid="${esc(r.uid)}">Dismiss</button>`
        : r.state === 'removing' ? '' : `<button class="x" data-act="remove" data-uid="${esc(r.uid)}" aria-label="Remove ${esc(r.text)}">×</button>`) + '</div>').join('');
  }
  function noticeHtml(notice) {
    return notice ? `<div class="rwnote t-${esc(notice.tone)}"><span>${esc(notice.text)}</span><button data-act="ok">OK</button></div>` : '';
  }

  const api = {createRewinder, createScreen, createConnection, nextFocus, cardHtml, rowsHtml, noticeHtml, REASONS};
  if (typeof module !== 'undefined' && module.exports) module.exports = api;
  else root.RewindPage = api;
})(this);
