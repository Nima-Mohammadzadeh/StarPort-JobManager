/* The rewind page's decisions: what a scan is shown as, one label per trigger pull, ranges, and the marks
   waiting to be sent. No page, network, storage or clock in here: the caller passes them in.
   Loaded as a script tag (its functions are globals) and by Node (tests/rewind_core_test.js). */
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
    if (result.result === 'found' && roll && same(roll.job_id, pinned.job)) {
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
                 : shown('bad', 'Not a label', `That is a job ticket (${whose}). Scan a label.`);
    }
    return shown('bad', TITLES[result.result] || 'Not accepted', result.message || 'Scan it again.');
  }

  /* ── one label per trigger pull (the floor page's rule) ── */
  /* Reads that arrive close together are one pull: one distinct tag is used, two or more are refused. A used tag
     is ignored for cooldownMs (a held trigger). One text may hold several tags on separate lines. */
  function createCollector({burstMs = 400, cooldownMs = 1500} = {}) {
    let tags = [], lastAt = 0, used = {tag: '', until: 0};
    return {
      push(text, now) {
        let taken = false;
        for (const line of String(text == null ? '' : text).split(/[\r\n]+/)) {
          const tag = line.trim();
          if (!tag || (tag === used.tag && now < used.until)) continue;
          if (!tags.includes(tag)) tags.push(tag);
          lastAt = now;
          taken = true;
        }
        return taken;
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
  const usable = i => !!i && typeof i.uid === 'string' && typeof i.db_id === 'string' && !!i.body &&
                      typeof i.body === 'object' && (i.state === 'waiting' || i.state === 'refused');

  /* load() gives back the text save(text) was last given, or nothing. post(item) resolves to {status, data} and
     rejects when there is no connection. dbId is the database the page is talking to. */
  function createOutbox({load, save, post, dbId, onChange}) {
    let list = [], unreadable, running = null, sending = null;
    const accepted = new Set();                                  // uids the server took since the page opened

    let stored;
    try {
      stored = load();
      if (stored) {
        const got = JSON.parse(stored);
        if (!Array.isArray(got) || !got.every(usable)) throw new Error('not a list of marks');
        list = got;
      }
    } catch (e) {
      unreadable = stored || String(e);
    }

    const find = uid => list.find(i => i.uid === uid);
    const without = uid => list.filter(i => i.uid !== uid);
    /* An item as the page sees it. `tried` (posted, so the server may have it) stays internal. */
    function view(item) {
      const out = JSON.parse(JSON.stringify(item));
      delete out.tried;
      return out.db_id === dbId ? out : {...out, state: 'refused', error: OTHER_DB};
    }
    /* Saved first: when save() throws, nothing has changed. */
    function commit(next) {
      save(JSON.stringify(next));
      list = next;
      try { if (onChange) onChange(); } catch (e) { console.error(e); }
    }

    /* One post. False stops the flush and leaves the item, and those behind it, waiting. */
    async function send(item) {
      let finished;
      sending = {uid: item.uid, done: new Promise(resolve => finished = resolve)};
      try {
        item.tried = true;
        try { save(JSON.stringify(list)); } catch (e) {}          // only remembers the try; the mark is already saved
        const reply = await post(view(item));
        const status = reply.status;
        if (status >= 200 && status < 300) {
          accepted.add(item.uid);
          commit(without(item.uid));
          return true;
        }
        if (!(status >= 400 && status < 500) || status === 408 || status === 429) return false;
        const data = reply.data || {};
        const refused = {...item, state: 'refused', error: data.error || `Refused (HTTP ${status}).`};
        if (data.dropped) refused.dropped = true;
        commit(list.map(i => i.uid === item.uid ? refused : i));
        return true;
      } catch (e) {
        return false;                                             // no connection, or the result couldn't be saved
      } finally {
        sending = null;
        finished();
      }
    }

    async function run() {
      await null;                    // so `running` is set before it can be cleared, even with nothing to send
      try {
        let item;
        while ((item = list.find(i => i.state === 'waiting' && i.db_id === dbId))) {
          if (!await send(item)) return;
        }
      } finally {
        running = null;
      }
    }
    function flush() {
      return running || (running = run());
    }

    return {
      unreadable,
      add({uid, job_id, body}) {
        const item = JSON.parse(JSON.stringify(
          {uid, db_id: dbId, job_id, body: {...body, uid, db_id: dbId}, state: 'waiting', error: null}));
        commit([...list, item]);
        return view(item);
      },
      flush,
      items: () => list.map(view),
      waiting: () => list.filter(i => view(i).state === 'waiting').length,
      /* A mark the server may have is sent first, so it is never dropped from the device alone. */
      async dismiss(uid) {
        let item = find(uid);
        if (item && item.tried && view(item).state === 'waiting') {
          await (sending && sending.uid === uid ? sending.done : flush());
          item = find(uid);
          if (item && view(item).state === 'waiting') return {removed: false, onServer: null};
        }
        if (!item) return {removed: true, onServer: accepted.has(uid)};
        commit(without(uid));
        return {removed: true, onServer: false};
      },
    };
  }

  const api = {verdict, createCollector, createRange, createOutbox};
  if (typeof module !== 'undefined' && module.exports) module.exports = api;
  else Object.assign(root, api);
})(this);
