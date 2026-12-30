/* The RFID calibration that worked last time: a box above the rolls in Roll tracking, and the window that records one.
   Loaded after the page's own script and uses its helpers ($, api, esc, toast, ask). The server picks what to show
   (jobmanager/calibrations.py). It never starts or stops a roll. */
/* calibration-logic:start */
/* Which printers to show first: the ones this job is on or has picked, with "nothing yet" for those without a record.
   With none picked, everything known shows. {mine: [{printer, passed, failed}], others: [...]} */
function calSplit(known, using) {
  const low = s => s.toLowerCase(), mine = [];
  using.forEach(name => { if (!mine.some(m => low(m.printer) === low(name))) mine.push(known.find(k => low(k.printer) === low(name)) || {printer: name, passed: null, failed: null}); });
  const others = known.filter(k => !mine.some(m => low(m.printer) === low(k.printer)));
  return mine.length ? {mine, others} : {mine: others, others: []};
}
/* The settings as label and value pairs. Only what was filled in. */
function calFacts(c) {
  return [['Antenna', c.antenna], ['Slide', c.slide], ['Tag position', c.position], ['Saved as', c.settings]].filter(x => x[1]);
}
/* calibration-logic:end */
const calWhen = ts => new Date(ts.replace(' ', 'T')).toLocaleDateString('en-US', {month: 'short', day: 'numeric', year: 'numeric'});
const calBy = c => [calWhen(c.made_at), c.made_by, c.ticket && 'ticket ' + c.ticket].filter(Boolean).join(', ');
/* The printers this job uses now: one just picked for a roll first, because that is the one being set up, then the running ones. */
function calUsing() {
  const of = (st, name) => WORK.rolls.filter(r => RSTATE(r) === st).map(name);
  return [...of('pending', r => pickOf(rowKey(r.roll_number)).printer), ...of('running', r => r.printer)].filter(Boolean);
}
function calLine(p) {
  const c = p.passed, f = p.failed;
  const gone = x => `<button class="cal-x" onclick="calRemove(${x.id})" aria-label="Remove the calibration of ${esc(calWhen(x.made_at))} on ${esc(p.printer)}">Remove</button>`;
  return `<li><b>${esc(p.printer)}</b><div>${c
    ? `<div class="cal-facts">${calFacts(c).map(([k, v]) => `<span>${k} <b class="data">${esc(v)}</b></span>`).join('')}<small>Passed ${esc(calBy(c))} ${gone(c)}</small></div>${c.note ? `<p>${esc(c.note)}</p>` : ''}${c.other_size ? `<p class="cal-warn">That was on another label size${c.label_size ? ` (${esc(c.label_size)})` : ''}, so the tag position may differ.</p>` : ''}`
    : f ? '' : '<span class="calib-none">Nothing saved yet for this inlay.</span>'}${f
    ? `<p class="cal-warn">Did not pass ${esc(calBy(f))}${calFacts(f).length ? `: ${esc(calFacts(f).map(x => x.join(' ').toLowerCase()).join(', '))}` : ''}.${f.note ? ' ' + esc(f.note) : ''} ${gone(f)}</p>` : ''}</div></li>`;
}
function calInner() {
  const v = WORK.calibrations, {mine, others} = calSplit(v.printers, calUsing());
  return `<div class="cal-h"><b>RFID calibration for ${esc(v.inlay)}</b><a class="help-q" href="#help/guide/calibration" title="Help for this box" aria-label="Help for this box">?</a>
      ${v.printers.some(p => p.passed) ? '<span class="cal-foot">Start from these settings, then run the calibration as usual.</span>' : ''}
      <button class="btn sm" onclick="calOpen()">Record calibration</button></div>
    ${mine.length ? `<ul>${mine.map(calLine).join('')}</ul>` : '<p class="calib-none">Nothing saved yet. Record it when one passes, and the next job with this inlay shows it.</p>'}
    ${others.length ? `<details><summary>Other printers (${others.length})</summary><ul>${others.map(calLine).join('')}</ul></details>` : ''}`;
}
const calBox = () => WORK.calibrations && WORK.rolls.length ? `<section class="cal" aria-label="RFID calibration">${calInner()}</section>` : '';
/* A printer was picked on a roll: show that printer's line without drawing the rolls again. */
function calRefresh() {
  const el = document.querySelector('#work .cal'); if (!el || !WORK || !WORK.calibrations) return;
  const open = !!el.querySelector('details[open]');
  el.innerHTML = calInner(); const d = el.querySelector('details'); if (d) d.open = open;
}

/* ── The window ── */
let CALIB = null;
const calLast = () => { const p = WORK && WORK.calibrations.printers.find(x => x.printer.toLowerCase() === $('#cal-printer').value.toLowerCase()); return p && p.passed; };
function calOpen() {
  const j = WORK.job, using = calUsing();
  CALIB = {job: j.id};
  $('#cal-sub').textContent = [WORK.calibrations.inlay, j.label_size, j.customer, j.job_ticket || j.job_number].filter(Boolean).join(' \u00b7 ');
  $('#cal-printer').innerHTML = '<option value="">Pick a printer</option>' + PRINTERS.printers.map(p => `<option>${esc(p)}</option>`).join('');
  $('#cal-printer').value = PRINTERS.printers.find(p => using.length && p.toLowerCase() === using[0].toLowerCase()) || '';
  ['slide', 'position', 'settings', 'note'].forEach(k => { $('#cal-' + k).value = ''; });
  $('#cal-antenna').value = ''; $('#cal-name').value = operator(); $('#cal-msg').textContent = '';
  document.querySelectorAll('#ov-cal [name=cal-result]').forEach(x => { x.checked = false; });
  calSame(); openOv('ov-cal'); $('#cal-printer').focus();
}
function calSame() { $('#cal-same').hidden = !calLast(); }
function calFill() {
  const c = calLast(); if (!c) return;
  $('#cal-antenna').value = c.antenna || ''; ['slide', 'position', 'settings'].forEach(k => { $('#cal-' + k).value = c[k] || ''; });
}
async function calibSave() {
  const btn = $('#cal-save'), r = document.querySelector('#ov-cal [name=cal-result]:checked'), who = $('#cal-name').value.trim(), id = CALIB.job;
  if (btn.disabled) return;
  $('#cal-msg').textContent = ''; btn.disabled = true;
  try {
    const body = {job_id: id, result: r ? r.value : '', operator: who};
    ['printer', 'antenna', 'slide', 'position', 'settings', 'note'].forEach(k => { body[k] = $('#cal-' + k).value.trim(); });
    await api('/api/calibrations', {method: 'POST', body});
    rememberSigner(who); closeOv('ov-cal'); toast('Calibration saved');
    if (WORK && WORK.job.id === id) await openWork(id, true);
  } catch (e) { $('#cal-msg').textContent = e.message; }
  finally { btn.disabled = false; }
}
async function calRemove(id) {
  const job = WORK.job.id;
  if (!await ask({title: 'Remove this calibration?', text: 'Do this only if it was recorded by mistake. The one before it shows again.', ok: 'Remove', danger: true})) return;
  const who = await askName('Who is removing it?'); if (!who) return;
  try { await api(`/api/calibrations/${id}/remove`, {method: 'POST', body: {operator: who}}); toast('Calibration removed'); }
  catch (e) { toast(e.message, true); }
  if (WORK && WORK.job.id === job) await openWork(job, true);
}
$('#cal-printer').onchange = calSame; $('#cal-same').onclick = calFill; $('#cal-save').onclick = calibSave; $('#cal-cancel').onclick = () => closeOv('ov-cal');
