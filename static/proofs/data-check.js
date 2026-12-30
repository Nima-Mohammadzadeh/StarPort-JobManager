/* data-check.js: the job's data file held against its approved proof (jobmanager/proof_data.py works it out).
   Job details and Roll tracking show a band when they differ, the Proof section a line, and starting asks first.
   The first part doesn't touch the page and is tested by tests/data_check_test.js. */
(function (root, make) {
  const logic = make();
  if (typeof module === 'object' && module.exports) module.exports = logic; else root.DataCheckLogic = logic;
})(typeof self !== 'undefined' ? self : this, function () {
  'use strict';
  const esc = s => String(s ?? '').replace(/[&<>"']/g, c => ({'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'}[c]));
  /* Across the top of the job, only while someone still has to look. */
  function band(c, id) {
    if (!c || !c.asks) return '';
    return `<div class="hold-band proof-band" role="status"><div><b>${esc(c.title)}</b>${esc(c.text)}.</div>
      <button type="button" class="btn sm" onclick="dataCheckOpen(${+id})">${c.state === 'different' ? 'See the difference' : 'Look'}</button></div>`;
  }
  /* In the Proof section. */
  function line(c, id) {
    if (!c) return '';
    const tone = {same: 'ok', different: 'bad', unread: 'wait'}[c.state] || 'sub';
    const ok = c.ok ? ` ${c.ok.by} said the data is right.` : '';
    return `<p class="${tone}">${esc(c.title)}${c.state === 'same' ? `, ${esc(c.text)}` : `. ${esc(c.text)}`}.${esc(ok)}</p>${c.lines.length ? `<div class="acts"><button type="button" class="btn sm" onclick="dataCheckOpen(${+id})">Data and proof side by side</button></div>` : ''}`;
  }
  const MARK = l => l.same === true ? ['Same', 'ok'] : l.same === false ? ['Different', 'bad'] : ['Not compared', 'na'];
  function table(c) {
    if (!c.lines.length) return `<p style="margin:0">${esc(c.text)}.</p>`;
    return `<table class="pd-t"><thead><tr><th scope="col"></th><th scope="col">Approved proof</th><th scope="col">Data file</th><th scope="col"></th></tr></thead><tbody>${c.lines.map(l => {
      const [word, cls] = MARK(l);
      return `<tr class="${cls}"><th scope="row">${esc(l.name)}</th><td class="data">${esc(l.proof)}</td><td class="data">${esc(l.file)}</td><td><span class="pd-m ${cls}">${word}</span></td></tr>`
        + (l.note ? `<tr class="${cls} pd-note"><td></td><td colspan="3">${esc(l.note)}</td></tr>` : '');
    }).join('')}</tbody></table>`;
  }
  return {band, line, table};
});

/* ---------------------------------------------------------------- the screen ---------------------------------------------------------------- */
const DATA_CHECKS = {};                 // the last answer for each job opened here, so a redraw doesn't flicker
let DATA_ASK = null;
/* Where the band and the line go. They fill in once the file has been read, which can take a few seconds for a big one. */
const dataCheckSlot = (id, kind) => `<div data-pd="${kind}:${+id}">${DataCheckLogic[kind](DATA_CHECKS[id], id)}</div>`;
function dataCheckDraw(id) {
  for (const kind of ['band', 'line']) document.querySelectorAll(`[data-pd="${kind}:${+id}"]`).forEach(e => {
    const h = DataCheckLogic[kind](DATA_CHECKS[id], id);
    if (e.dataset.was !== h) { e.innerHTML = h; e.dataset.was = h; }
  });
}
async function dataCheckLoad(id) {
  let r; try { r = await api(`/api/jobs/${id}/proof-data`); } catch (_) { return; }      // starting the job looks again
  DATA_CHECKS[id] = r.check; dataCheckDraw(id);
}
/* The window. start: what goes ahead once the data is said to be right, or '' when it was opened to look. Resolves to true for that. */
function dataCheckAsk(j, check, start) {
  $('#pd-title').textContent = check.title;
  $('#pd-sub').textContent = [j.job_ticket || j.job_number, j.customer, `Proof ${check.proof}`, check.files.join(', ')].filter(Boolean).join(' · ');
  $('#pd-body').innerHTML = DataCheckLogic.table(check);
  $('#pd-what').hidden = $('#pd-namebox').hidden = $('#pd-go').hidden = !check.asks;
  $('#pd-name').value = operator();
  $('#pd-msg').textContent = '';
  $('#pd-go').textContent = start || 'The data is right';
  $('#pd-back').textContent = start ? 'Go back' : 'Close';
  $('#pd-go').disabled = false;
  openOv('ov-pdata'); setTimeout(() => $('#pd-back').focus(), 30);
  return new Promise(resolve => { DATA_ASK = {id: j.id, key: check.key, resolve}; });
}
function dataCheckDone(ok) { closeOv('ov-pdata'); const a = DATA_ASK; DATA_ASK = null; if (a) a.resolve(ok); }
async function dataCheckRight() {
  const a = DATA_ASK, who = $('#pd-name').value.trim();
  if (!a) return;
  if (!who) { $('#pd-msg').textContent = 'Enter your name first'; return $('#pd-name').focus(); }
  localStorage.setItem('jm_operator', who);
  $('#pd-go').disabled = true;
  try { await api(`/api/jobs/${a.id}/proof-data`, {method: 'POST', body: {key: a.key, operator: who}}); }
  catch (e) {
    if (DATA_ASK !== a) return;
    $('#pd-go').disabled = false; $('#pd-msg').textContent = e.message;
    const now = (e.data || {}).proof_data;                       // the file changed while the window was open: show it as it is now
    if (now) { a.key = now.key; $('#pd-body').innerHTML = DataCheckLogic.table(now); }
    return;
  }
  if (DATA_ASK === a) dataCheckDone(true);
  dataCheckLoad(a.id);
}
/* A start the server refused because the data differs: show it. null when it was something else, true to try the start again. */
async function dataCheckBlocked(e, j, start) {
  const c = e.status === 409 && (e.data || {}).proof_data;
  return c ? dataCheckAsk(j, c, start) : null;
}
async function dataCheckOpen(id) {
  const j = [RB, CURRENT, WORK].map(x => x && x.job).find(x => x && x.id === id), c = DATA_CHECKS[id];
  if (j && c) await dataCheckAsk(j, c, '');
}
if (typeof document !== 'undefined') {
  document.getElementById('pd-back').onclick = () => dataCheckDone(false);
  document.getElementById('pd-go').onclick = dataCheckRight;
  document.getElementById('pd-name').addEventListener('keydown', e => { if (e.key === 'Enter') { e.preventDefault(); dataCheckRight(); } });
}
