/* "Something's wrong at the printer": pick what you see on a roll, get what to check first one step at a time, and stop for the
   Encoding Lead when it's time. The steps come with the page (META.printer_faults, jobmanager/printer_problems.py), and the server
   keeps the record. Loaded after the page's own script and uses its helpers ($, api, esc, toast, openOv, WORK). */
/* trouble-logic:start */
/* The place in the fault's steps of the next one not tried yet, or -1 when all were. */
const trNext = (fault, tried) => fault.steps.findIndex(s => !tried.includes(s));
/* [[group, faults]] in the order they come. */
function trGroups(faults) {
  const m = new Map();
  faults.forEach(f => { if (!m.has(f.group)) m.set(f.group, []); m.get(f.group).push(f); });
  return [...m];
}
/* The problem on roll n that hasn't ended, or null. */
const trOpenOn = (problems, n) => (problems || []).find(p => p.roll_number === n && !p.ended_at) || null;
/* What fixed it, filled in from the last step tried. The person can change it. */
const trGuess = p => p.result === 'open' && p.checks.length ? p.checks[p.checks.length - 1] : '';
/* What is still missing before a problem can end, in words, or ''. */
function trEndNeeds(p, a) {
  if (!a.fix.trim()) return 'Say what fixed it.';
  if (p.result === 'lead' && !a.approved_by.trim()) return 'Enter which Encoding Lead approved going on.';
  return '';
}
/* What a quality problem starts with when it is logged from this one (see logProblem). */
const trForLog = p => ({job_id: p.job_id, rolls: String(p.roll_number), what: p.what + (p.message ? `: ${p.message}` : '') + (p.printer ? ` (${p.printer})` : ''),
  cause: '', fix: p.fix || '', ref: `fault:${p.id}`});
/* trouble-logic:end */

/* TR while the window is open: {j, n, who, screen: pick|steps|lead|end, fault, p, message, damaged, fix, approved_by, bad, busy, finish}.
   p: the saved problem, once there is one. finish: set when a roll action asked for the ending; it gets the answer, or null. */
let TR = null;
const trFault = k => META.printer_faults.find(f => f.key === k);

async function troubleOpen(n) {
  const j = WORK.job, p = trOpenOn(WORK.problems, n);
  const who = await rollWho(n, `Who is on roll ${n}?`);
  if (!who) { if (ENCODERS.length) rowNeed(n, {printer: false, name: true}); return; }
  const fault = p && trFault(p.fault);
  trShow({j, n, who, p, fault, message: p && p.message || '', screen: !p ? 'pick' : p.result === 'lead' ? 'end' : !fault ? 'end' : trNext(fault, p.checks) < 0 ? 'lead' : 'steps'});
}
/* The ending, asked by Resume, Start or Complete. Resolves the answer to send with it, or null. */
function askProblemEnd(j, n, p, body, bad) {
  const was = body.problem || {};
  return new Promise(finish => trShow({j, n, who: body.operator, p, fault: trFault(p.fault), screen: 'end', finish, bad, done: body.status === 'complete',
    message: p.message || '', ...(was.fix ? {fix: was.fix, damaged: was.damaged, approved_by: was.approved_by} : {})}));
}
function trShow(tr) {
  TR = {damaged: '', approved_by: '', bad: '', busy: false, ...tr};
  if (TR.fix === undefined) TR.fix = TR.p ? trGuess(TR.p) : '';
  trDraw(); openOv('ov-trouble'); setTimeout(trFocus, 30);
}
function troubleClose(answer = null) {
  const t = TR; if (!t) return;
  TR = null; closeOv('ov-trouble');
  if (t.finish) t.finish(answer);
  else if (t.changed && WORK && WORK.job.id === t.j.id) openWork(t.j.id);
}
function trFocus() {
  if (!TR) return;
  const f = document.querySelector('#tr-body [data-first]') || document.querySelector('#tr-body button, #tr-foot button'); if (f) f.focus({preventScroll: true});
}
const trGo = screen => { TR.screen = screen; TR.bad = ''; trDraw(); trFocus(); };

function trPickHtml() {
  return trGroups(META.printer_faults).map(([g, fs]) => `<div class="tr-g" role="group" aria-label="${esc(g)}"><b>${esc(g)}</b><div class="tr-opts">${fs.map(f =>
    `<button type="button" class="btn tr-opt" data-tr="pick" data-k="${esc(f.key)}">${esc(f.title)}</button>`).join('')}</div></div>`).join('');
}
function trStepsHtml() {
  const f = TR.fault, tried = TR.p ? TR.p.checks : [], at = trNext(f, tried), must = f.key === 'other';
  return `<div class="tr-safe"><b>Pause the printer first.</b> Keep any label you're not sure about away from the good ones.</div>
    <label class="f">${must ? 'What do you see?' : 'Message on the printer, word for word (if there is one)'}<input class="i" id="tr-message" maxlength="300" autocomplete="off" value="${esc(TR.message)}" ${must ? 'data-first' : ''}></label>
    <ol class="tr-steps">${f.steps.map((s, i) => i !== at && !tried.includes(s) ? '' : `<li class="${i === at ? 'now' : 'was'}" ${i === at ? 'aria-current="step"' : ''}>
      <span class="tr-n">${i === at ? `Step ${i + 1} of ${f.steps.length}` : '\u2713 Done'}</span><span class="tr-s">${esc(s)}</span>${i !== at ? '' : `<div class="tr-b">${f.stop || i < f.do
        ? `<button type="button" class="btn primary" data-tr="next" ${must ? '' : 'data-first'}>Done</button>`
        : `<button type="button" class="btn primary" data-tr="fixed">That fixed it</button><button type="button" class="btn" data-tr="next">Didn't help</button>`}</div>`}</li>`).join('')}</ol>
    <div class="tr-stop"><b>Stop and get your Encoding Lead when:</b> ${esc(f.lead)}</div>`;
}
const trAside = () => `<label class="f">Labels set aside (optional)<input class="i" id="tr-damaged" type="number" min="0" step="1" inputmode="numeric" value="${esc(TR.damaged)}"></label>`;
function trLeadHtml() {
  return `<div class="tr-stop"><b>Get your Encoding Lead now.</b> Until they come:<ul><li>Don't send the job again.</li><li>Leave the print queue as it is.</li>
      <li>Set aside and count every label you're not sure about.</li></ul></div>
    <p class="tr-p">${TR.p && TR.p.checks.length ? 'What you checked is saved for them. ' : ''}Roll ${TR.n} is marked as stopped, and can't go on until someone says what fixed it and who approved it.</p>${trAside()}`;
}
function trEndHtml() {
  const lead = TR.p.result === 'lead';
  return `<p class="tr-p"><b>${esc(TR.p.what)}</b>${TR.p.message ? `: ${esc(TR.p.message)}` : ''}</p>
    <div class="tr-safe"><b>Before you print more:</b><ul><li>Check a new first label: print, barcode and RFID.</li><li>Account for every label and serial since the last good one.</li>
      <li>Get your Encoding Lead's approval.</li></ul></div>
    <label class="f">What fixed it?<input class="i" id="tr-fix" maxlength="300" autocomplete="off" value="${esc(TR.fix)}" data-first></label>${trAside()}
    <label class="f">Encoding Lead who approved${lead ? '' : ' (if you have it)'}<input class="i" id="tr-approved" maxlength="40" list="tr-names" autocomplete="off" value="${esc(TR.approved_by)}"></label>
    <datalist id="tr-names">${ENCODERS.map(x => `<option value="${esc(x)}">`).join('')}</datalist>
    ${lead ? '' : '<div class="tr-stop"><b>Not sure which serials were used?</b> Don\'t guess. <button type="button" class="btn sm" data-tr="lead">Get my lead</button></div>'}`;
}
function trDraw() {
  const t = TR, s = t.screen, at = [t.j.customer, t.j.job_ticket || t.j.job_number, (rollByNo(t.n) || {}).printer].filter(Boolean).join(' \u00b7 ');
  $('#tr-title').textContent = s === 'pick' ? `What's wrong on roll ${t.n}?` : s === 'steps' ? t.fault.title : s === 'lead' ? `Stop roll ${t.n}` : `Before roll ${t.n} goes on`;
  $('#tr-sub').textContent = s === 'pick' ? at : `Roll ${t.n} \u00b7 ${at}`;
  $('#tr-body').innerHTML = {pick: trPickHtml, steps: trStepsHtml, lead: trLeadHtml, end: trEndHtml}[s]();
  $('#tr-msg').textContent = t.bad;
  $('#tr-foot').innerHTML = (s === 'steps' ? '<button class="btn" data-tr="again">Pick something else</button>' : '')
    + `<button class="btn" data-tr="close">${s === 'pick' || t.finish ? 'Go back' : 'Close'}</button>`
    + (s === 'lead' && t.p && !t.fault.stop ? '<button class="btn" data-tr="end">It\'s fixed now</button>' : '')
    + (s === 'steps' ? '<button class="btn danger" data-tr="lead">Get my lead</button>' : s === 'lead' ? `<button class="btn danger" data-tr="stop">Stop roll ${t.n}</button>`
      : s === 'end' ? `<button class="btn primary" data-tr="save">${t.finish ? t.done ? 'Save and complete' : 'Save and go on' : 'Save'}</button>` : '');
}
/* Send one step to the server. False when it was refused; the reason shows in the window. */
async function trSend(what, more = {}) {
  const t = TR; if (!t || t.busy) return false;
  t.busy = true; t.bad = ''; $('#tr-msg').textContent = '';
  try {
    const d = await api(`/api/jobs/${t.j.id}/rolls/${t.n}/problem`, {method: 'POST', body: {do: what, id: t.p ? t.p.id : null, fault: t.fault && t.fault.key, message: t.message, operator: t.who, ...more}});
    t.p = d.problems.find(p => p.id === (t.p ? t.p.id : d.problems[0].id)); t.changed = true;
    if (WORK && WORK.job.id === t.j.id) WORK.problems = d.problems;
    return TR === t;                                              // false: closed while it was saving. It is saved.
  } catch (e) { t.bad = e.message; if (TR === t) $('#tr-msg').textContent = e.message; return false; }
  finally { t.busy = false; }
}
async function trAct(what, key) {
  const t = TR; if (!t || t.busy) return;
  if (what === 'close') return troubleClose();
  if (what === 'pick') { t.fault = trFault(key); return trGo(t.p && trNext(t.fault, t.p.checks) < 0 ? 'lead' : 'steps'); }
  if (what === 'again') return trGo('pick');
  if (what === 'lead') return trGo('lead');
  if (what === 'end') { t.fix = t.fix || trGuess(t.p); return trGo('end'); }
  if (what === 'next' || what === 'fixed') {
    if (!await trSend('check', {step: trNext(t.fault, t.p ? t.p.checks : [])})) return;
    if (what === 'fixed') { t.fix = trGuess(t.p); return trGo('end'); }
    return trGo(trNext(t.fault, t.p.checks) < 0 ? 'lead' : 'steps');
  }
  if (what === 'stop') {
    if (!await trSend('lead', {damaged: t.damaged})) return;
    toast(`Roll ${t.n} is stopped. Get your Encoding Lead.`);
    if (t.finish) { t.finish(null); t.finish = null; }
    troubleClose(); await loadPrinters(); loadFloor(true); return;
  }
  if (what === 'save') {
    const a = {id: t.p.id, fix: t.fix, damaged: t.damaged, approved_by: t.approved_by}, need = trEndNeeds(t.p, a);
    if (need) { t.bad = need; $('#tr-msg').textContent = need; $(t.fix.trim() ? '#tr-approved' : '#tr-fix').focus(); return; }
    if (t.finish) return troubleClose(a);
    if (await trSend('fixed', a)) { toast(`Problem on roll ${t.n} saved as fixed`); troubleClose(); }
  }
}
$('#ov-trouble').addEventListener('click', e => { const b = e.target.closest('[data-tr]'); if (b) trAct(b.dataset.tr, b.dataset.k); });
$('#ov-trouble').addEventListener('input', e => {
  const k = {'tr-message': 'message', 'tr-damaged': 'damaged', 'tr-fix': 'fix', 'tr-approved': 'approved_by'}[e.target.id]; if (k && TR) TR[k] = e.target.value;
});

/* ── On the job: a line at the top for each roll waiting for the lead, the button on a roll, and what happened in its details. ── */
function trWaitingHtml() {
  const ps = (WORK.problems || []).filter(p => p.result === 'lead'); if (!ps.length) return '';
  return `<div class="tr-wait"><b>Waiting for the Encoding Lead</b>${ps.map(p => `<p>Roll ${p.roll_number}${p.printer ? ` on ${esc(p.printer)}` : ''}: ${esc(p.what)}${p.message ? `, ${esc(p.message)}` : ''}
    <span class="tr-by">${esc(p.lead_by || '')} ${esc(p.lead_at.slice(11, 16))}</span></p>`).join('')}</div>`;
}
function trRowBtn(n) {
  const p = trOpenOn(WORK.problems, n), say = p ? p.result === 'lead' ? `Roll ${n} is waiting for the Encoding Lead` : `Roll ${n} has a printer problem open` : `Something's wrong on roll ${n}`;
  return `<button class="rr-act half trouble ${p ? 'on' : ''}" data-act="trouble" onclick="troubleOpen(${n})" aria-label="${say}" title="${say}"><span class="w">Problem</span><span class="s" aria-hidden="true">!</span></button>`;
}
function trPanelHtml(r) {
  const n = r.roll_number, ps = (WORK.problems || []).filter(p => p.roll_number === n), open = trOpenOn(ps, n), log = typeof logProblem === 'function';
  const btn = open ? `<button class="btn sm" onclick="troubleOpen(${n})">${open.result === 'lead' ? 'Say what fixed it' : 'Go on with the checks'}</button>`
    : RSTATE(r) === 'running' ? `<button class="btn sm" onclick="troubleOpen(${n})">Something's wrong at the printer</button>` : '';
  const at = s => esc((s || '').slice(5, 16).replace('-', '/'));
  return ps.length || btn ? `<div class="tr-panel">${ps.map(p => `<div class="tr-p1"><b>${esc(p.what)}</b> <span class="tr-by">${at(p.created_at)} ${esc(p.created_by || '')}</span>
      ${p.message ? `<div>Said: ${esc(p.message)}</div>` : ''}${p.checks.length ? `<div>Tried: ${esc(p.checks.join(' '))}</div>` : ''}
      <div>${p.result === 'fixed' ? `Fixed: ${esc(p.fix)}${p.approved_by ? ` Approved by ${esc(p.approved_by)}.` : ''}` : p.result === 'lead' ? 'Waiting for the Encoding Lead.' : 'Still open.'}${p.set_aside ? ` ${fmt(p.set_aside)} labels set aside.` : ''}</div>
      ${log && p.result !== 'open' ? `<button class="rp-link" onclick="trLog(${p.id})">Log as a quality problem</button>` : ''}</div>`).join('')}${btn}</div>` : '';
}
function trLog(id) { const p = WORK.problems.find(x => x.id === id); if (p) logProblem(trForLog(p)); }
