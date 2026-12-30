/* The quality problem log: the window that logs or opens one, the list in Tools, and "Went wrong before" in New job,
   job details and Roll tracking. The window is in templates/_quality.html, the server side in jobmanager/quality.py. */

/* quality-logic:start */
/* "4-6, 9" as [[4, 6], [9, 9]], or null while it can't be read. The server has the last word (quality.tidy_rolls). */
function qpSpans(text) {
  const out = [];
  for (const part of String(text).toLowerCase().replace(/\brolls?\b/g, ' ').split(/[,;&]|\band\b/)) {
    if (!part.trim()) continue;
    const m = /^\s*(\d{1,6})\s*(?:(?:-|–|to)\s*(\d{1,6})\s*)?$/.exec(part);
    if (!m || +m[1] < 1 || +(m[2] || m[1]) < +m[1]) return null;
    out.push([+m[1], +(m[2] || m[1])]);
  }
  return out;
}
/* The serials on those rolls, one range for rolls that follow on. Rolls without serials give their EPCs. */
function qpSerials(text, rolls) {
  const spans = qpSpans(text); if (!spans) return '';
  const out = [];
  rolls.filter(r => spans.some(([a, b]) => r.roll_number >= a && r.roll_number <= b)).forEach(r => {
    const epc = r.serial_start == null, a = epc ? r.epc_start : r.serial_start, b = epc ? r.epc_end : r.serial_end, last = out[out.length - 1];
    if (a == null || a === '') return;
    if (last && !epc && last.b === a - 1) last.b = b; else out.push({a, b});
  });
  const s = out.map(x => x.a === x.b ? `${x.a}` : `${x.a} to ${x.b}`).join(', ');
  return s.length > 300 ? '' : s;
}
const QP_WORD = {open: 'Open', fixed: 'Fixed', removed: 'Removed'};
/* Who has it next, in words. */
function qpWho(p, today) {
  if (p.status !== 'open') return p.status === 'fixed' ? `Fixed by ${p.fixed_by || 'someone'}` : '';
  if (!p.owner) return 'Nobody is following up';
  if (!p.follow_up_by) return `${p.owner} is following up`;
  return `${p.owner} to follow up by ${+p.follow_up_by.slice(5, 7)}/${+p.follow_up_by.slice(8, 10)}` + (p.follow_up_by < today ? ', late' : '');
}
/* quality-logic:end */

const qpDay = ts => `${+ts.slice(5, 7)}/${+ts.slice(8, 10)}/${ts.slice(2, 4)}`;
const qpPhotoUrl = id => `/problems/photo/${id}`;
const qpPill = s => `<span class="pill qp-${s}">${QP_WORD[s]}</span>`;
/* onJob: the row stands on its own job, so the job isn't named again. */
function qpRow(p, onJob) {
  const about = [onJob ? '' : `${p.ticket || p.job_number || ''} ${p.customer}`.trim(), p.rolls ? `roll${/[-,]/.test(p.rolls) ? 's' : ''} ${p.rolls}` : '', qpDay(p.created_at), qpWho(p, localIso())];
  return `<button type="button" class="qp-row" onclick="qpOpen(${p.id})">${qpPill(p.status)}<span class="grow">${esc(p.what)}<small>${esc(about.filter(Boolean).join(' · '))}</small></span>
    ${p.photos.length ? `<img src="${qpPhotoUrl(p.photos[0])}" alt="" loading="lazy">` : ''}</button>`;
}
/* The box that says what went wrong before. What to check comes first: that is the part to act on. */
function qpEarlierHtml(d) {
  if (!d || !d.problems.length) return '';
  const more = d.total - d.problems.length;
  return `<div class="qp-last"><b>Went wrong before</b>${d.problems.map(p => `<button type="button" onclick="qpOpen(${p.id})">${p.next_time ? `<span class="n">${esc(p.next_time)}</span>` : ''}<span class="w">${esc(p.what)}</span>
    <small>${esc([p.why, p.ticket ? `ticket ${p.ticket}` : '', qpDay(p.created_at), p.status === 'open' ? 'Not fixed yet' : 'Fixed'].filter(Boolean).join(' · '))}</small></button>`).join('')}${
    more > 0 ? `<small>And ${more} more. Look in Tools, Quality problems.</small>` : ''}</div>`;
}
/* On a job that still has work to do. */
const qpJobEarlier = (job, problems) => job.archived_at || ['Complete', 'Cancelled'].includes(job.status) ? '' : qpEarlierHtml(problems && problems.earlier);
function qpJobHtml(problems) {
  return `${problems.here.map(p => qpRow(p, true)).join('')}<button type="button" class="btn sm" style="margin-top:8px" onclick="logProblem({job_id: CURRENT.job.id})">Log a quality problem</button>`;
}

/* ── New job ── */
let QP_NREQ = 0;
const njEarlier = debounce(async () => {
  const req = ++QP_NREQ, v = {customer: N('customer').value.trim(), upc: N('upc').value.trim(), part: N('part').value.trim()};
  let html = '';
  if (v.customer || v.upc || v.part) {           // a failed look-up says so: an empty box would read as "nothing went wrong before"
    try { html = qpEarlierHtml(await api('/api/problems/earlier?' + new URLSearchParams(v))); } catch (_) { html = '<div class="fieldmsg bad">Couldn\'t look up earlier quality problems.</div>'; }
  }
  if (req === QP_NREQ) $('#n-earlier').innerHTML = html;
}, 300);
['customer', 'upc', 'part'].forEach(k => ['input', 'change'].forEach(ev => N(k).addEventListener(ev, njEarlier)));

/* ── The window ── */
const QP_FIELDS = ['what', 'rolls', 'serials', 'cause', 'fix', 'next_time', 'owner', 'follow_up_by'];
let QP = null;      // the problem in the window: {id, rev, status, job, rolls, photos, fresh: [{blob, url}], auto}
const qpF = k => $('#qp-' + k);
function qpFill(p, job, rolls) {
  if (QP) QP.fresh.forEach(f => URL.revokeObjectURL(f.url));
  QP = {id: p.id || null, rev: p.rev || null, status: p.status || 'open', ref: p.ref || null, job, rolls: rolls || [], photos: p.photos || [], fresh: [], auto: ''};
  QP_FIELDS.forEach(k => { qpF(k).value = p[k] || ''; });
  ['job', 'customer', 'upc', 'item_code'].forEach(k => { qpF(k).value = ''; });
  qpF('jobmsg').textContent = ''; qpF('msg').textContent = ''; $('#qp-nojob').open = false; qpF('name').value = operator();
  qpF('title').textContent = p.id ? 'Quality problem' : 'Log a quality problem';
  qpF('state').hidden = !p.id; qpF('state').className = `pill qp-${QP.status}`; qpF('state').textContent = QP_WORD[QP.status];
  qpF('remove').hidden = !p.id || QP.status === 'removed'; qpF('turn').hidden = !p.id;
  qpF('turn').textContent = {open: 'Save and mark fixed', fixed: 'Open again', removed: 'Put back'}[QP.status];
  qpF('hist').textContent = p.id ? `Logged by ${p.created_by || 'someone'} ${qpDay(p.created_at)}.` + (p.updated_at !== p.created_at ? ` Last changed by ${p.updated_by || 'someone'} ${qpDay(p.updated_at)}.` : '')
    + (p.fixed_at ? ` Marked fixed by ${p.fixed_by || 'someone'} ${qpDay(p.fixed_at)}.` : '') : '';
  qpAbout(p); qpDrawPhotos(); qpFillSerials(); openOv('ov-qp'); $('#ov-qp .m-body').scrollTop = 0;
}
function qpAbout(p) {
  const j = QP.job;
  qpF('find').hidden = !!(j || p.id);
  qpF('about').innerHTML = j ? `<b class="data">${esc(j.job_ticket || j.job_number)}</b> ${esc(j.customer)}<br><small>${esc([j.title, j.job_number, j.part_number].filter(Boolean).join(' · '))}</small>${p.id ? '' : ' <button type="button" class="btn sm quiet" onclick="qpOtherJob()">Other job</button>'}`
    : p.id ? `<b class="data">${esc(p.ticket || '')}</b> ${esc(p.customer)}<br><small>${esc([p.title, p.job_number ? p.job_number + ' (deleted)' : 'Job not in Job Manager', p.upc, p.item_code].filter(Boolean).join(' · '))}</small>` : '';
}
/* Log a problem. What is known already fills the window: {job_id, rolls, what, cause, fix, ref}. Nothing is saved until Save.
   Other screens call this too; ref is their own id for where it came from. */
async function logProblem(from = {}) {
  let d = {};
  if (from.job_id) { try { d = await api('/api/problems/job?job_id=' + from.job_id); } catch (e) { return toast(e.message, true); } }
  qpFill({...from, id: null}, d.job || null, d.rolls);
  setTimeout(() => qpF(d.job ? (from.what ? 'cause' : 'what') : 'job').focus(), 30);
}
async function qpOpen(id) {
  let p, d = {};
  try { p = (await api('/api/problems/' + id)).problem; if (p.job_id) d = await api('/api/problems/job?job_id=' + p.job_id); } catch (e) { return toast(e.message, true); }
  qpFill(p, d.job || null, d.rolls);
}
function qpOtherJob() { QP.job = null; QP.rolls = []; qpAbout({}); qpF('job').focus(); }
async function qpFindJob() {
  const typed = qpF('job').value.trim(), was = QP; qpF('jobmsg').textContent = ''; if (!typed) return;
  let d; try { d = await api('/api/problems/job?job=' + encodeURIComponent(typed)); } catch (e) { if (QP === was) { qpF('jobmsg').className = 'fieldmsg bad'; qpF('jobmsg').textContent = e.message; } return; }
  if (QP !== was || qpF('job').value.trim() !== typed) return;
  QP.job = d.job; QP.rolls = d.rolls; qpAbout({}); qpFillSerials();
}
/* The rolls say which serials: filled in until someone types their own. */
function qpFillSerials() {
  const el = qpF('serials'); if (el.value && el.value !== QP.auto) return;
  QP.auto = qpSerials(qpF('rolls').value, QP.rolls); el.value = QP.auto;
}

/* ── Photos ── */
function qpDrawPhotos() {
  const ph = (src, n, rm) => `<span class="qp-ph"><a href="${src}" target="_blank" rel="noopener"><img src="${src}" alt="Photo ${n}"></a><button type="button" onclick="${rm}" aria-label="Remove photo ${n}" title="Remove photo">✕</button></span>`;
  qpF('photos').innerHTML = QP.photos.map((id, i) => ph(qpPhotoUrl(id), i + 1, `qpPhotoGone(${id})`)).join('')
    + QP.fresh.map((f, i) => ph(f.url, QP.photos.length + i + 1, `qpPhotoDrop(${i})`)).join('')
    + '<label class="btn sm">Add photos<input type="file" accept="image/*" multiple hidden onchange="qpPhotoAdd(this)"></label>';
}
/* Phone photos are several MB. 1600 pixels still shows a barcode, and keeps every backup small. */
async function qpShrink(file) {
  let bmp; try { bmp = await createImageBitmap(file, {imageOrientation: 'from-image'}); } catch (_) { throw new Error(`${file.name} can't be read as a photo. Use a JPG or PNG.`); }
  const k = Math.min(1, 1600 / Math.max(bmp.width, bmp.height)), c = document.createElement('canvas');
  c.width = Math.max(1, Math.round(bmp.width * k)); c.height = Math.max(1, Math.round(bmp.height * k));
  const x = c.getContext('2d'); x.fillStyle = '#fff'; x.fillRect(0, 0, c.width, c.height); x.drawImage(bmp, 0, 0, c.width, c.height); bmp.close();
  return new Promise((ok, no) => c.toBlob(b => b ? ok(b) : no(new Error(`${file.name} can't be read as a photo.`)), 'image/jpeg', 0.85));
}
async function qpPhotoAdd(input) {
  const was = QP, files = [...input.files]; input.value = ''; qpF('msg').textContent = '';
  for (const f of files) {
    try { const blob = await qpShrink(f); if (QP !== was) return; QP.fresh.push({blob, url: URL.createObjectURL(blob)}); }
    catch (e) { if (QP === was) qpF('msg').textContent = e.message; }
  }
  if (QP === was) qpDrawPhotos();
}
function qpPhotoDrop(i) { URL.revokeObjectURL(QP.fresh.splice(i, 1)[0].url); qpDrawPhotos(); }
async function qpPhotoGone(id) {
  const was = QP; if (!await ask({title: 'Remove this photo?', text: "It is deleted from the record for everyone. This can't be undone.", ok: 'Remove', danger: true})) return;
  try { const r = await api('/api/problems/photos/' + id, {method: 'DELETE', body: {operator: qpF('name').value.trim()}}); if (QP === was) { QP.photos = r.problem.photos; qpDrawPhotos(); } }
  catch (e) { if (QP === was) qpF('msg').textContent = e.message; }
}

/* ── Saving ── */
async function qpSave(btn, status) {
  const q = QP, who = qpF('name').value.trim(), msg = qpF('msg'); msg.textContent = '';
  if (btn.getAttribute('aria-busy')) return;
  const stop = (text, field) => { msg.textContent = text; if (field) qpF(field).focus(); };
  if (!qpF('what').value.trim()) return stop('Say what went wrong', 'what');
  if (!qpSpans(qpF('rolls').value)) return stop('Type the rolls like 4 or 4-6, 9', 'rolls');
  if (status === 'fixed' && !qpF('cause').value.trim()) return stop('Write the cause first', 'cause');
  if (status === 'fixed' && !qpF('fix').value.trim()) return stop('Write the fix first', 'fix');
  if (!who) return stop('Enter your name', 'name');
  const body = {operator: who}; QP_FIELDS.forEach(k => { body[k] = qpF(k).value; });
  if (status) body.status = status;
  if (q.id) body.rev = q.rev;
  else {
    if (q.job) body.job_id = q.job.id; else ['job', 'customer', 'upc', 'item_code'].forEach(k => { body[k] = qpF(k).value.trim(); });
    if (!q.job && !body.job && !body.customer) return stop('Enter the ticket, or the customer', 'job');
    if (q.ref) body.ref = q.ref;
  }
  const saved = working(btn);
  try {
    let p = (await api('/api/problems' + (q.id ? '/' + q.id : ''), {method: q.id ? 'PATCH' : 'POST', body})).problem;
    localStorage.setItem('jm_operator', who);
    q.id = p.id; q.rev = p.rev;                    // saved: if a photo fails now, Save again must not log it twice
    while (q.fresh.length) {
      const fd = new FormData(); fd.append('file', q.fresh[0].blob, 'photo.jpg'); fd.append('operator', who);
      try { p = (await api(`/api/problems/${q.id}/photos`, {method: 'POST', body: fd})).problem; }
      catch (e) { throw new Error(`The problem is saved, but not every photo. ${e.message} Press Save to try the photos again.`); }
      URL.revokeObjectURL(q.fresh.shift().url); q.photos = p.photos;
    }
    if (QP === q) closeOv('ov-qp');
    toast(status === 'fixed' ? 'Marked fixed' : status === 'open' ? 'Open again' : 'Quality problem saved');
  } catch (e) { if (QP === q) { msg.textContent = e.message; qpDrawPhotos(); } else toast(e.message, true); }
  finally { saved(); }
  if (q.id) qpRefresh();
}
async function qpRemove() {
  const q = QP; if (!await ask({title: 'Remove this from the log?', text: 'Use this for one logged by mistake. It stops showing on jobs. You can put it back from Tools, Quality problems, Removed.', ok: 'Remove', danger: true})) return;
  try { await api('/api/problems/' + q.id, {method: 'PATCH', body: {rev: q.rev, status: 'removed', operator: qpF('name').value.trim()}}); closeOv('ov-qp'); toast('Removed from the log'); qpRefresh(); }
  catch (e) { qpF('msg').textContent = e.message; }
}
function qpRefresh() {
  if ($('#v-tools').classList.contains('on')) qpLoad();
  if (CURRENT && jobOpen()) openJob(CURRENT.job.id, true);
  if ($('#v-rolls').classList.contains('on') && WORK) openWork(WORK.job.id);
  if ($('#v-jobs').classList.contains('on')) loadFeed();
  if ($('#ov-new').classList.contains('on')) njEarlier();
  loadAttention();
}

/* ── The list in Tools ── */
let QP_LREQ = 0;
async function qpLoad() {
  const req = ++QP_LREQ, status = $('#ql-status').value, q = $('#ql-q').value.trim();
  let d; try { d = await api('/api/problems?' + new URLSearchParams({status, q})); } catch (e) { if (req === QP_LREQ) $('#ql-list').innerHTML = `<div class="fieldmsg bad">${esc(e.message)}</div>`; return; }
  if (req !== QP_LREQ) return;
  [...$('#ql-status').options].forEach(o => { const n = o.value === 'all' ? d.counts.open + d.counts.fixed : d.counts[o.value]; o.textContent = `${o.dataset.w} (${n})`; });
  $('#ql-list').innerHTML = d.problems.map(p => qpRow(p)).join('') || `<div class="empty">${q ? 'No quality problems match.' : status === 'open' ? 'No open quality problems.' : 'None here.'}</div>`;
}
const qpSearch = debounce(() => qpLoad(), 250);
