/* The closeout report (jobmanager/closeout.py): its line in the job pane and its window. Copying keeps a copy with the job. */
let CO = null;                    // the open window: {id, d: the server's answer, at: which text is shown ('now' or a kept copy's id)}
const CO_TYPED = {};              // per job, what was typed but not copied yet, and the text it was typed over
/* closeout-logic:start (tests/closeout_test.js) */
function closeoutWords(c) {
  if (!c.complete) return {tone: '', text: 'The job was reopened. Its earlier report is kept here.', btn: 'Look at it'};
  if (!c.saved_at) return {tone: '', text: `Written and ready to read. Copy it into an email to ${c.sent_to}.`, btn: 'Open report'};
  if (c.changed) return {tone: 'wait', text: `The job changed after the report was copied. ${c.sent_to} may need a new one.`, btn: 'Open report'};
  return {tone: 'ok', text: `Copied for ${c.sent_to}. The copy is kept here.`, btn: 'Open report'};
}
/* What the window starts with: what was typed here, else the last copy while it still fits the job, else the app's own text. */
function closeoutStart(d, typed) {
  if (typed && typed.over === d.draft) return typed.text;
  const last = d.copies[0];
  return last && last.draft === d.draft ? last.body : d.draft;
}
/* closeout-logic:end */
function closeoutHtml(c, id) {
  if (!c) return '';
  const w = closeoutWords(c);
  return `<section class="d-sec"><h3 class="pp-h">Closeout report</h3><div class="pj"><p class="${w.tone}">${esc(w.text)}</p>${c.saved_at ? `<p class="sub">Last copied ${esc(c.saved_at.slice(0, 16))}${c.saved_by ? ' by ' + esc(c.saved_by) : ''}</p>` : ''}
    <div class="acts"><button type="button" class="btn sm" onclick="openCloseout(${+id})">${w.btn}</button></div></div></section>`;
}
async function openCloseout(id) {
  let d; try { d = await api(`/api/jobs/${id}/closeout`); } catch (e) { return toast(e.message, true); }
  CO = {id, d, at: d.complete ? 'now' : d.copies[0].id};
  $('#co-title').textContent = `Closeout report, ticket ${d.ticket}`;
  $('#co-when').innerHTML = (d.complete ? '<option value="now">The report now</option>' : '')
    + d.copies.map(c => `<option value="${c.id}">Copied ${esc(c.saved_at.slice(0, 16))}${c.saved_by ? ' by ' + esc(c.saved_by) : ''}</option>`).join('');
  $('#co-when-row').hidden = !d.copies.length;
  closeoutDraw(); openOv('ov-closeout');
  $('#co-text').focus({preventScroll: true}); $('#co-text').setSelectionRange(0, 0); $('#co-text').scrollTop = 0;
}
function closeoutDraw() {
  const {d, at} = CO, now = at === 'now', last = d.copies[0], old = d.copies.find(c => c.id === at);
  $('#co-when').value = at;
  $('#co-text').value = now ? closeoutStart(d, CO_TYPED[CO.id]) : old.body;
  $('#co-text').rows = Math.max(12, Math.min(30, $('#co-text').value.split('\n').length + 1));   // the notes at the end are in sight
  $('#co-text').readOnly = !now;
  $('#co-help').textContent = !d.complete ? 'This job is not complete, so there is no new report yet.'
    : !now ? 'This is the text as it was copied. It can\'t be changed.'
    : last && last.draft !== d.draft ? 'The job changed after the last copy, so this is written again. What was typed into that copy is under Show.'
    : `Read it and fix anything. Then copy it and paste it into an email to ${d.sent_to}.`;
  $('#co-again').hidden = !now; $('#co-msg').textContent = '';
  closeoutFill();
}
function closeoutFill() {
  const text = $('#co-text').value, now = CO.at === 'now';
  if (now) CO_TYPED[CO.id] = {text, over: CO.d.draft};
  $('#co-none-row').hidden = !now || !text.includes(CO.d.fill);
  if (!text.includes(CO.d.fill)) $('#co-msg').textContent = '';
}
function closeoutShow(v) { CO.at = v === 'now' ? 'now' : +v; closeoutDraw(); }
function closeoutNone() { const t = $('#co-text'); t.value = t.value.replace(CO.d.fill, 'None'); closeoutFill(); $('#co-copy').focus(); }
async function closeoutAgain() {
  if ($('#co-text').value !== CO.d.draft && !await ask({title: 'Write the report again?', text: 'What was typed here is replaced with what the job says now. Kept copies stay.', ok: 'Write again'})) return;
  $('#co-text').value = CO.d.draft; closeoutFill();
}
async function closeoutCopy() {
  const t = $('#co-text'), {id, d, at} = CO, body = t.value, gap = body.indexOf(d.fill);
  if (at === 'now' && gap >= 0) {                        // select what is missing, so typing replaces it
    $('#co-msg').textContent = 'Type the replacement labels, or None.'; t.focus(); t.setSelectionRange(gap, gap + d.fill.length); return;
  }
  if (!body.trim()) { $('#co-msg').textContent = 'The report is empty.'; return; }
  $('#co-copy').disabled = true;
  try {
    if (!await copyAndSay(body, 'Report copied. Paste it into the email.', 'text') || at !== 'now') return;
    try { await api(`/api/jobs/${id}/closeout`, {method: 'POST', body: {body, draft: d.draft}}); }
    catch (e) { $('#co-msg').textContent = `Copied, but no copy was kept with the job: ${e.message}`; return; }
    delete CO_TYPED[id];
    if (CO && CO.id === id) closeOv('ov-closeout');
    if (jobOpen() && CURRENT && CURRENT.job.id === id) openJob(id, true);
  } finally { $('#co-copy').disabled = false; }
}
