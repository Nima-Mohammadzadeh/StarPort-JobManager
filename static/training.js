/* Training: the nine hands-on sign-offs and the changed work instructions to read and sign (jobmanager/training.py).
   Loaded before the page's own script: it uses its helpers ($, api, esc, ask, toast) once the page runs. */
/* training-logic:start (tests/training_test.js) */
const trnSame = (a, b) => { const k = v => String(v || '').trim().replace(/\s+/g, ' ').toLowerCase(); return !!k(a) && k(a) === k(b); };
/* Where one person stands on one sign-off: the newest record counts. */
function trnState(rows) {
  const last = (rows || [])[0];
  return !last ? {cls: '', text: 'Not yet'} : last.passed ? {cls: 'ok', text: 'Signed'} : {cls: 'again', text: 'Retrain'};
}
/* How many changes the name on this PC still has to read. 0 for a name that isn't on the list. */
function trnMine(toRead, me) {
  const hit = Object.entries(toRead || {}).find(([name]) => trnSame(name, me));
  return hit ? hit[1] : 0;
}
/* "entered on Sam's PC", only when that isn't the person who signed: nobody signs in, so the difference is worth seeing. */
function trnPc(row, signer) {
  return trnSame(row.entered_by, signer) ? '' : row.entered_by ? `, entered on a PC set to ${row.entered_by}` : ', entered on a PC with no name set';
}
const trnWi = c => (c.wi ? `WI-ENC-${c.wi} ${c.title}`.trim() : c.title);
/* Only a web address becomes a link. A folder path is copied instead: a browser can't open it. */
const trnIsLink = v => /^https?:\/\/\S+$/i.test(v || '');
/* training-logic:end */

let TRN = null, TRN_TAB = 'people', TRN_WHO = null, TRN_REQ = 0, TRN_BAR = '', TRN_RUN = null, TRN_DRAWN = '';
const trnDay = s => new Date(s.slice(0, 10) + 'T12:00').toLocaleDateString([], {year: 'numeric', month: 'short', day: 'numeric'});

function showToRead(toRead) {
  const me = operator(), n = trnMine(toRead, me), bar = $('#trn-bar');
  const h = n ? `<span><b>${esc(me)}</b>, ${n === 1 ? 'a work instruction changed. Please read and sign it.' : `${n} work instructions changed. Please read and sign them.`}</span><button class="btn sm primary" onclick="trnGoRead()">Read and sign</button>` : '';
  if (h === TRN_BAR) return;
  TRN_BAR = h; bar.innerHTML = h; bar.hidden = !h;
}
function trnGoRead() { TRN_TAB = 'changes'; showView('training'); }
async function loadTraining() {
  const req = ++TRN_REQ;
  try { const d = await api('/api/training'); if (req !== TRN_REQ) return; loadErr('trn-err'); trnGot(d); }
  catch (e) {
    if (req !== TRN_REQ) return;
    loadErr('trn-err', 'Training', e, loadTraining);
  }
}
function trnGot(d) {
  TRN = d; renderTraining();
  showToRead(Object.fromEntries(d.people.map(p => [p.name, p.to_read.length])));
}
function trnTab(t) { TRN_TAB = t; TRN_WHO = null; renderTraining(); }
function trnOpen(id) { TRN_WHO = id; TRN_TAB = 'people'; renderTraining(); }

function renderTraining() {
  document.querySelectorAll('#v-training .seg button').forEach(b => { const on = b.dataset.tab === TRN_TAB; b.classList.toggle('on', on); b.setAttribute('aria-pressed', on); });
  if (!TRN) return;
  const person = [...TRN.people, ...TRN.left].find(p => p.id === TRN_WHO);
  const acts = TRN_TAB === 'changes' ? '<button class="btn primary" onclick="trnPost()">A work instruction changed</button>'
    : person ? '' : '<button class="btn primary" onclick="trnAdd()">Add people</button>';
  const h = TRN_TAB === 'changes' ? trnChangesHtml() : person ? trnPersonHtml(person) : trnPeopleHtml();
  if (acts + h === TRN_DRAWN) return;                          // nothing new: leave the focus where it is
  TRN_DRAWN = acts + h; $('#trn-acts').innerHTML = acts; $('#trn-body').innerHTML = h;
}
function trnPeopleHtml() {
  const left = TRN.left.length ? `<details class="more" style="margin-top:14px"><summary>No longer here (${TRN.left.length})</summary>${TRN.left.map(p =>
    `<div class="trn-row"><span class="trn-c">${p.passed} of 9</span><div><button class="trn-name" onclick="trnOpen(${p.id})">${esc(p.name)}</button></div><button class="btn sm" onclick="trnHere(${p.id}, true)">Bring back</button></div>`).join('')}</details>` : '';
  if (!TRN.people.length) return `<div class="trn-card empty">Nobody is on the list yet. Add everyone who works in encoding, then record what each person has shown.<br><button class="btn primary" style="margin-top:12px" onclick="trnAdd()">Add people</button></div>${left}`;
  return `<div class="trn-scroll"><table class="trn-t"><thead><tr><th scope="col">Name</th><th scope="col">Signed</th><th scope="col">To read</th>${TRN.signoffs.map(s => `<th scope="col" title="${esc(s.name)}, ${esc(s.wi)}">${esc(s.short)}</th>`).join('')}</tr></thead><tbody>${TRN.people.map(p =>
    `<tr><th scope="row"><button class="trn-name" onclick="trnOpen(${p.id})">${esc(p.name)}</button></th><td><b>${p.passed} of 9</b></td><td>${p.to_read.length ? `<span class="trn-c again">${p.to_read.length} to read</span>` : 'None'}</td>${TRN.signoffs.map(s => { const st = trnState(p.signoffs[s.key]); return `<td><span class="trn-c ${st.cls}">${st.text}</span></td>`; }).join('')}</tr>`).join('')}</tbody></table></div>
    <p class="trn-note" style="margin-top:10px">Press a name to see what is left to learn and to sign something off.</p>${left}`;
}
function trnRecord(r, first) {
  const lv = TRN.levels.find(l => l.level === r.level);
  return `<div class="sub">${first ? '' : 'Earlier: '}${r.passed ? 'Passed' : 'Retrain'}, ${esc(trnDay(r.done_on))}, signed by ${esc(r.trainer)}. Level ${r.level}${lv ? ` (${esc(lv.name)})` : ''}${esc(trnPc(r, r.trainer))}.${r.note ? ` Note: ${esc(r.note)}` : ''}
    <button class="back" onclick="trnBack('signoffs', ${r.id})">Take back</button></div>`;
}
function trnPersonHtml(p) {
  const here = !p.left_at, learn = TRN.signoffs.filter(s => trnState(p.signoffs[s.key]).cls !== 'ok');
  const row = s => {
    const rows = p.signoffs[s.key], st = trnState(rows);
    return `<div class="trn-row"><span><span class="trn-c ${st.cls}">${st.text}</span></span><div><b>${esc(s.name)}</b> <span class="sub">${esc(s.wi)}</span>
      <div>${esc(s.passes)}</div>${rows.map((r, i) => trnRecord(r, !i)).join('')}</div>${here ? `<button class="btn sm${st.cls === 'ok' ? ' quiet' : ''}" aria-label="${st.cls === 'ok' ? 'Record again' : 'Sign off'}: ${esc(s.name)}" onclick="trnSignOff(${p.id}, '${s.key}')">${st.cls === 'ok' ? 'Record again' : 'Sign off'}</button>` : ''}</div>`;
  };
  const done = TRN.signoffs.filter(s => !learn.includes(s));
  return `<button class="btn sm" style="margin-bottom:10px" onclick="trnTab('people')">‹ Everyone</button>
    <div class="trn-card"><div class="trn-top"><div><h2>${esc(p.name)}</h2><span class="sub">${p.passed} of 9 signed${here ? '' : `. Taken off the list ${esc(trnDay(p.left_at))}`}</span></div>
      ${here ? `<button class="btn sm" onclick="trnRename(${p.id})">Change name</button><button class="btn sm" onclick="trnHere(${p.id}, false)">Take off the list</button>` : `<button class="btn sm" onclick="trnHere(${p.id}, true)">Bring back</button>`}</div>
      ${p.to_read.length ? `<p style="margin:10px 0 0">${p.to_read.length === 1 ? 'One changed work instruction' : `${p.to_read.length} changed work instructions`} to read and sign. <button class="btn sm" onclick="trnTab('changes')">Show</button></p>` : ''}</div>
    ${learn.length ? `<div class="trn-card"><h3>Left to learn (${learn.length})</h3><p class="sub" style="margin:0 0 8px">Each is signed by the trainer after watching it done.</p>${learn.map(row).join('')}</div>` : ''}
    ${done.length ? `<div class="trn-card"><h3>Signed (${done.length})</h3>${done.map(row).join('')}</div>` : ''}`;
}
function trnChangesHtml() {
  const now = TRN.changes.filter(c => c.current), old = TRN.changes.filter(c => !c.current);
  const place = c => !c.place ? '' : `<div class="trn-place"><span class="sub">Read it at</span>${trnIsLink(c.place)
    ? `<a class="help-link" style="white-space:normal" href="${esc(c.place)}" target="_blank" rel="noopener noreferrer">${esc(c.place)}</a>`
    : `<span class="data">${esc(c.place)}</span><button class="btn sm" data-path="${esc(c.place)}" onclick="copyPlain(this)">Copy</button>`}</div>`;
  const signed = c => c.reads.map(r => `<div>${esc(r.name)}, ${esc(trnDay(r.signed_at))}<span class="sub">${esc(trnPc(r, r.name))}</span> <button class="back" aria-label="Take back the signature of ${esc(r.name)}" onclick="trnBack('reads', ${r.id})">Take back</button></div>`).join('') || 'Nobody yet';
  const card = c => `<div class="trn-card"><div class="trn-top"><div><h3>${esc(trnWi(c))}</h3><span class="sub">Revision ${esc(c.revision)}, from ${esc(c.posted_by)}, ${esc(trnDay(c.posted_at))}</span></div>
    ${c.current ? `<button class="btn sm quiet" onclick="trnBack('changes', ${c.id})">Take back</button>${c.waiting.length ? `<button class="btn sm primary" onclick="trnRead(${c.id})">I have read it</button>` : ''}` : ''}</div>
    <div class="trn-what">${esc(c.what)}</div>${place(c)}
    <dl><dt>Signed (${c.reads.length})</dt><dd>${signed(c)}</dd>${c.current ? `<dt>Not yet (${c.waiting.length})</dt><dd>${c.waiting.map(p => esc(p.name)).join(', ') || (TRN.people.length ? 'Nobody' : 'Nobody is on the People list yet')}</dd>` : ''}</dl></div>`;
  return (now.map(card).join('') || '<div class="trn-card empty">Nothing to read and sign. When a work instruction changes, press <b>A work instruction changed</b>. Everyone on the People list then gets it.</div>')
    + (old.length ? `<details class="more"><summary>Replaced by a newer revision (${old.length})</summary>${old.map(card).join('')}</details>` : '');
}

/* Every form: run saves and answers with the words to show. What it throws stays in the box with what was typed. */
function trnBox(title, html, ok, run) {
  $('#trn-title').textContent = title; $('#trn-form').innerHTML = html; $('#trn-msg').textContent = ''; $('#trn-ok').textContent = ok;
  TRN_RUN = run; openOv('ov-trn');
  setTimeout(() => { const f = $('#trn-form').querySelector('input,textarea,select'); if (f) f.focus(); }, 30);
}
async function trnSave() {
  const run = TRN_RUN, btn = $('#trn-ok'); if (!run || btn.disabled) return;
  btn.disabled = true; $('#trn-msg').textContent = '';
  try { const said = await run(); if (TRN_RUN === run) closeOv('ov-trn'); toast(said); }
  catch (e) { $('#trn-msg').textContent = e.message; }
  finally { btn.disabled = false; }
}
/* The answer to every save is the whole list, so an older one still on its way must not replace it. */
async function trnSend(url, body, method = 'POST') {
  const d = await api('/api/training/' + url, {method, body: {...body, who: body.who || operator()}});
  TRN_REQ++; loadErr('trn-err'); trnGot(d);
}
const trnVal = id => $('#trn-' + id).value.trim();

function trnAdd() {
  const have = [...TRN.people, ...TRN.left], names = String((META && META.settings || {}).encoders || '').split('\n').filter(n => n.trim() && !have.some(p => trnSame(p.name, n)));
  trnBox('Add people', `<label class="f">Names, one on each line<textarea class="i" id="trn-names" rows="7" placeholder="Sam&#10;Alex">${esc(names.join('\n'))}</textarea></label>
    <p class="sub" style="margin:0;color:var(--muted)">${names.length ? 'These come from Encoder names in Settings. Remove any that don\'t belong and add the rest. ' : ''}Use the same name as on the person's PC, so the line at the top of the screen reaches them.</p>`, 'Add',
    async () => { await trnSend('people', {names: $('#trn-names').value}); return 'Added to the list'; });
}
function trnRename(id) {
  const p = TRN.people.find(x => x.id === id);
  trnBox('Change name', `<label class="f">Name<input class="i" id="trn-name" maxlength="40" autocomplete="off" value="${esc(p.name)}"></label>`, 'Save',
    async () => { await trnSend('people/' + id, {name: trnVal('name')}, 'PATCH'); return 'Name saved'; });
}
async function trnHere(id, here) {
  const p = [...TRN.people, ...TRN.left].find(x => x.id === id);
  if (!here && !await ask({title: `Take ${p.name} off the list?`, text: 'Their sign-offs and signatures are kept under No longer here, and you can bring them back.', ok: 'Take off the list'})) return;
  try { await trnSend('people/' + id, {here}, 'PATCH'); toast(here ? `${p.name} is back on the list` : `${p.name} was taken off the list`); if (!here) trnTab('people'); }
  catch (e) { toast(e.message, true); }
}
function trnSignOff(id, key) {
  const p = TRN.people.find(x => x.id === id), s = TRN.signoffs.find(x => x.key === key);
  const had = Object.values(p.signoffs).flat().sort((a, b) => b.id - a.id)[0];
  trnBox(`${s.name}: ${p.name}`, `<p style="margin:0"><b>Pass when the trainee:</b> ${esc(s.passes)}. <span style="color:var(--muted)">${esc(s.wi)}</span></p>
    <div class="trn-two"><label class="f">Result<select class="i" id="trn-result"><option value="">Choose</option><option value="1">Pass</option><option value="0">Retrain</option></select></label>
    <label class="f">Level<select class="i" id="trn-level">${TRN.levels.map(l => `<option value="${l.level}"${had && had.level === l.level ? ' selected' : ''}>${l.level}. ${esc(l.name)}</option>`).join('')}</select></label></div>
    <div class="trn-two"><label class="f">Trainer who watched<input class="i" id="trn-trainer" list="dl-names" maxlength="40" autocomplete="off" value="${trnSame(operator(), p.name) ? '' : esc(operator())}"></label>
    <label class="f">Date shown<input class="i" type="date" id="trn-date" value="${localIso()}" max="${localIso()}"></label></div>
    <label class="f">Note (optional)<input class="i" id="trn-extra" maxlength="200" autocomplete="off" placeholder="Which printer, or what to practice"></label>`, 'Save',
    async () => {
      const result = $('#trn-result').value;
      await trnSend(`people/${id}/signoffs`, {item: key, passed: result ? result === '1' : null, level: $('#trn-level').value, trainer: trnVal('trainer'), done_on: $('#trn-date').value, note: trnVal('extra')});
      return `${s.name} recorded for ${p.name}`;
    });
}
function trnPost() {
  trnBox('A work instruction changed', `<label class="f">Which one<input class="i" id="trn-which" list="trn-wis" maxlength="90" autocomplete="off" placeholder="Pick from the list or type its number"></label>
    <datalist id="trn-wis">${TRN.work_instructions.map(w => `<option value="${esc(w)}">`).join('')}</datalist>
    <div class="trn-two"><label class="f">New revision<input class="i" id="trn-rev" maxlength="20" autocomplete="off" placeholder="2.3"></label>
    <label class="f">Your name<input class="i" id="trn-by" list="dl-names" maxlength="40" autocomplete="off" value="${esc(operator())}"></label></div>
    <label class="f">What changed<textarea class="i" id="trn-changed" rows="6" maxlength="2000" placeholder="Step 4 is new: clean the sensor before you calibrate."></textarea></label>
    <label class="f">Where to read all of it (optional)<input class="i" id="trn-where" maxlength="400" autocomplete="off" placeholder="A folder path or a web address"></label>
    <p class="sub" style="margin:0;color:var(--muted)">Everyone on the People list gets it, new people too. It replaces an earlier change to the same work instruction.</p>`, 'Send to everyone',
    async () => {
      const by = trnVal('by');
      await trnSend('changes', {which: trnVal('which'), revision: trnVal('rev'), what: $('#trn-changed').value, place: trnVal('where'), who: by});
      if (!operator()) rememberSigner(by);
      return 'Everyone on the list has it to read and sign';
    });
}
function trnRead(id) {
  const c = TRN.changes.find(x => x.id === id), mine = c.waiting.find(p => trnSame(p.name, operator()));
  trnBox('Read and sign', `<p style="margin:0">${esc(trnWi(c))}, revision ${esc(c.revision)}</p>
    <label class="f">Your name<select class="i" id="trn-reader"><option value="">Pick your name</option>${c.waiting.map(p => `<option value="${p.id}"${mine === p ? ' selected' : ''}>${esc(p.name)}</option>`).join('')}</select></label>
    <p class="sub" style="margin:0;color:var(--muted)">Sign only for yourself, after you have read it.</p>`, 'I have read it',
    async () => { await trnSend(`changes/${id}/sign`, {person_id: $('#trn-reader').value}); return 'Signed'; });
}
async function trnBack(kind, id) {
  const text = {signoffs: 'Use this for a mistake. If someone needs more practice, record Retrain instead.', reads: 'Use this when the wrong name was picked. The person gets it to read and sign again.',
    changes: 'It leaves everyone\'s list. If it replaced an earlier change, that one comes back.'}[kind];
  if (!await ask({title: {signoffs: 'Take this sign-off back?', reads: 'Take this signature back?', changes: 'Take this change back?'}[kind], text, ok: 'Take back', danger: true})) return;
  try { await trnSend(`${kind}/${id}/take-back`, {}); toast('Taken back'); } catch (e) { toast(e.message, true); }
}
