/* The rewind page's decisions: what a scan is shown as, one label per trigger pull, ranges, and the marks
   waiting to be sent. No page, network, storage or clock in here: the caller passes them in.
   Loaded as a script tag (its functions are globals) and by Node (tests/rewind_core_test.js).

   verdict(result, pinned) -> {tone, title, detail, canMark, open}
   createCollector({burstMs, cooldownMs}) -> {push(text, now), activity(now), due(now)}
     activity: a keystroke, so a tag being typed slowly stays in the same pull.
   createRange() -> {start(scan), step(scan), cancel(), state}
   createOutbox({load, save, post, dbId, onChange}) -> {add(mark), flush(), items(), dismiss(uid), waiting(), unreadable}
     Storage is read again for every call, so two open pages share it. onChange fires for this page's own changes.
     add throws, with nothing saved, when the mark can't be saved or read back.
     flush resolves with why it stopped: "done", "offline", "server" (a mark got a 5xx, or a reply that doesn't
     name it, and stays waiting) or "storage" (the device couldn't read or save).
     dismiss resolves {removed, onServer}. onServer null with removed true: the server may have it, so delete it
     there too. removed false: still waiting, because the server can't be asked. */
(function (root) {
  'use strict';

  /* ── verdict ── */
  const TITLES = {other_job: 'Other job', wrong_product: 'Wrong product', not_issued: 'Not issued', invalid: 'Not valid',
                  tid: 'TID, not an EPC', ambiguous: 'In more than one job', job_archived: 'Job archived'};
  const same = (a, b) => a != null && b != null && Number(a) === Number(b);
  const num = n => Number(n).toLocaleString('en-US');
  const shown = (tone, title, detail, canMark = false, open = null) => ({tone, title, detail, canMark, open});

  /* result: the reply of /api/rewind/lookup, or null when offline. pinned: {job, roll} being rewound.
     Only a label the server found on the pinned job and roll is ever 'good'. */
  function verdict(result, pinned) {
    if (!result || typeof result.result !== 'string') {                    // offline, or the lookup itself failed
      return shown('unknown', 'Not checked', 'Job Manager couldn\'t check this tag.', true);
    }
    const roll = result.roll;
    if (result.result === 'found' && roll) {
      if (!same(roll.job_id, pinned.job)) {
        const job = [roll.customer, roll.job_ticket || roll.job_number].filter(Boolean);
        const named = job.length > 1 ? `${job[0]}, ticket ${job[1]}` : job[0] || 'another job';
        return shown('bad', 'Other job', `This label is from ${named}.`);
      }
      if (same(roll.roll_number, pinned.roll)) {
        const end = roll.position === 'first' || roll.position === 'last' ? ' · ' + roll.position.toUpperCase() : '';
        const label = roll.label_no ? `Label ${num(roll.label_no)} of ${num(roll.quantity)}${end}` : '';
        return shown('good', 'Right roll', label, true);
      }
      const what = roll.label_no ? 'Label ' + num(roll.label_no) : 'This label';
      return shown('bad', `${what} is from roll ${roll.roll_number}`, '', false,
                   {job: roll.job_id, roll: roll.roll_number});
    }
    if (result.result === 'job') {                       // a GO2 tag (only the job is known), or a job ticket
      const go2 = /^E2004[0-9A-F]{19}$/.test(result.epc);
      if (go2 && same(result.job_id, pinned.job)) return shown('warn', 'Right job. A GO2 tag doesn\'t say which roll', '');
      const whose = result.customer || 'another job';
      return go2 ? shown('bad', 'Other job', `This GO2 tag is from ${whose}.`)
                 : shown('bad', 'Not a label', 'That\'s a job ticket. Leave this roll to open it.');
    }
    return shown('bad', TITLES[result.result] || 'Not accepted', result.message || 'Scan it again.');
  }

  /* ── one label per trigger pull (the floor page's rule) ── */
  /* Reads that arrive close together are one pull: one distinct tag is used, two or more are refused. A used tag
     is ignored for cooldownMs (a held trigger), but not in a text that also holds another tag: that is two labels.
     One text may hold several tags on separate lines. */
  function createCollector({burstMs = 400, cooldownMs = 1500} = {}) {
    let tags = [], lastAt = 0, used = {tag: '', until: 0};
    return {
      push(text, now) {
        const read = [...new Set(String(text == null ? '' : text).split(/[\r\n]+/).map(line => line.trim()).filter(Boolean))];
        if (!read.length || (read.length === 1 && read[0] === used.tag && now < used.until)) return false;
        for (const tag of read) if (!tags.includes(tag)) tags.push(tag);
        lastAt = now;
        return true;
      },
      activity(now) {                        // a keystroke while a burst is open keeps it open (slow typing)
        if (tags.length) lastAt = now;
      },
      due(now) {
        if (!tags.length || now - lastAt < burstMs) return null;
        const got = tags; tags = [];
        if (got.length > 1) return {kind: 'many', epcs: got};
        used = {tag: got[0], until: now + cooldownMs};
        return {kind: 'one', epc: got[0]};
      },
    };
  }

  /* ── range: two scans on one roll ── */
  /* A scan is a lookup reply. state is the first end's reply while the range is open, else null. A second label of
     the same roll, in either order, closes it and gives the label numbers. */
  function createRange() {
    const label = scan => scan && scan.result === 'found' && scan.roll && scan.roll.label_no ? scan.roll : null;
    let first = null;
    return {
      get state() { return first; },
      start(scan) { first = label(scan) ? scan : null; },
      step(scan) {
        const b = label(scan), a = first && first.roll;
        if (!a || !b || !same(a.job_id, b.job_id) || !same(a.roll_number, b.roll_number)) return null;
        first = null;
        const from = Math.min(a.label_no, b.label_no), to = Math.max(a.label_no, b.label_no);
        return {from, to, count: to - from + 1};
      },
      cancel() { first = null; },
    };
  }

  /* ── outbox: marks waiting to reach Job Manager ── */
  const OTHER_DB = 'Saved for a different Job Manager database. Scan the label again.';
  const usable = i => !!i && typeof i.uid === 'string' && !!i.uid && typeof i.db_id === 'string' && !!i.db_id &&
                      !!i.body && typeof i.body === 'object' && (i.state === 'waiting' || i.state === 'refused');

  /* load() gives back the text save(text) was last given, or nothing; both are synchronous. post(item) resolves to
     {status, data} and rejects when there is no connection. It must settle: nothing else is sent until it does,
     so the page has to time it out. dbId is the database the page is talking to. */
  function createOutbox({load, save, post, dbId, onChange}) {
    let list = [], unreadable, running = null, sending = null;
    const accepted = new Set();                                  // uids the server took since the page opened
    const outcomes = new Map();                                  // uid -> how its last post ended

    /* What is stored now. Throws only when load() does, so what can't be read is never written over. */
    function read() {
      const stored = load();
      list = [];
      if (stored) {
        try {
          const got = JSON.parse(stored);
          if (!Array.isArray(got) || !got.every(usable)) throw new Error('not a list of marks');
          list = got;
        } catch (e) {
          unreadable = stored;
        }
      }
      return list;
    }
    /* For showing: the last good read when storage can't be read now. */
    function current() {
      try { return read(); } catch (e) { unreadable = unreadable || String(e); return list; }
    }
    current();

    const find = uid => current().find(i => i.uid === uid);
    /* An item as the page sees it. `tried` (posted, so the server may have it) stays internal. */
    function view(item) {
      const out = JSON.parse(JSON.stringify(item));
      delete out.tried;
      return out.db_id === dbId ? out : {...out, state: 'refused', error: OTHER_DB};
    }
    function write(next) {
      save(JSON.stringify(next));
      list = next;
    }
    /* Read again, change, save. When either end throws, nothing has changed. */
    function commit(change) {
      write(change(read()));
      try { if (onChange) onChange(); } catch (e) { console.error(e); }
    }
    /* Remove (change gives null) or replace one stored item. One another page removed stays removed. */
    function update(uid, change) {
      if (!read().some(i => i.uid === uid)) return;
      commit(now => now.map(i => i.uid === uid ? change(i) : i).filter(Boolean));
    }

    /* One post. 'ok' (saved or refused), '5xx', 'odd' (a reply that doesn't settle it), 'offline' or 'storage'. */
    async function attempt(uid) {
      const item = read().find(i => i.uid === uid);
      if (!item) return 'ok';
      if (!item.tried) {                        // noted first: unless it is, a lost reply could not be told apart
        item.tried = true;
        write(list);
      }
      let reply;
      try { reply = await post(view(item)); } catch (e) { return 'offline'; }
      const status = reply && reply.status, data = (reply && reply.data) || {};
      if (status >= 200 && status < 300 && data.uid === uid) {
        accepted.add(uid);
        update(uid, () => null);
        return 'ok';
      }
      if (status === 408 || status === 429) return 'offline';
      if (status >= 500) return '5xx';
      if (!(status >= 400)) return 'odd';
      const refused = {state: 'refused', error: data.error || `Refused (HTTP ${status}).`};
      if (data.dropped) refused.dropped = true;
      update(uid, i => ({...i, ...refused}));
      return 'ok';
    }
    async function send(uid) {
      let finished, outcome = 'storage';
      sending = {uid, done: new Promise(resolve => finished = resolve)};
      try {
        outcome = await attempt(uid);
      } catch (e) {
        // load or save failed: the item is as it was
      }
      outcomes.set(uid, outcome);
      sending = null;
      finished();
      return outcome;
    }

    async function run() {
      await null;                    // so `running` is set before it can be cleared, even with nothing to send
      try {
        const tried = new Set();
        let why = 'done';
        for (;;) {
          let item;
          try {
            item = read().find(i => i.state === 'waiting' && i.db_id === dbId && !tried.has(i.uid));
          } catch (e) {
            return 'storage';
          }
          if (!item) return why;
          tried.add(item.uid);
          const outcome = await send(item.uid);
          if (outcome === 'offline' || outcome === 'storage') return outcome;
          if (outcome !== 'ok') why = 'server';
        }
      } finally {
        running = null;
      }
    }
    function flush() {
      return running || (running = run());
    }

    return {
      get unreadable() { return unreadable; },
      add({uid, job_id, body}) {
        const item = JSON.parse(JSON.stringify(
          {uid, db_id: dbId, job_id, body: {...body, uid, db_id: dbId}, state: 'waiting', error: null}));
        if (!usable(item)) throw new Error('This mark can\'t be saved: it has no ID or database.');
        commit(now => [...now, item]);
        return view(item);
      },
      flush,
      items: () => current().map(view),
      waiting: () => current().filter(i => view(i).state === 'waiting').length,
      /* A mark the server may have is sent first, so it is never dropped from the device alone. */
      async dismiss(uid) {
        let item = read().find(i => i.uid === uid), onServer = false;   // rejects when storage can't be read
        if (item && item.tried && view(item).state === 'waiting') {
          if (sending && sending.uid === uid) {
            await sending.done;
          } else {
            while (running) await running;                         // that pass may already be past this mark
            outcomes.delete(uid);
            await flush();
          }
          item = find(uid);
          if (item && view(item).state === 'waiting') {
            if (outcomes.get(uid) !== '5xx') return {removed: false, onServer: null};
            onServer = null;                                       // the server fails on it: it may have it
          }
        }
        if (!item) return {removed: true, onServer: accepted.has(uid) || null};
        update(uid, () => null);
        return {removed: true, onServer};
      },
    };
  }

  const api = {verdict, createCollector, createRange, createOutbox};
  if (typeof module !== 'undefined' && module.exports) module.exports = api;
  else Object.assign(root, api);
})(this);
