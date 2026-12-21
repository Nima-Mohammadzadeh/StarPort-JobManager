/* Job Manager main page script. Served from /static so the browser keeps it between visits.
   help_md.js (the Help renderer, shared with the handheld Help page) loads before this file. */
/* ───────────────────────── helpers ───────────────────────── */
const $ = s => document.querySelector(s);
const esc = v => String(v ?? '').replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const fmt = n => (n === null || n === undefined || n === '') ? '—' : Number(n).toLocaleString();
/* Dates read MM/DD/YY everywhere, like the due dates on the tickets. */
const day = s => s ? s.slice(5, 7) + '/' + s.slice(8, 10) + '/' + s.slice(2, 4) : '';
const dayTime = s => s ? day(s) + ' ' + s.slice(11, 16) : '';
async function api(url, opts = {}) {
  const who = (localStorage.getItem('jm_operator') || '').replace(/[^\x20-\x7E]/g, '');
  const o = {...opts, headers: {'Content-Type': 'application/json', 'X-Operator': who, ...(opts.headers || {})}};
  if (o.body && typeof o.body !== 'string' && !(o.body instanceof FormData)) o.body = JSON.stringify(o.body);
  if (o.body instanceof FormData) delete o.headers['Content-Type'];
  let r;
  try { r = await fetch(url, o); }
  catch (_) {                                              // no network, or the app is not running
    throw new Error('No answer from the server. Check the network' + ((o.method || 'GET') === 'GET' ? ', then try again.' : ' and whether this was saved before you try again.'));
  }
  let d = {};
  try { d = await r.json(); } catch (_) {}
  if (!r.ok) { const e = new Error(d.error || `Request failed (${r.status})`); e.data = d; e.status = r.status; throw e; }
  return d;
}
/* sticky: stays until its Dismiss button is pressed (warnings that must not be missed). */
function toast(msg, bad = false, sticky = false) {
  const t = document.createElement('div'); t.className = 'toast' + (bad ? ' bad' : '') + (sticky ? ' sticky' : '');
  if (bad) t.setAttribute('role', 'alert');
  const s = document.createElement('span'); s.textContent = msg; t.appendChild(s);
  if (sticky) {
    const b = document.createElement('button'); b.type = 'button'; b.className = 'toast-x'; b.textContent = 'Dismiss';
    b.onclick = () => t.remove(); t.appendChild(b);
  } else setTimeout(() => t.remove(), bad ? 6000 : 3200);
  $('#toasts').appendChild(t);
}
function copyText(text) {
  if (navigator.clipboard && window.isSecureContext) return navigator.clipboard.writeText(text);
  const ta = document.createElement('textarea'); ta.value = text; ta.style.position = 'fixed'; ta.style.opacity = '0';
  document.body.appendChild(ta); ta.select(); document.execCommand('copy'); ta.remove(); return Promise.resolve();
}
function checkDigit(u11) { const d = [...u11].map(Number); let o = 0, e = 0; d.forEach((v, i) => i % 2 ? e += v : o += v); return (10 - ((o * 3 + e) % 10)) % 10; }
function upcProblem(u) {
  if (!u) return null;
  if (!/^\d+$/.test(u)) return 'Digits only';
  if (u.length !== 12) return `${u.length} of 12 digits`;
  const c = checkDigit(u.slice(0, 11)); if (c !== +u[11]) return `Check digit should be ${c}`;
  return null;
}
function prodQty(q, ov) { q = +q || 0; ov = +ov || 0; return ov > 0 ? Math.round(q * (1 + ov / 100)) : q; }
function dbSplit(total, per) { per = +per || 0; if (!per || per >= total) return [total]; const a = []; for (let i = 0; i * per < total; i++) a.push(Math.min(per, total - i * per)); return a; }
function debounce(fn, ms) { let t; return (...a) => { clearTimeout(t); t = setTimeout(() => fn(...a), ms); }; }
const operator = () => localStorage.getItem('jm_operator') || '';

/* ───────────────────────── state ───────────────────────── */
let META = null, JOBS = [], STATUS_FILTER = 'all', CURRENT = null, STAMP = null;

async function loadMeta() {
  META = await api('/api/meta');
  $('#dl-customers').innerHTML = META.customers.map(c => `<option value="${esc(c)}">`).join('');
  $('#dl-sizes').innerHTML = META.label_sizes.map(c => `<option value="${esc(c)}">`).join('');
  $('#dl-inlays').innerHTML = META.inlays.map(c => `<option value="${esc(c)}">`).join('');
  fillPartList(META);
  $('#dl-ribbons').innerHTML = META.ribbons.map(c => `<option value="${esc(c)}">`).join('');
  document.querySelectorAll('select[data-colored]').forEach(sel => sel.innerHTML = '<option value="">Pick the colored ribbon</option>'
    + (META.colored_ribbons || []).map(c => `<option value="${esc(c.name)}">${esc(c.color)}: ${esc(c.name)}</option>`).join(''));
  $('#n-rcolor').options[0].textContent = 'None (standard)';
  document.querySelectorAll('select[data-material]').forEach(sel => sel.innerHTML = '<option value="">Not set</option>'
    + (META.materials || []).map(m => `<option value="${esc(m.name)}">${esc(m.name)}</option>`).join(''));
  const names = [...new Set([operator(), ...(META.names || [])].filter(Boolean))];
  $('#dl-names').innerHTML = names.map(n => `<option value="${esc(n)}">`).join('');
  showSerialStatus(META.serials); showBackupStatus(META.backup);
  const c = $('#conn');
  c.textContent = !META.z_reachable ? 'Job folders not reachable'
                : !META.z_shared ? 'Job folders: this PC only, not shared' : 'Job folders connected';
  c.className = 'conn' + (META.z_reachable && META.z_shared ? '' : ' bad');
}

/* ───────────────────────── navigation ───────────────────────── */
document.querySelectorAll('.sidenav nav button').forEach(b => b.onclick = () => showView(b.dataset.view));
const VIEW_TITLES = {jobs: 'Jobs', rolls: 'Roll tracking', archive: 'Archive', templates: 'Templates', proofs: 'Proofs', tools: 'Tools', settings: 'Settings', help: 'Help'};
function showView(v) {
  $('#crumb').textContent = VIEW_TITLES[v] || '';
  $('#hdr-help').hidden = v === 'help'; $('#hdr-help').href = '#help/guide/' + v;
  document.querySelectorAll('.sidenav nav button').forEach(b => b.classList.toggle('on', b.dataset.view === v));
  document.querySelectorAll('.view').forEach(s => s.classList.toggle('on', s.id === 'v-' + v));
  closeDrawer();
  if (v === 'jobs') loadJobs();
  if (v === 'archive') { AR_META = null; loadArchive(); }
  if (v === 'rolls') loadFloor();
  if (v === 'jobs') { loadFeed(); loadPriority(); }
  if (v === 'tools') loadTools();
  if (v === 'templates') loadTemplates();
  if (v === 'proofs') openProofs();
  if (v === 'settings') loadSettings();
  if (v === 'help') { if (HELP) helpRefresh(); else loadHelp(); }
  else if (location.hash.startsWith('#help')) history.replaceState(null, '', location.pathname + location.search);
}

/* ───────────────────────── proofs (the Proof Library inside Job Manager) ───────────────────────── */
// url: where to open it (e.g. /proofs/?job=JOB-0001). Without one, the tab keeps whatever it was showing.
function openProofs(url) {
  const f = $('#proofs-frame');
  if (url) f.src = url;
  else if (f.getAttribute('src') === 'about:blank') f.src = '/proofs/';
  if (!$('#v-proofs').classList.contains('on')) showView('proofs');
}
// The proof as one check box: green = approved proof found, red = not (no proof, or waiting for customer approval).
// Proof IDs and details are in the hover text; clicking opens the proof (or the builder when there is none).
function proofCheckHtml(state, title, onclick, extra) {
  const look = state === 'approved' ? ['yes', '✓', 'Proof found'] : state === 'on_hold' ? ['no', '✕', 'Waiting for customer approval']
    : state === 'missing' ? ['no', '✕', 'No proof'] : ['na', '?', 'Proof not checked'];
  const tag = onclick ? 'button' : 'span';
  return `<${tag} class="pcheck ${look[0]}" ${onclick ? `type="button" onclick="${onclick}"` : ''} title="${esc(title || look[2])}">`
    + `<span class="box">${look[1]}</span><span>${look[2]}</span>${extra ? ` <small>${extra}</small>` : ''}</${tag}>`;
}
async function loadJobProof(jobId) {
  const box = document.getElementById('job-proof');
  if (!box) return;
  let d;
  try { d = await api(`/api/jobs/${jobId}/proof`); } catch (e) { d = {state: 'error', message: e.message}; }
  if (!CURRENT || CURRENT.job.id !== jobId || !document.body.contains(box)) return;
  if (d.released) { toast('Proof approved: job is off hold'); loadJobs(); return openJob(jobId); }
  const ids = d.state === 'approved' ? (d.proofs || []).map(p => p.id + (p.status ? ' · ' + p.status : ''))
    : d.state === 'on_hold' ? (d.holds || []).map(p => `${p.id} sent ${(p.created_at || '').slice(0, 10)}`) : [];
  const title = [...ids, d.message || ''].filter(Boolean).join('\n');
  const go = d.state === 'missing' && d.build ? d.build : d.link;
  let click = go ? `openProofs(${esc(JSON.stringify(go))})` : '';
  if (d.state === 'off' && CURRENT.proof_library) click = `window.open('/jobs/${jobId}/proof-library','_blank','noopener')`;
  box.innerHTML = proofCheckHtml(d.state, title + (click ? (title ? '\n' : '') + (d.state === 'missing' ? 'Click to build a proof' : 'Click to open the proof') : ''), click);
}

/* ───────────────────────── jobs list ───────────────────────── */
// Local calendar date (YYYY-MM-DD). toISOString() is UTC, which is already "tomorrow" on a US evening.
function localIso(d = new Date()) {
  return d.getFullYear() + '-' + String(d.getMonth() + 1).padStart(2, '0') + '-' + String(d.getDate()).padStart(2, '0');
}
const FILTERS = [['all', 'All'], ['open', 'Open', j => j.status !== 'Complete' && j.status !== 'Cancelled'], ['Pending', 'Pending'], ['In Progress', 'In progress'], ['On Hold', 'On hold'], ['Complete', 'Complete']];
/* A list that could not be loaded says so above itself, with a Retry button; the rows underneath may be out of date. */
function loadErr(id, what, e, retry) {
  const el = $('#' + id); if (!el) return;
  if (!e) { el.hidden = true; el.textContent = ''; return; }
  el.hidden = false; el.textContent = `Couldn't load ${what}: ${e.status ? e.message : 'no answer from the server'}. What you see may be out of date. `;
  const b = document.createElement('button'); b.type = 'button'; b.className = 'btn sm'; b.textContent = 'Retry'; b.onclick = retry; el.appendChild(b);
  if (!e.status) el.insertAdjacentHTML('beforeend', ' ' + helpLink('jm/server'));
}
async function loadJobs() {
  let d;
  try { d = await api('/api/jobs?view=active&q=' + encodeURIComponent($('#q-jobs').value)); }
  catch (e) {
    loadErr('jobs-err', 'jobs', e, loadJobs);
    if (!JOBS.length) $('#jobs-body').innerHTML = '<tr><td colspan="9"><div class="empty">Jobs could not be loaded.</div></td></tr>';
    return;
  }
  loadErr('jobs-err');
  JOBS = d.jobs; renderJobs(); if (typeof renderPriority === 'function' && PRIORITY) renderPriority();
}
function filterFn(key) { const f = FILTERS.find(x => x[0] === key); return f[2] || (key === 'all' ? () => true : j => j.status === key); }
function renderJobs() {
  $('#status-sel').innerHTML = FILTERS.map(([k, label]) =>
    `<option value="${k}" ${k === STATUS_FILTER ? 'selected' : ''}>${label} (${JOBS.filter(filterFn(k)).length})</option>`).join('');
  const rows = JOBS.filter(filterFn(STATUS_FILTER));
  const today = localIso();
  const tbl = $('#jobs-table');
  tbl.className = `jobs g-${GROUP_BY} d-${DENSITY}`;
  $('#group-by').value = GROUP_BY;
  document.querySelectorAll('#density-seg button').forEach(b => { const on = b.dataset.d === DENSITY; b.classList.toggle('on', on); b.setAttribute('aria-pressed', on); });
  $('#grp-toggle-all').hidden = GROUP_BY === 'none';
  const rowHtml = j => `
    <tr data-id="${j.id}" style="--sc:${STATUS_COLOR[j.status] || 'var(--line-strong)'}" class="${CURRENT && CURRENT.job.id === j.id ? 'sel' : ''}" tabindex="0" onclick="openJob(${j.id})" onkeydown="if(event.key==='Enter'&&event.target===this)openJob(${j.id})">
      <td class="c-tk"><div class="tk">${esc(j.job_ticket || '—')}${j.priority_rank ? `<span class="rank" title="Priority">#${j.priority_rank}</span>` : ''}</div><div class="sub data">${esc(j.job_number)}</div></td>
      <td class="cust c-cust">${esc(j.customer)}</td>
      <td><div class="item" title="${esc(j.title)}">${esc(j.title)}</div>${j.upc ? `<div class="sub data">${esc(j.upc)}</div>` : `<span class="chip-special">Special</span>`}</td>
      <td class="hide-md nw">${esc(j.label_size || '')}</td>
      <td class="num data">${fmt(j.quantity)}</td>
      <td class="nw">${dueHtml(j, today)}</td>
      <td>${strip(j.roll_done, j.roll_total, (j.roll_running || 0) + (j.roll_paused || 0))}</td>
      <td class="c-stat"><span class="pill ${stc(j.status)}">${esc(j.status)}</span></td>
      <td class="hide-lg sub nw">${day(j.created_at)}</td>
    </tr>`;
  if (!rows.length) {
    $('#jobs-body').innerHTML = `<tr><td colspan="9"><div class="empty">${$('#q-jobs').value ? 'No jobs match that search' + (STATUS_FILTER === 'all' ? '.' : ' with this status.') : STATUS_FILTER === 'all' ? 'No jobs yet.' : 'No jobs with this status.'}<br>
       ${$('#q-jobs').value || STATUS_FILTER !== 'all' ? '<button class="btn" onclick="$(\'#q-jobs\').value=\'\';setStatusFilter(\'all\');loadJobs()">Show all jobs</button>' : '<button class="btn primary" onclick="openNewJob()">Create a job</button>'}</div></td></tr>`;
    return;
  }
  if (GROUP_BY === 'none') { $('#jobs-body').innerHTML = rows.map(rowHtml).join(''); return; }
  const groups = groupJobs(rows, today);
  const allShut = groups.every(g => COLLAPSED.has(GROUP_BY + ':' + g.key)), tg = $('#grp-toggle-all');
  tg.title = tg.ariaLabel = allShut ? 'Expand all groups' : 'Collapse all groups';
  tg.querySelector('path').setAttribute('d', allShut ? 'm5 13 5-5 5 5' : 'm5 7 5 5 5-5');
  $('#jobs-body').innerHTML = groups.map(g => {
    const closed = COLLAPSED.has(GROUP_BY + ':' + g.key);
    const tot = g.rows.reduce((a, j) => (a.d += j.roll_done || 0, a.t += j.roll_total || 0, a.q += j.quantity || 0, a), {d: 0, t: 0, q: 0});
    return `<tr class="grp" style="--sc:${g.color}"><td colspan="9"><button class="grp-btn" aria-expanded="${!closed}" data-key="${esc(g.key)}" onclick="toggleGroup(this.dataset.key)">
        <span class="caret" aria-hidden="true">${closed ? '▸' : '▾'}</span><span class="gname">${esc(g.label)}</span>
        <span class="gcount">${g.rows.length} job${g.rows.length > 1 ? 's' : ''}</span>
        ${tot.q ? `<span class="gmeta">${fmt(tot.q)} labels</span>` : ''}${tot.t ? `<span class="gmeta">${tot.d} of ${tot.t} rolls done</span>
        <span class="gbar"><i style="width:${tot.d / tot.t * 100}%"></i></span>` : ''}</button></td></tr>${closed ? '' : g.rows.map(rowHtml).join('')}`;
  }).join('');
}
/* Grouping: rows cascade under a header that can be folded away, so long lists stay scannable. */
const STATUS_COLOR = {'In Progress': 'var(--blue)', 'On Hold': 'var(--violet)', 'Pending': 'var(--amber)', 'Complete': 'var(--green)', 'Cancelled': 'var(--st-cancel, var(--red))'};
const STATUS_ORDER = ['In Progress', 'On Hold', 'Pending', 'Complete', 'Cancelled'];
function pref(k, d) { try { return localStorage.getItem('jm_' + k) || d; } catch (_) { return d; } }
function setPref(k, v) { try { localStorage.setItem('jm_' + k, v); } catch (_) {} }
STATUS_FILTER = FILTERS.some(f => f[0] === pref('status', '')) ? pref('status', '') : 'all';
function setStatusFilter(k) { STATUS_FILTER = k; setPref('status', k); renderJobs(); }
let GROUP_BY = pref('group', 'customer'), DENSITY = pref('density', 'compact');
let COLLAPSED = new Set();
try { COLLAPSED = new Set(JSON.parse(pref('collapsed', '[]'))); } catch (_) { /* unreadable: start with every group open */ }
function saveCollapsed() { setPref('collapsed', JSON.stringify([...COLLAPSED])); }
function setGroupBy(v) { GROUP_BY = v; setPref('group', v); renderJobs(); }
function setDensity(v) { DENSITY = v; setPref('density', v); renderJobs(); }
/* jobs-screen-logic:start */
/* Which side tab (Priority or Activity) to show from the saved choice (tests/jobs_screen_test.js). */
function jsSideTab(saved) { return saved === 'activity' ? 'activity' : 'priority'; }
/* jobs-screen-logic:end */
function setSideTab(name, focus) {
  document.querySelectorAll('#side-tabs [role=tab]').forEach(t => {
    const on = t.dataset.tab === name;
    t.classList.toggle('on', on); t.setAttribute('aria-selected', on); t.tabIndex = on ? 0 : -1;
    if (on && focus) t.focus();
  });
  $('#sp-priority').hidden = name !== 'priority'; $('#sp-activity').hidden = name !== 'activity';
  setPref('sidetab', name);
}
$('#side-tabs').addEventListener('keydown', e => {
  if (e.key !== 'ArrowLeft' && e.key !== 'ArrowRight') return;
  e.preventDefault();
  setSideTab($('#st-priority').getAttribute('aria-selected') === 'true' ? 'activity' : 'priority', true);
});
setSideTab(jsSideTab(pref('sidetab', '')));
function toggleGroup(key) { const k = GROUP_BY + ':' + key; COLLAPSED.has(k) ? COLLAPSED.delete(k) : COLLAPSED.add(k); saveCollapsed(); renderJobs(); }
function toggleAllGroups() {
  const rows = JOBS.filter(filterFn(STATUS_FILTER)), keys = groupJobs(rows, localIso()).map(g => GROUP_BY + ':' + g.key);
  const allClosed = keys.every(k => COLLAPSED.has(k));
  keys.forEach(k => allClosed ? COLLAPSED.delete(k) : COLLAPSED.add(k)); saveCollapsed(); renderJobs();
}
const dueText = s => { const iso = dueIso(s || ''); return iso ? day(iso) : s || ''; };
function dueHtml(j, today) {
  if (!j.due_date) return '<span class="sub">—</span>';
  const txt = esc(dueText(j.due_date)), iso = dueIso(j.due_date);
  if (!iso || ['Complete', 'Cancelled'].includes(j.status)) return txt;
  const days = Math.round((new Date(iso) - new Date(today)) / 864e5);
  if (days < 0) return `<span class="due due-late">${txt}<small>${-days}d late</small></span>`;
  if (days <= 3) return `<span class="due due-soon">${txt}<small>${days === 0 ? 'today' : days + 'd'}</small></span>`;
  return txt;
}
// Due dates are typed as MM/DD/YY or ISO; return ISO or null.
function dueIso(s) {
  if (/^\d{4}-\d{2}-\d{2}/.test(s)) return s.slice(0, 10);
  const m = /^(\d{1,2})[\/.](\d{1,2})[\/.](\d{2,4})$/.exec(s.trim()); if (!m) return null;
  const y = m[3].length === 2 ? '20' + m[3] : m[3]; return `${y}-${m[1].padStart(2, '0')}-${m[2].padStart(2, '0')}`;
}
function groupJobs(rows, today) {
  const rank = j => j.priority_rank || 9999;
  const inner = (a, b) => rank(a) - rank(b) || (dueIso(a.due_date || '') || '9').localeCompare(dueIso(b.due_date || '') || '9') || String(a.job_ticket).localeCompare(String(b.job_ticket));
  const by = {}; const keyOf = {
    status: j => j.status, customer: j => j.customer || 'No customer',
    due: j => { const i = dueIso(j.due_date || ''); if (!i || ['Complete', 'Cancelled'].includes(j.status)) return i ? 'Later' : 'No due date';
      const d = Math.round((new Date(i) - new Date(today)) / 864e5); return d < 0 ? 'Overdue' : d <= 7 ? 'Due this week' : 'Later'; }}[GROUP_BY];
  rows.forEach(j => (by[keyOf(j)] = by[keyOf(j)] || []).push(j));
  let keys = Object.keys(by);
  if (GROUP_BY === 'status') keys.sort((a, b) => STATUS_ORDER.indexOf(a) - STATUS_ORDER.indexOf(b));
  else if (GROUP_BY === 'due') keys.sort((a, b) => ['Overdue', 'Due this week', 'Later', 'No due date'].indexOf(a) - ['Overdue', 'Due this week', 'Later', 'No due date'].indexOf(b));
  else keys.sort((a, b) => a.localeCompare(b));
  const dueColor = {'Overdue': 'var(--red)', 'Due this week': 'var(--amber)', 'Later': 'var(--line-strong)', 'No due date': 'var(--line-strong)'};
  return keys.map(k => ({key: k, label: k, rows: by[k].sort(inner),
    color: GROUP_BY === 'status' ? STATUS_COLOR[k] : GROUP_BY === 'due' ? dueColor[k] : 'var(--accent)'}));
}
function strip(done, total, running = 0, paused = 0) {
  if (!total) return '<span class="sub">—</span>';
  let h;
  if (total <= 12) {
    h = '<div class="strip">'; for (let i = 0; i < total; i++) h += `<i class="${i < done ? 'd' : i < done + running ? 'r' : i < done + running + paused ? 'p' : ''}"></i>`; h += '</div>';
  } else h = `<div class="minibar"><i style="width:${done / total * 100}%"></i><i class="r" style="width:${running / total * 100}%"></i><i class="p" style="width:${paused / total * 100}%"></i></div>`;
  const extra = [running && `${running} running`, paused && `${paused} left in progress`].filter(Boolean).join(', ');
  return h + `<div class="strip-label">${done} of ${total}${extra ? ', ' + extra : ''}</div>`;
}
$('#q-jobs').oninput = debounce(loadJobs, 250);

/* ───────────────────────── archive ───────────────────────── */
/* Long-term list: the server pages, sorts and filters; this draws the page and the controls. */
const AR_COLS = [['ticket', 'Ticket', 'c-tk'], ['customer', 'Customer', ''], ['item', 'Item', ''], ['size', 'Label size', 'hide-sm'],
  ['qty', 'Qty', 'num'], ['upc', 'UPC', 'hide-sm'], ['status', 'Status', ''], ['archived', 'Archived', '']];
let AR = {page: 1, size: +pref('ar_size', '50'), sort: pref('ar_sort', 'archived'), dir: pref('ar_dir', 'desc')}, AR_REQ = 0, AR_META = null;
const AR_SEL = new Set();                             // ticked rows on the page shown
function archiveParams() {
  const p = new URLSearchParams({page: AR.page, size: AR.size, sort: AR.sort, dir: AR.dir, q: $('#q-archive').value.trim()});
  const c = $('#ar-customer').value, st = $('#ar-status').value, w = $('#ar-when').value;
  if (c) p.set('customer', c); if (st) p.set('status', st);
  if (w === 'custom') { if ($('#ar-from').value) p.set('from', $('#ar-from').value); if ($('#ar-to').value) p.set('to', $('#ar-to').value); }
  else if (w) { const d = new Date(Date.now() - w * 864e5); p.set('from', localIso(d)); }
  return p;
}
function archiveFilter() { AR.page = 1; $('#ar-custom').hidden = $('#ar-when').value !== 'custom'; loadArchive(); }
function archiveClear() {
  $('#q-archive').value = ''; $('#ar-customer').value = ''; $('#ar-status').value = ''; $('#ar-when').value = '';
  $('#ar-from').value = $('#ar-to').value = ''; archiveFilter();
}
function archiveSort(k) {
  AR.dir = AR.sort === k ? (AR.dir === 'asc' ? 'desc' : 'asc') : (k === 'qty' || k === 'archived' ? 'desc' : 'asc'); AR.sort = k;
  setPref('ar_sort', AR.sort); setPref('ar_dir', AR.dir); AR.page = 1; loadArchive();
}
function archiveGo(n) { AR.page = n; loadArchive(); }
function archiveSize(n) { AR.size = +n; setPref('ar_size', n); AR.page = 1; loadArchive(); }
async function loadArchive() {
  const req = ++AR_REQ, wrap = $('#archive-wrap');
  wrap.setAttribute('aria-busy', 'true'); wrap.classList.add('loading');
  const p = archiveParams(); if (!AR_META) p.set('meta', '1');   // filter choices once per visit
  let d; try { d = await api('/api/archive?' + p); } catch (e) { if (req === AR_REQ) { wrap.classList.remove('loading'); wrap.setAttribute('aria-busy', 'false'); loadErr('ar-err', 'the archive', e, () => loadArchive()); } return; }
  loadErr('ar-err');
  if (req !== AR_REQ) return;                       // a newer request is already on its way
  wrap.classList.remove('loading'); wrap.setAttribute('aria-busy', 'false');
  AR.page = d.page;
  if (d.customers) { AR_META = {customers: d.customers, statuses: d.statuses};
    fillSelect('#ar-customer', d.customers, 'All'); fillSelect('#ar-status', d.statuses, 'All'); }
  $('#archive-head').innerHTML = `<th class="c-sel"><input type="checkbox" id="ar-all" aria-label="Select every job on this page" onchange="archiveSelAll(this.checked)" ${d.jobs.length ? '' : 'disabled'}></th>` + AR_COLS.map(([k, l, c]) => {
    const on = AR.sort === k;
    return `<th class="${c}" aria-sort="${on ? (AR.dir === 'asc' ? 'ascending' : 'descending') : 'none'}"><button class="th-sort ${on ? 'on' : ''}" onclick="archiveSort('${k}')">${l}<span class="arrow" aria-hidden="true">${on ? (AR.dir === 'asc' ? '▲' : '▼') : '↕'}</span></button></th>`;
  }).join('');
  const filtered = !!(archiveParams().get('q') || $('#ar-customer').value || $('#ar-status').value || $('#ar-when').value);
  $('#ar-clear').hidden = !filtered;
  $('#archive-body').innerHTML = d.jobs.length ? d.jobs.map(j => `
    <tr tabindex="0" onclick="openJob(${j.id})" onkeydown="if(event.key==='Enter'&&event.target===this)openJob(${j.id})" style="--sc:${STATUS_COLOR[j.status] || 'var(--line-strong)'}">
      <td class="c-sel" onclick="event.stopPropagation()"><input type="checkbox" class="ar-pick" value="${j.id}" aria-label="Select ${esc(j.job_ticket || j.job_number)}" onchange="archivePick(${j.id}, this.checked)"></td>
      <td class="c-tk"><div class="tk">${esc(j.job_ticket || '—')}</div><div class="sub data">${esc(j.job_number)}</div></td>
      <td class="cust">${esc(j.customer)}</td><td><div class="item" title="${esc(j.title)}">${esc(j.title)}</div></td>
      <td class="hide-sm">${esc(j.label_size || '')}</td><td class="num data">${fmt(j.quantity)}</td>
      <td class="hide-sm data">${esc(j.upc || '')}</td>
      <td><span class="pill ${stc(j.status)}">${esc(j.status)}</span></td><td class="nw">${day(j.archived_at)}</td>
    </tr>`).join('')
    : `<tr><td colspan="9"><div class="empty">${filtered ? 'No archived jobs match these filters.<br><button class="btn" onclick="archiveClear()">Clear filters</button>' : 'Nothing has been archived yet. Completed jobs move here by themselves.'}</div></td></tr>`;
  AR_SEL.clear(); archiveSelUi();
  archivePager(d);
  wrap.scrollTop = 0;
}
function fillSelect(sel, items, allLabel) {
  const el = $(sel), cur = el.value;
  el.innerHTML = `<option value="">${allLabel}</option>` + items.map(v => `<option value="${esc(v)}">${esc(v)}</option>`).join('');
  el.value = items.includes(cur) ? cur : '';
}
function archivePager(d) {
  const from = d.total ? (d.page - 1) * d.size + 1 : 0, to = Math.min(d.total, d.page * d.size);
  const nums = []; const add = n => { if (!nums.includes(n) && n >= 1 && n <= d.pages) nums.push(n); };
  [1, d.page - 2, d.page - 1, d.page, d.page + 1, d.page + 2, d.pages].forEach(add); nums.sort((a, b) => a - b);
  let btns = '', prev = 0;
  nums.forEach(n => { if (n - prev > 1) btns += '<span class="gap" aria-hidden="true">…</span>';
    btns += `<button class="pg ${n === d.page ? 'on' : ''}" ${n === d.page ? 'aria-current="page"' : ''} aria-label="Page ${n}" onclick="archiveGo(${n})">${n}</button>`; prev = n; });
  $('#archive-pager').innerHTML = `
    <span class="pg-count" role="status">${d.total ? `Showing <b>${fmt(from)}–${fmt(to)}</b> of <b>${fmt(d.total)}</b> archived job${d.total === 1 ? '' : 's'}` : '0 archived jobs'}</span>
    <span class="pg-ctl">
      <label class="inline-sel">Rows <select class="i" onchange="archiveSize(this.value)">${[25, 50, 100, 200].map(n => `<option ${n === d.size ? 'selected' : ''}>${n}</option>`).join('')}</select></label>
      <button class="pg" onclick="archiveGo(1)" ${d.page <= 1 ? 'disabled' : ''} aria-label="First page">«</button>
      <button class="pg" onclick="archiveGo(${d.page - 1})" ${d.page <= 1 ? 'disabled' : ''} aria-label="Previous page">‹</button>
      ${btns}
      <button class="pg" onclick="archiveGo(${d.page + 1})" ${d.page >= d.pages ? 'disabled' : ''} aria-label="Next page">›</button>
      <button class="pg" onclick="archiveGo(${d.pages})" ${d.page >= d.pages ? 'disabled' : ''} aria-label="Last page">»</button>
      <label class="inline-sel">Go to <input class="i pg-go" type="number" min="1" max="${d.pages}" placeholder="${d.page}/${d.pages}" aria-label="Go to page"
        onkeydown="if(event.key==='Enter'&&this.value)archiveGo(Math.max(1,Math.min(${d.pages},+this.value)))"></label>
    </span>`;
}
$('#q-archive').oninput = debounce(archiveFilter, 300);
function archivePick(id, on) { on ? AR_SEL.add(id) : AR_SEL.delete(id); archiveSelUi(); }
function archiveSelAll(on) { document.querySelectorAll('#archive-body .ar-pick').forEach(c => { c.checked = on; archivePick(+c.value, on); }); }
function archiveSelUi() {
  const n = AR_SEL.size, b = $('#ar-restore'), all = $('#ar-all'), boxes = document.querySelectorAll('#archive-body .ar-pick');
  b.hidden = !n; b.textContent = `Move ${n} back to jobs`;
  if (all) { all.checked = !!n && n === boxes.length; all.indeterminate = !!n && n < boxes.length; }
}
async function archiveRestore(btn) {
  const ids = [...AR_SEL]; if (!ids.length) return;
  btn.disabled = true;
  try {
    const d = await api('/api/archive/restore', {method: 'POST', body: {ids}});
    toast(`${d.moved} job${d.moved === 1 ? '' : 's'} moved back to jobs`);
    AR_META = null; loadArchive();
  } catch (e) { toast(e.message, true); }
  finally { btn.disabled = false; }
}
function archiveExport() {
  const p = archiveParams(); p.delete('page'); p.delete('size');
  window.location.href = '/api/archive/export.csv?' + p;
}

/* ───────────────────────── drawer ───────────────────────── */
let OPEN_SEQ = 0, NAV_ID = null;
const FOLD = {notes: true, proof: true, info: true, files: false};   // which drawer sections are open (kept between jobs)
async function openJob(id, keepRoll) {
  const seq = ++OPEN_SEQ;                              // quick J/K presses: only the last request renders
  NAV_ID = id;
  let d;
  try { d = await api('/api/jobs/' + id); } catch (e) { return toast(e.message, true); }
  if (seq !== OPEN_SEQ) return;
  const pane = $('#job-pane');
  const wasOpen = jobOpen(), sameJob = wasOpen && CURRENT && CURRENT.job.id === id;
  const top = sameJob ? pane.scrollTop : 0;
  CURRENT = d;
  document.querySelectorAll('.jobs tbody tr').forEach(tr => tr.classList.toggle('sel', +tr.dataset.id === id));
  if (!wasOpen) JOB_OPENER = document.activeElement;
  renderDrawer(keepRoll);
  pane.classList.add('on'); document.body.classList.add('pane-open'); syncPaneMode();
  placeResizer();
  pane.scrollTop = top;
  const row = document.querySelector(`#jobs-body tr[data-id="${id}"]`);
  if (row) row.scrollIntoView({block: 'nearest'});
  // Opened from a job row: leave focus on the row so arrow keys keep walking the list. Otherwise focus the pane.
  if (!wasOpen && !(document.activeElement && document.activeElement.closest && document.activeElement.closest('#jobs-body'))) pane.focus({preventScroll: true});
}
let JOB_OPENER = null;
/* Warnings from creating a job (a file that wasn't written, registry offline). Shown at the top of that job's pane
   until dismissed or the page is reloaded; they are not stored. */
const JOB_WARN = {};
function dismissJobWarn(id) { delete JOB_WARN[id]; const el = $('#jp-warn'); if (el) el.remove(); }
function jobWarnHtml(id) {
  const w = JOB_WARN[id]; if (!w || !w.length) return '';
  return `<div class="warnbox jp-warn" id="jp-warn" role="alert"><b>This job was created with ${w.length === 1 ? 'a warning' : w.length + ' warnings'}</b>
    <ul>${w.map(x => `<li>${esc(x)}</li>`).join('')}</ul><button class="btn sm" onclick="dismissJobWarn(${+id})">Dismiss</button> ${helpLink('jm/job-warnings')}</div>`;
}
function jobOpen() { return $('#job-pane').classList.contains('on'); }
/* The pane always floats over the page with a dim backdrop (click it to close), so the page behind never moves or reflows. */
function syncPaneMode() {
  document.body.classList.toggle('pane-over', jobOpen());
}
function closeDrawer() {
  if (!jobOpen()) { CURRENT = null; NAV_ID = null; return; }
  saveNoteDraft();
  OPEN_SEQ++; NAV_ID = null;
  $('#job-pane').classList.remove('on'); document.body.classList.remove('pane-open'); syncPaneMode(); CURRENT = null;
  document.querySelectorAll('.jobs tr.sel').forEach(t => t.classList.remove('sel'));
  if (JOB_OPENER && document.contains(JOB_OPENER)) JOB_OPENER.focus(); JOB_OPENER = null;
}
/* Step through the visible job rows while the pane is open: J/K anywhere outside a field, or ↑/↓ on a focused row. */
function stepJob(dir) {
  const rows = [...document.querySelectorAll('#jobs-body tr[data-id]')].filter(r => r.offsetParent);
  const from = NAV_ID != null ? NAV_ID : CURRENT && CURRENT.job.id;   // the job last asked for, even if still loading
  if (!rows.length || from == null) return null;
  const i = rows.findIndex(r => +r.dataset.id === from);
  const n = i < 0 ? rows[0] : rows[i + dir];
  if (!n) return null;
  rows.forEach(r => r.classList.toggle('sel', r === n));
  n.scrollIntoView({block: 'nearest'});
  openJob(+n.dataset.id);
  return n;
}
document.addEventListener('keydown', e => {
  if (!jobOpen() || document.querySelector('.ov.on') || e.ctrlKey || e.metaKey || e.altKey) return;
  const t = e.target;
  if (t.closest && t.closest('input,textarea,select,[contenteditable="true"],details[open]')) return;
  const onRow = t.closest && t.closest('#jobs-body tr[data-id]');
  const dir = (e.key === 'j' || e.key === 'J' || (onRow && e.key === 'ArrowDown')) ? 1
            : (e.key === 'k' || e.key === 'K' || (onRow && e.key === 'ArrowUp')) ? -1 : 0;
  if (!dir) return;
  e.preventDefault();
  const n = stepJob(dir);
  if (n && onRow) n.focus({preventScroll: true});
});
/* Pane width: drag its left edge; double-click resets. Saved per browser. */
function placeResizer() { const r = $('#jp-resize'); if (r) r.style.left = $('#job-pane').getBoundingClientRect().left + 'px'; }
(function initPaneResize() {
  const saved = +localStorage.getItem('jm-pane-w');
  if (saved) document.documentElement.style.setProperty('--pw', saved + 'px');
  const h = $('#jp-resize');
  h.addEventListener('pointerdown', e => {
    e.preventDefault(); h.setPointerCapture(e.pointerId); h.classList.add('drag'); document.body.classList.add('pane-resizing');
    const move = ev => {
      const w = Math.round(Math.max(380, Math.min(window.innerWidth - 560, window.innerWidth - ev.clientX)));
      document.documentElement.style.setProperty('--pw', w + 'px'); placeResizer();
    };
    const up = () => {
      h.removeEventListener('pointermove', move); h.removeEventListener('pointerup', up);
      h.classList.remove('drag'); document.body.classList.remove('pane-resizing');
      localStorage.setItem('jm-pane-w', Math.round($('#job-pane').getBoundingClientRect().width));
    };
    h.addEventListener('pointermove', move); h.addEventListener('pointerup', up);
  });
  h.addEventListener('dblclick', () => { document.documentElement.style.removeProperty('--pw'); localStorage.removeItem('jm-pane-w'); placeResizer(); });
  window.addEventListener('resize', placeResizer);
})();
/* Note drafts are kept per job, so stepping to another job never carries a half-typed note onto it. */
const NOTE_DRAFTS = {};
function saveNoteDraft() {
  const b = $('#d-body'), ta = $('#d-note-body');
  if (b && b.dataset.job && ta) NOTE_DRAFTS[b.dataset.job] = ta.value;
}
document.addEventListener('click', e => { const m = $('#jm-more'); if (m && m.open && (!m.contains(e.target) || e.target.closest('.menu button'))) m.open = false; });
/* job-next-action:start */
/* The job's main button follows where the job is (tests/job_next_test.js):
   not started -> Start job; rolls still to do -> Roll tracking; every roll done -> Mark complete;
   Complete -> View completed job. A job with no roll tracker goes Start job -> Mark complete.
   guide is the job's database-change check (db_guide) when the server sends one: clear === false keeps
   Complete off and the operator in roll tracking. Returns {label, kind, status?, why?} or null. */
function jpNext(job, rolls, guide) {
  if (!job || job.archived_at) return null;
  rolls = rolls || [];
  const done = rolls.filter(r => r.status === 'complete' || r.status === 'verified').length;
  const started = rolls.some(r => r.status !== 'pending');
  const left = rolls.length - done;
  if (job.status === 'Cancelled') return {label: 'Reopen job', kind: 'status', status: 'Pending'};
  if (job.status === 'Complete') return {label: 'View completed job', kind: 'track', why: 'Rolls, who ran them, notes and history'};
  if (job.status === 'On Hold') return {label: 'Resume job', kind: 'status', status: 'In Progress'};
  if (job.status === 'Pending' && !started) return {label: 'Start job', kind: 'status', status: 'In Progress'};
  if (rolls.length && left) return {label: 'Roll tracking', kind: 'track', why: `${left} of ${rolls.length} roll${rolls.length > 1 ? 's' : ''} to do`};
  if (guide && guide.clear === false) return {label: 'Roll tracking', kind: 'track', why: guide.action || 'A database change needs checking first'};
  return {label: 'Mark complete', kind: 'status', status: 'Complete'};
}
/* job-next-action:end */
/* job-pane-actions:start */
/* Which job pane actions sit out front and which go in the ⋯ menu (tests/job_pane_test.js). */
function jpActions(job, rollCount) {
  const archived = !!job.archived_at;
  const front = [rollCount ? 'roll_tracking' : null, 'open_folder', 'edit'].filter(Boolean);
  const menu = [
    job.status === 'In Progress' && !archived ? 'hold' : null,
    'roll_sheet',
    !archived && (job.upc || job.data_sheet) ? 'add_data' : null,
    archived ? null : job.priority_rank ? 'priority_remove' : 'priority_add',
    archived ? 'unarchive' : 'archive',
    !archived && job.folder_path ? 'rolls_from_data' : null,
    'set_status', 'delete'].filter(Boolean);
  return {front, menu};
}
/* job-pane-actions:end */
function jpNextHtml(n) {
  if (!n) return '';
  const click = n.kind === 'status' ? `setStatus('${n.status}', this)` : `trackJob(CURRENT.job.id)`;
  return `<button class="btn primary" onclick="${click}"${n.why ? ` title="${esc(n.why)}"` : ''}>${esc(n.label)}</button>`;
}
function renderDrawer(keepRoll) {
  const {job: j, rolls, files, total_qty, end_serial, folder_exists, proof_library} = CURRENT;
  const adds = CURRENT.additions || [], ranges = CURRENT.serial_ranges || [];
  const addedQty = adds.reduce((a, x) => a + x.quantity, 0), baseQty = (total_qty || 0) - addedQty;
  const rangeHtml = ranges.map(r => `${ranges.length > 1 ? `<small>${esc(r.label)}</small> ` : ''}${fmt(r.start)} – ${fmt(r.end)}`).join('<br>');
  const done = rolls.filter(r => r.status === 'complete' || r.status === 'verified').length;
  const archived = !!j.archived_at;
  const acts = jpActions(j, rolls.length), next = jpNext(j, rolls, CURRENT.db_guide);
  const actHtml = {
    roll_tracking: `<button class="btn" onclick="trackJob(${j.id})">Roll tracking</button>`,
    open_folder: `<button class="btn" onclick="openFolder()" ${j.folder_path ? '' : 'disabled'}>Open folder</button>`,
    edit: `<button class="btn" onclick="openEdit()" title="Edit details" aria-label="Edit details">Edit</button>`,
    hold: `<button class="btn sm" onclick="setStatus('On Hold')">Put on hold</button>`,
    roll_sheet: `<button class="btn sm" onclick="window.open('/jobs/${j.id}/roll-sheet?print=1','_blank')" ${rolls.length ? '' : 'disabled'}>Print roll sheet</button>`,
    add_data: `<button class="btn sm" onclick="openAddData()">Add data</button>`,
    priority_add: `<button class="btn sm" onclick="priorityChange('add', ${j.id})">Add to priority</button>`,
    priority_remove: `<button class="btn sm" onclick="priorityChange('remove', ${j.id})">Remove from priority (#${j.priority_rank})</button>`,
    archive: `<button class="btn sm" onclick="archiveJob(false)">Archive</button>`,
    unarchive: `<button class="btn sm" onclick="archiveJob(true)">Move back to jobs</button>`,
    rolls_from_data: `<button class="btn sm" onclick="openRollsFromData()">Build roll tracker from data file…</button>`,
    set_status: `<label for="jm-status">Set status</label>
        <div class="st-row"><select class="i" id="jm-status" data-cur="${esc(j.status)}" onchange="$('#jm-status-go').disabled = this.value === this.dataset.cur">${META.statuses.map(x => `<option ${x === j.status ? 'selected' : ''}>${x}</option>`).join('')}</select>
        <button class="btn sm st-go" id="jm-status-go" disabled onclick="setStatus($('#jm-status').value)">Apply</button></div>`,
    delete: `<div class="sep"></div><button class="btn sm danger" onclick="deleteJob()">Delete job record…</button>`,
  };
  const tile = (k, v, extra = '') => `<div class="tile"><dt>${k}</dt><dd>${v}${extra}</dd></div>`;
  const sub = [j.title, j.job_number, j.inlay_type, j.label_size].filter(Boolean).map(esc).join(' \u00b7 ') + (archived ? ', archived ' + day(j.archived_at) : '');
  const running = rolls.filter(isRunning).length;
  $('#d-top').innerHTML = `
    <div class="d-title">
      <div class="dt-main"><h2 id="jm-title"><span class="tk data">${esc(j.job_ticket || '—')}</span> ${esc(j.customer)}</h2>
      <div class="sub">${sub}</div>${j.ribbon ? `<div class="sub">Ribbon: ${ribbonHtml(j.ribbon)}${j.ribbon_use ? ` \u00b7 <b>${j.ribbon_use.rolls}</b> rolls, pull ${j.ribbon_use.pull}` : ''}</div>` : ''}</div>
      <span class="pill ${stc(j.status)}">${esc(j.status)}</span>
      <span class="jp-nav">${(document.querySelector(`#jobs-body tr[data-id="${j.id}"]`) || {}).offsetParent ? `<button class="btn quiet" onclick="stepJob(-1)" title="Previous job (K)" aria-label="Previous job">‹</button><button class="btn quiet" onclick="stepJob(1)" title="Next job (J)" aria-label="Next job">›</button>` : ''}
      <button class="btn quiet x" onclick="closeDrawer()" aria-label="Close job details" title="Close (Esc)">✕</button></span>
    </div>`;
  $('#d-head').innerHTML = `
    <dl class="jm-tiles">
      ${tile('Due', j.due_date ? dueHtml(j, localIso()) : '<span class="sub">Not set</span>')}
      ${tile(j.job_type === 'special' ? 'Quantity' : 'To encode', fmt(total_qty || j.quantity), (j.overage_pct ? `<small>incl. +${j.overage_pct}% overage</small>` : '') + (addedQty ? `<small>${fmt(baseQty)} + ${fmt(addedQty)} added</small>` : ''))}
      ${tile('Rolls', rolls.length ? `${done} of ${rolls.length} done` : '—', rolls.length ? `<div class="progress"><i style="width:${done / rolls.length * 100}%"></i></div>
        <small>${running ? running + ' running \u00b7 ' : ''}${fmt(rolls.filter(isDone).reduce((a, r) => a + r.quantity, 0))} labels encoded</small>` : '')}
    </dl>
    ${ranges.length ? `<div class="jm-serial"><span class="k">Serials</span><span class="data v">${rangeHtml}</span></div>` : ''}
    <div class="d-actions">
      ${jpNextHtml(next)}
      ${acts.front.filter(k => !(k === 'roll_tracking' && next && next.kind === 'track')).map(k => actHtml[k]).join('')}
      <details class="jm-more" id="jm-more"><summary class="btn" aria-label="More actions" title="More actions">⋯</summary><div class="menu">
        ${acts.menu.map(k => actHtml[k]).join('')}
      </div></details>
    </div>`;

  const kv = (k, v, cls = '') => `<div><dt>${k}</dt><dd class="${cls}">${v === '' || v == null ? '—' : v}</dd></div>`;
  const fold = (key, title, right, body) => `<details class="d-sec d-fold" ${FOLD[key] ? 'open' : ''} ontoggle="FOLD.${key}=this.open"><summary><span>${title}</span>${right ? `<span class="r">${right}</span>` : ''}</summary><div class="d-fold-body">${body}</div></details>`;
  let h = '<div class="jm-col">' + jobWarnHtml(j.id);
  if (j.folder_path && !folder_exists) h += `<div class="warnbox">The job folder can't be reached from the server right now.</div>`;
  if (j.notes) h += `<div class="ticketnote"><b>Notes from the ticket</b>${esc(j.notes)}</div>`;

  h += fold('notes', `Notes <span class="cnt">${CURRENT.notes.length}</span>`, '', `${composerHtml('d', rolls)}<div id="d-notes">${notesHtml(CURRENT.notes)}</div>`);
  h += fold('proof', 'Proof', '', `<div class="proof-state" id="job-proof"><small>Checking the Proofs tab…</small></div>`);
  setTimeout(() => loadJobProof(j.id), 0);

  const info = j.job_type === 'special' ? [
    kv('Quantity', fmt(j.quantity), 'num'), kv('Overage', j.overage_pct ? '+' + j.overage_pct + '%' : 'None'), kv('Labels per roll', fmt(j.lpr), 'num'),
    j.data_sheet ? kv('Data sheet', esc((sheetDef(j.data_sheet) || {detail: j.data_sheet}).detail), 'wide') : '',
    kv('Created by', esc(j.created_by || ''))
  ] : [
    kv('UPC', esc(j.upc || ''), 'data'), kv('Base quantity', fmt(j.quantity), 'num'), kv('Overage', j.overage_pct ? '+' + j.overage_pct + '%' : 'None'), kv('Labels per roll', fmt(j.lpr), 'num'),
    kv('DB files', baseQty ? dbSplit(baseQty, j.qty_db).map(fmt).join(' + ') + adds.map(a => `; added #${a.seq}: ` + dbSplit(a.quantity, j.qty_db).map(fmt).join(' + ')).join('') : '', 'num wide')
  ];
  info.push(kv('Material', esc(j.material || '')), kv('Ribbon', ribbonHtml(j.ribbon), 'wide'),
    kv('Ribbon use', j.ribbon_use ? esc(j.ribbon_use.text) : (j.ribbon ? '<span class="rb-miss">Needs a quantity and a label size like 4 x 2</span>' : ''), 'wide'));
  info.push(kv('PO #', esc(j.po_number || '')), kv('Item code', esc(j.part_number || '')),
    kv('Created', esc(dayTime(j.created_at))), kv('Updated', esc(dayTime(j.updated_at))), kv('Template', j.template_path ? esc(j.template_path.split(/[\\/]/).pop()) : '', 'wide'));
  const special = j.job_type === 'special' ? `<span class="chip-special">${j.data_sheet ? 'No UPC, ' + esc((sheetDef(j.data_sheet) || {customer: ''}).customer) + ' data sheet' : 'No UPC, no serials'}</span>` : '';
  h += fold('info', 'Job info', special, `<dl class="kv">${info.join('')}</dl>`);

  const filesRight = `<button class="btn sm quiet" onclick="regenerate(this)" ${folder_exists ? '' : 'disabled'}>Rewrite checklist</button>
      <button class="btn sm quiet" onclick="openTemplatePick()" ${folder_exists ? '' : 'disabled'}>Add template</button>`;
  h += fold('files', `Files <span class="cnt">${files.length}</span>`, '', `<div class="files-acts">${filesRight}</div>
    ${j.folder_path ? `<div class="path" title="Click to copy" style="cursor:pointer" onclick="copyPath()">${esc(j.folder_path)}</div>` : '<div class="sub">No folder was created for this job.</div>'}
    <div class="files">${groupFiles(files, j.id, j.folder_path)}</div>
    ${folder_exists ? `<div class="uprow"><select class="i" id="up-folder" aria-label="Upload into"><option>Proof</option><option>Print</option><option>Data</option></select>
      <label class="btn sm">Add files<input type="file" multiple hidden onchange="uploadFiles(${j.id}, this)"></label>
      <span class="sub" style="color:var(--muted);font-size:12.5px">Existing files are never overwritten.</span></div>` : ''}`);
  h += '</div>';

  saveNoteDraft();
  $('#d-body').innerHTML = h;
  $('#d-body').dataset.job = j.id;
  if (NOTE_DRAFTS[j.id] && $('#d-note-body')) $('#d-note-body').value = NOTE_DRAFTS[j.id];
}
function fullPath(folder, rel) {                       // as the host PC sees it (same note as Open folder)
  const sep = folder.includes('\\') ? '\\' : '/';
  return folder.replace(/[\\/]+$/, '') + sep + rel.split('/').join(sep);
}
async function copyThis(btn) { await copyText(btn.dataset.path); toast('Path copied. Paste it into BarTender\'s file box.'); }
function groupFiles(files, id, folder) {
  if (!files.length) return '<div class="sub" style="margin-top:8px;color:var(--muted)">No files found in the folder.</div>';
  let h = '', last = null;
  files.forEach(f => {
    if (f.folder !== last) { h += `<div class="fgrp">${esc(f.folder)}</div>`; last = f.folder; }
    const cp = folder && (f.folder === 'Data' || (f.folder === 'Print' && /\.btw$/i.test(f.name)))
      ? `<button class="btn sm quiet" data-path="${esc(fullPath(folder, f.path))}" onclick="copyThis(this)">Copy path</button>` : '';
    h += `<div class="frow"><a href="/api/jobs/${id}/file/${f.path.split('/').map(encodeURIComponent).join('/')}" target="_blank"><span>${esc(f.name)}</span><small>${fmt(f.size_kb)} KB</small></a>${cp}</div>`;
  });
  return h;
}
/* Status change. Completing a job whose rolls aren't all done asks first: OK marks the rest done with the job,
   Cancel changes nothing. Returns the answer, or null when the person said no. */
async function patchStatus(id, s, who) {
  try { return await api('/api/jobs/' + id, {method: 'PATCH', body: {status: s, operator: who}}); }
  catch (e) {
    if (e.status !== 409 || !e.data || e.data.problem !== 'open_rolls') throw e;
    const r = e.data.open_rolls, n = r.length, list = rangesText(r);
    if (!await ask({title: `${n === 1 ? 'Roll ' + list + ' is' : n + ' rolls are'} not done yet`,
      text: `${n === 1 ? 'Mark it' : `Mark rolls ${list}`} done and complete the job? Cancel leaves the job as it is.`, ok: 'Mark done and complete'})) return null;
    return api('/api/jobs/' + id, {method: 'PATCH', body: {status: s, operator: who, finish_rolls: true}});
  }
}
async function setStatus(s, btn) {
  let who = ''; const at = btn && btn.getBoundingClientRect();
  if (s === 'Complete') { who = await askName('Who is completing this job?', `${CURRENT.job.customer}, ticket ${CURRENT.job.job_ticket || CURRENT.job.job_number}`); if (!who) { openJob(CURRENT.job.id); return; } }
  try { if (!await patchStatus(CURRENT.job.id, s, who)) { openJob(CURRENT.job.id); return; }
    toast(`Status set to ${s}`); if (s === 'Complete') jmConfetti(at); openJob(CURRENT.job.id); refreshList(); }
  catch (e) { toast(e.message, true); }
}
async function archiveJob(undo) {
  try {
    await api(`/api/jobs/${CURRENT.job.id}/archive`, {method: 'POST', body: {undo}});
    toast(undo ? 'Moved back to jobs' : 'Archived'); closeDrawer(); AR_META = null; refreshList();
  } catch (e) { toast(e.message, true); }
}
async function deleteJob() {
  const j = CURRENT.job;
  if (!await ask({title: `Delete the record for ${j.job_number}?`, text: 'The folder on Z: and the serial range stay as they are. The serials will not be reused.', ok: 'Delete record', danger: true})) return;
  try { await api('/api/jobs/' + j.id, {method: 'DELETE'}); toast(`${j.job_number} deleted`); closeDrawer(); refreshList(); }
  catch (e) { toast(e.message, true); }
}
async function openFolder(id, path) {
  id = id || CURRENT.job.id; path = path || CURRENT.job.folder_path;
  try { await api(`/api/jobs/${id}/open-folder`, {method: 'POST'}); return; }   // works on the host PC
  catch (e) { if (e.status !== 403) return toast(e.message, true); }
  if (localStorage.getItem('jm_helper') === '1') {
    const hex = [...path].map(c => c.charCodeAt(0).toString(16).padStart(4, '0')).join('');
    window.location.href = 'jobmanager://open/' + hex;
    toast('Opening the folder… If nothing happens, run the Open folder setup again in Settings.');
  } else {
    await copyText(path);
    toast('Folder path copied. Paste it into File Explorer, or set up Open folder for this PC in Settings.');
  }
}
async function copyPath() { await copyText(CURRENT.job.folder_path); toast('Folder path copied. Paste it into File Explorer.'); }
async function regenerate(btn) {
  btn.disabled = true;
  try { await api(`/api/jobs/${CURRENT.job.id}/regenerate`, {method: 'POST'}); toast('Checklist and QC sheet rewritten'); openJob(CURRENT.job.id); }
  catch (e) { toast(e.message, true); btn.disabled = false; }
}
function refreshList() {
  if ($('#v-jobs').classList.contains('on')) { loadJobs(); loadFeed(); loadPriority(); }
  else if ($('#v-archive').classList.contains('on')) loadArchive();
  else if ($('#v-rolls').classList.contains('on')) loadFloor();
}

/* ───────────────────────── edit ───────────────────────── */
const EDIT_FIELDS = ['job_ticket', 'customer', 'due_date', 'label_size', 'inlay_type', 'part_number', 'ribbon', 'po_number', 'notes'];
let E_DUE = '';                                              // due date as the form opened: only sent when changed, so saving another field can't clear it
function openEdit() {
  const j = CURRENT.job; $('#e-title').textContent = 'Edit ' + j.job_number;
  EDIT_FIELDS.forEach(f => $('#e-' + f).value = (f === 'ribbon' ? j.ribbon_text : j[f]) || ''); $('#e-title_').value = j.title || ''; $('#e-msg').textContent = '';
  $('#e-due_date').value = E_DUE = dueIso(j.due_date || '') || '';   // a date box is blank for "10/31/26"; it needs YYYY-MM-DD
  setRibbonFields('e', j.material, j.ribbon_color);
  openOv('ov-edit');
}
async function saveEdit(btn) {
  const body = {title: $('#e-title_').value}; EDIT_FIELDS.forEach(f => body[f] = $('#e-' + f).value);
  if (body.due_date === E_DUE) delete body.due_date;
  body.material = $('#e-material').value; body.ribbon_color = $('#e-colored').checked ? $('#e-rcolor').value.trim() : '';
  if ($('#e-colored').checked && !body.ribbon_color) return $('#e-msg').textContent = 'Pick the colored ribbon, or untick Colored ribbon';
  btn.disabled = true;
  try { await api('/api/jobs/' + CURRENT.job.id, {method: 'PATCH', body}); closeOv('ov-edit'); toast('Changes saved'); openJob(CURRENT.job.id); refreshList(); }
  catch (e) { $('#e-msg').textContent = e.message; } finally { btn.disabled = false; }
}

/* ───────────────────────── add data to an existing job ───────────────────────── */
let AD_TIMER = null, AD_OK = false;
function openAddData() {
  const j = CURRENT.job;
  $('#ad-title').textContent = 'Add data to ' + (j.job_ticket || j.job_number);
  $('#ad-intro').textContent = j.upc ? 'More labels for this job get new serials for UPC ' + j.upc + ', new rolls after the existing ones and new data files. Existing files and rolls are not changed.'
    : 'More labels for this job get new numbers, new rolls after the existing ones and new data files. Existing files and rolls are not changed.';
  $('#ad-qty').value = ''; $('#ad-reason').value = ''; $('#ad-msg').textContent = ''; $('#ad-preview').textContent = 'Enter how many labels to add.';
  $('#ad-ok').disabled = true; AD_OK = false; openOv('ov-add'); setTimeout(() => $('#ad-qty').focus(), 30);
}
function adQty() { return parseInt(($('#ad-qty').value || '').replace(/[^\d]/g, ''), 10) || 0; }
$('#ad-qty').addEventListener('input', () => {
  clearTimeout(AD_TIMER); AD_OK = false; $('#ad-ok').disabled = true; $('#ad-msg').textContent = '';
  const q = adQty(); if (!q) { $('#ad-preview').textContent = 'Enter how many labels to add.'; return; }
  $('#ad-preview').textContent = 'Checking…';
  AD_TIMER = setTimeout(async () => {
    try {
      const p = await api('/api/jobs/' + CURRENT.job.id + '/additions', {method: 'POST', body: {quantity: q, preview: true}});
      if (adQty() !== q) return;
      $('#ad-preview').innerHTML = `<span style="font-weight:600">${fmt(q)} labels</span> will be added. New total ${fmt(p.new_total)}.<br>` +
        (p.serial_start ? `Serials <span class="data">${fmt(p.serial_start)} – ${fmt(p.serial_end)}</span><br>` : 'No serials for this job type.<br>') +
        (p.rolls ? `Rolls ${p.first_roll}–${p.last_roll} (${p.rolls})<br>` : 'No rolls (this job has no labels per roll).<br>') +
        `Files: <span class="data">${p.files.map(esc).join(', ')}</span><br><small>Serials are only taken when you confirm. Another job may take them first, and then the next free range is used.</small>`;
      AD_OK = true; $('#ad-ok').disabled = false;
    } catch (e) { $('#ad-preview').textContent = ''; $('#ad-msg').textContent = e.message; }
  }, 350);
});
async function submitAddData(btn) {
  const q = adQty(); if (!AD_OK || !q) return;
  const who = await askName('Who is adding this data?', fmt(q) + ' more labels for ' + (CURRENT.job.job_ticket || CURRENT.job.job_number));
  if (!who) return;
  btn.disabled = true; $('#ad-msg').textContent = '';
  try {
    const r = await api('/api/jobs/' + CURRENT.job.id + '/additions', {method: 'POST', body: {quantity: q, reason: $('#ad-reason').value, added_by: who}});
    closeOv('ov-add');
    toast(`Added ${fmt(q)} labels` + (r.addition.serial_start ? `, serials ${fmt(r.addition.serial_start)}–${fmt(r.addition.serial_end)}` : '') + (r.warnings && r.warnings.length ? '. ' + r.warnings[0] : ''));
    openJob(CURRENT.job.id, true); refreshList();
    if (typeof WORK !== 'undefined' && WORK && WORK.job.id === CURRENT.job.id) openWork(CURRENT.job.id, true);
  } catch (e) { $('#ad-msg').textContent = e.message; btn.disabled = false; }
}

/* ───────────────────────── modals ───────────────────────── */
const OV_FROM = {};                                       // what had the focus before each dialog opened, to go back to it
function openOv(id) {
  const o = $('#' + id);
  if (!o.classList.contains('on')) OV_FROM[id] = document.activeElement;
  o.classList.add('on');
}
const stc = s => 'st-' + String(s || '').toLowerCase().replace(/\s+/g, '-');
const isDone = r => r.status === 'complete' || r.status === 'verified';
const isRunning = r => r.status === 'running';
function closeOv(id) {
  $('#' + id).classList.remove('on');
  const el = OV_FROM[id]; delete OV_FROM[id];
  if (el && el !== document.body && document.contains(el) && el.offsetParent) el.focus({preventScroll: true});
}
const topOv = () => [...document.querySelectorAll('.ov.on')].pop();
/* The app's own question box, used for every "are you sure" and small form. Resolves true (OK) or false.
   text or html: what it says. No ok text: a message with one button. danger: a red button, and Cancel has the focus.
   run: what OK does; if it fails, the message shows in the box and nothing typed is lost. */
let ASK = null;
function ask({title, text = '', html = '', ok = '', cancel = 'Cancel', danger = false, run = null}) {
  if (ASK) askDone(false);
  return new Promise(resolve => {
    ASK = {resolve, run};
    $('#ask-title').textContent = title; $('#ask-msg').textContent = '';
    $('#ask-body').innerHTML = html || (text ? `<p>${esc(text)}</p>` : ''); $('#ask-body').hidden = !(html || text);
    const yes = $('#ask-ok'), no = $('#ask-cancel');
    yes.textContent = ok || 'OK'; yes.hidden = !ok; yes.disabled = false; yes.className = 'btn ' + (danger ? 'danger' : 'primary'); no.textContent = cancel;
    openOv('ov-ask');
    setTimeout(() => (html && run && $('#ask-body').querySelector('input,select,textarea') || (ok && !danger ? yes : no)).focus(), 30);
  });
}
function askDone(ok) { const a = ASK; ASK = null; closeOv('ov-ask'); if (a) a.resolve(ok); }
$('#ask-cancel').onclick = () => askDone(false);
$('#ask-ok').onclick = async () => {
  const a = ASK; if (!a) return;
  if (!a.run) return askDone(true);
  $('#ask-ok').disabled = true; $('#ask-msg').textContent = '';
  try { await a.run(); if (ASK === a) askDone(true); }
  catch (e) { if (ASK === a) $('#ask-msg').textContent = e.message; }
  finally { $('#ask-ok').disabled = false; }
};
/* Tab stays inside the open dialog. */
document.addEventListener('keydown', e => {
  const o = e.key === 'Tab' && topOv(); if (!o) return;
  const f = [...o.querySelectorAll('button,input,select,textarea,a[href],summary,[tabindex="0"]')].filter(x => !x.disabled && x.offsetParent);
  if (!f.length) return;
  const first = f[0], last = f[f.length - 1], at = document.activeElement;
  if (!o.contains(at) || (e.shiftKey ? at === first : at === last)) { e.preventDefault(); (e.shiftKey ? last : first).focus(); }
});
document.addEventListener('keydown', e => {
  if (e.key !== 'Escape') return;
  const open = topOv();
  if (open) { if (open.id === 'ov-name') nmDone(false); else if (open.id === 'ov-ask') askDone(false); else closeOv(open.id); return; }
  const more = $('#jm-more');
  if (more && more.open) { more.open = false; more.querySelector('summary').focus(); return; }
  if (jobOpen()) closeDrawer();
});

/* ───────────────────────── new job ───────────────────────── */
const N = id => $('#n-' + id);
let N_TEMPLATE = null, N_UPC_INFO = null, N_TMANUAL = false, N_MATCH = null, N_LAST_UPC = '', N_START_UPC = '';
/* Optional start serial: only for a UPC that ran before this app, or to skip ahead. Forward-only. */
function startValue() { return N_SMODE === 'manual' ? +(N('start').value.replace(/[^\d]/g, '')) || 0 : 0; }
/* The operator must say whether serials are automatic or specified by them; nothing is assumed. */
let N_SMODE = '';
function setSerialMode(m) {
  N_SMODE = m;
  document.querySelectorAll('#n-smode button').forEach(b => { const on = b.dataset.m === m; b.classList.toggle('on', on); b.setAttribute('aria-checked', on); });
  $('#n-start-row').hidden = m !== 'manual';
  if (m === 'manual') { N('start').focus(); startHint(); } else N('start').value = '';
  smodeHint(); updateSummary();
}
function smodeHint() {
  const h = $('#n-smode-hint'), d = N_UPC_INFO;
  h.style.color = '';
  h.textContent = !N_SMODE ? 'Choose how this job gets its serials.'
    : N_SMODE === 'auto' ? (d && d.valid ? `Uses the next free serial, ${fmt(d.next_start)}.` : 'Uses the next free serial for this UPC.')
    : 'Type the first serial. The whole range must be unused.';
}
document.querySelectorAll('#n-smode button').forEach(b => b.onclick = () => setSerialMode(b.dataset.m));
function startProblem() {
  if (N_SMODE === 'manual' && !N('start').value.trim()) return 'Enter the start serial, or choose Automatic';
  const v = startValue(); if (!N('start').value.trim()) return null;
  if (!N_UPC_INFO || !N_UPC_INFO.valid) return 'Enter a valid UPC first';
  if (v + prodQty(N('qty').value, N('ov').value) > 2 ** 38) return 'Too large for an EPC serial';
  if (N_RANGE.key === rangeKey() && N_RANGE.msg) return N_RANGE.msg;     // the server said part of this range was used before
  return null;
}
/* A typed start may be anywhere. The only rule: none of its serials were used before for this UPC. */
let N_RANGE = {key: '', msg: ''};
const rangeKey = () => `${N('upc').value.trim()}|${startValue()}|${prodQty(N('qty').value, N('ov').value)}`;
const checkRange = debounce(async () => {
  const key = rangeKey(), qty = prodQty(N('qty').value, N('ov').value);
  if (N_SMODE !== 'manual' || !startValue() || !qty || !N_UPC_INFO || !N_UPC_INFO.valid) { N_RANGE = {key: '', msg: ''}; return startHint(); }
  try {
    const r = await api(`/api/upc/${N('upc').value.trim()}/range?start=${startValue()}&qty=${qty}`);
    if (key !== rangeKey()) return;                                      // typed on since
    N_RANGE = {key, msg: r.ok ? '' : `Already used for this UPC: ${r.conflicts.slice(0, 3).map(c => `${c.job_number} (${fmt(c.start)} – ${fmt(c.end)})`).join(', ')}`};
  } catch (_) { N_RANGE = {key: '', msg: ''}; }
  startHint(); updateSummary();
}, 300);
function toggleStart() { setSerialMode('manual'); }
function startHint() {
  const h = $('#n-start-hint'), p = startProblem(), d = N_UPC_INFO;
  h.style.color = p ? 'var(--red)' : '';
  h.textContent = p || (d ? `Any start works if none of its serials were used before for this UPC. The next unused serial after the last run is ${fmt(d.next_start)}.` : '');
}
N('start').addEventListener('input', () => {
  const raw = N('start').value.replace(/[^\d]/g, ''); N('start').value = raw ? Number(raw).toLocaleString('en-US') : '';
  startHint(); updateSummary(); checkRange();
});
let N_TYPE = 'standard';
function setJobType(t) {
  N_TYPE = t; if (typeof runProofCheck === 'function') runProofCheck();
  document.querySelectorAll('#n-type button').forEach(b => { const on = b.dataset.t === t; b.classList.toggle('on', on); b.setAttribute('aria-checked', on); });
  const std = t === 'standard';
  $('#n-std').hidden = !std; $('#n-attach-row').hidden = std; $('#n-go2').hidden = std;
  if (std) N('sheet').value = '';
  else if (N_SHEET_AUTO && !N('sheet').value) N('sheet').value = sheetForCustomer();
  sheetChanged();
  $('#n-type-note').textContent = std ? '' : 'Folder, checklist, template and rolls. No serials or encoding database.';
  if (!std) { N('upc').value = ''; setSerialMode(''); checkNewUpc(); }
  updateSummary(); runMatch();
}
/* Customer data sheets. The sheet picker always shows on Special jobs. Typing a customer that has a sheet (GO2, CDO,
   any capitalization) switches to Special and selects that customer's sheet. */
const sheetDefs = () => (META && META.data_sheets) || [];
const sheetForCustomer = () => { const n = N('customer').value.trim().toLowerCase(); const d = sheetDefs().find(x => x.customer.toLowerCase() === n); return d ? d.key : ''; };
const sheetDef = k => sheetDefs().find(x => x.key === k);
const seqNext = k => ((META && META.seq_next) || {})[k] || 0;
let N_SHEET_AUTO = '', N_AUTO_SPECIAL = false;
function fillSheetOptions() {
  N('sheet').innerHTML = sheetDefs().map(d => `<option value="${esc(d.key)}">${esc(d.label)}</option>`).join('') + '<option value="">None</option>';
}
function syncSheet() {
  const want = sheetForCustomer();
  if (want && want !== N_SHEET_AUTO) {
    if (N_TYPE === 'standard' && !N('upc').value.trim()) { setJobType('special'); N_AUTO_SPECIAL = true; }
    N_SHEET_AUTO = want;
    if (N_TYPE === 'special') N('sheet').value = want;
  } else if (!want && N_SHEET_AUTO) {
    if (N('sheet').value === N_SHEET_AUTO) N('sheet').value = '';
    N_SHEET_AUTO = '';
    if (N_AUTO_SPECIAL && N_TYPE === 'special') setJobType('standard');
    N_AUTO_SPECIAL = false;
  }
  sheetChanged();
}
function sheetProblem() {
  const k = N('sheet').value, d = sheetDef(k); if (!d) return '';
  const cust = N('customer').value.trim();
  return cust.toLowerCase() === d.customer.toLowerCase() ? '' : `This sheet is only for customer ${d.customer}. Change the customer to ${d.customer} or choose None.`;
}
function sheetChanged() {
  const v = N('sheet').value, d = sheetDef(v), prob = sheetProblem();
  $('#n-qtydb-wrap').style.visibility = (N_TYPE === 'standard' || v) ? '' : 'hidden';
  $('#n-sheet-hint').style.color = prob ? 'var(--red)' : '';
  $('#n-sheet-hint').textContent = prob || (!d ? 'No data sheet will be written for this job.'
    : d.sequential ? `Serial counts up in one running series and is never reused. ${d.epc_note}. Next free serial: ${fmt(seqNext(v))}.`
    : 'Every EPC starts with E2004 and is unique. The numbers are written as fixed values and never change.');
  updateSummary();
}
N('sheet').addEventListener('change', sheetChanged);
N('customer').addEventListener('input', syncSheet);
N('customer').addEventListener('change', syncSheet);
document.querySelectorAll('#n-type button').forEach(b => b.onclick = () => { N_AUTO_SPECIAL = false; setJobType(b.dataset.t); });
/* new-job-logic:start */
/* New job window: the totals strip, the required fields and the template folder names (tests/new_job_test.js). */
const NJ_LABELS = {customer: 'Customer', title: 'Item / description', upc: 'UPC', qty: 'Quantity', by: 'Your name'};
function njProblems(v) {
  const p = [], add = (field, msg) => p.push({field, label: NJ_LABELS[field], msg}), has = x => !!String(x || '').trim();
  if (!has(v.customer)) add('customer', 'Customer is required');
  if (!has(v.title)) add('title', 'Item / description is required');
  if (v.type === 'standard' && !has(v.upc)) add('upc', 'A standard job needs a UPC. Choose Special for jobs without one.');
  if (has(v.upc) && !has(v.qty)) add('qty', 'Quantity is required when there is a UPC');
  else if (has(v.sheet) && !has(v.qty)) add('qty', 'Quantity is required for a data sheet');
  if (!has(v.by)) add('by', 'Pick your name');
  return p;
}
function njAttention(p) {
  return p.length ? `${p.length} field${p.length > 1 ? 's need' : ' needs'} attention: ${p.map(x => x.label).join(', ')}` : '';
}
function tplWhere(path) {   // the last two folder names; the full path is the row's hover tip
  const sep = path.includes('\\') ? '\\' : '/', parts = path.split(sep).slice(0, -1).filter(Boolean);
  return parts.slice(-2).join(` ${sep} `);
}
function njNames(me, saved, recent) {   // this PC's name, then the saved names, then recently used ones
  const seen = new Set(), out = [];
  [me, ...saved, ...recent].forEach(x => {
    const n = String(x || '').trim(), k = n.toLowerCase();
    if (n && !seen.has(k)) { seen.add(k); out.push(n); }
  });
  return out;
}
function fillPartList(m) {   // Item code choices: the stock list only (codes typed on earlier jobs are not offered; any code can still be typed)
  $('#dl-parts').innerHTML = (m.stock || []).map(t => `<option value="${esc(t.part)}"${t.size && t.inlay ? ` label="${esc(t.size + ' · ' + t.inlay)}"` : ''}>`).join('');
}
function comboMatches(opts, q, max = 200) {   // in-app dropdown: what starts with the typed text first, then what contains it
  const k = String(q || '').trim().toLowerCase();
  if (!k) return opts.slice(0, max);
  const starts = [], has = [];
  opts.forEach(o => { const v = o.value.toLowerCase(), i = v.indexOf(k);
    if (i === 0) starts.push(o); else if (i > 0 || (o.label || '').toLowerCase().includes(k)) has.push(o); });
  return starts.concat(has).slice(0, max);
}
/* new-job-logic:end */
/* In-app dropdown for a typed field with suggestions. The <datalist> stays the source of the choices (the code that
   fills it is unchanged); the input loses its list attribute so the browser's own popup never shows. */
const COMBO = {pop: null, input: null, items: [], act: -1};
function comboPop() {
  if (COMBO.pop) return COMBO.pop;
  const p = COMBO.pop = document.createElement('div');
  p.className = 'combo-pop'; p.id = 'combo-pop'; p.setAttribute('role', 'listbox');
  p.addEventListener('mousedown', e => e.preventDefault());   // keep focus in the input
  p.addEventListener('click', e => { const o = e.target.closest('[role=option]'); if (o) comboPick(+o.dataset.i); });
  document.body.appendChild(p);
  window.addEventListener('resize', comboClose);
  document.addEventListener('scroll', e => { if (COMBO.input && !p.contains(e.target)) comboPlace(); }, true);
  return p;
}
function comboOpts(inp) { const dl = document.getElementById(inp.dataset.combo); return dl ? [...dl.options].map(o => ({value: o.value, label: o.label !== o.value ? o.label : ''})) : []; }
function comboPlace() {
  const r = COMBO.input.getBoundingClientRect(), p = COMBO.pop, below = innerHeight - r.bottom;
  p.style.left = r.left + 'px'; p.style.minWidth = r.width + 'px'; p.style.maxWidth = Math.max(r.width, 360) + 'px';
  if (below < 200 && r.top > below) { p.style.top = ''; p.style.bottom = (innerHeight - r.top + 3) + 'px'; }
  else { p.style.bottom = ''; p.style.top = (r.bottom + 3) + 'px'; }
}
function comboOpen(inp, all) {
  const p = comboPop(), q = inp.value, opts = comboOpts(inp);
  COMBO.input = inp; COMBO.items = comboMatches(opts, all ? '' : q);
  const cur = q.trim().toLowerCase(), k = all ? '' : cur;
  const mark = v => { const i = k ? v.toLowerCase().indexOf(k) : -1;
    return i < 0 ? esc(v) : esc(v.slice(0, i)) + '<b>' + esc(v.slice(i, i + k.length)) + '</b>' + esc(v.slice(i + k.length)); };
  if (!COMBO.items.length) return comboClose();   // nothing matches: what was typed is kept, as before
  p.innerHTML = COMBO.items.map((o, i) => `<div role="option" id="combo-o${i}" data-i="${i}" aria-selected="${o.value.toLowerCase() === cur}">`
    + `<span>${mark(o.value)}</span>${o.label ? `<small>${esc(o.label)}</small>` : ''}</div>`).join('');
  COMBO.act = -1; inp.setAttribute('aria-expanded', 'true');
  p.classList.add('on'); comboPlace();
  const sel = p.querySelector('[aria-selected=true]'); if (sel) { comboAct(+sel.dataset.i); }
}
function comboClose() {
  if (!COMBO.pop) return;
  COMBO.pop.classList.remove('on');
  if (COMBO.input) { COMBO.input.setAttribute('aria-expanded', 'false'); COMBO.input.removeAttribute('aria-activedescendant'); }
  COMBO.input = null; COMBO.act = -1;
}
function comboAct(i) {
  const os = COMBO.pop.querySelectorAll('[role=option]'); if (!os.length) return;
  COMBO.act = (i + os.length) % os.length;
  os.forEach((o, j) => o.classList.toggle('act', j === COMBO.act));
  os[COMBO.act].scrollIntoView({block: 'nearest'});
  COMBO.input.setAttribute('aria-activedescendant', os[COMBO.act].id);
}
function comboPick(i) {
  const inp = COMBO.input, o = COMBO.items[i]; if (!inp || !o) return;
  inp.value = o.value; comboClose();
  inp.dispatchEvent(new Event('input', {bubbles: true})); inp.dispatchEvent(new Event('change', {bubbles: true}));
}
function comboAttach(inp) {
  const id = inp.getAttribute('list'); if (!id) return;
  inp.dataset.combo = id; inp.removeAttribute('list'); inp.classList.add('combo-in');
  inp.setAttribute('autocomplete', 'off'); inp.setAttribute('role', 'combobox');
  inp.setAttribute('aria-autocomplete', 'list'); inp.setAttribute('aria-expanded', 'false'); inp.setAttribute('aria-controls', 'combo-pop');
  inp.addEventListener('mousedown', () => { if (COMBO.input === inp) comboClose(); else comboOpen(inp, true); });
  inp.addEventListener('input', e => { if (e.isTrusted) comboOpen(inp); });
  inp.addEventListener('blur', () => { if (COMBO.input === inp) comboClose(); });
  inp.addEventListener('keydown', e => {
    const open = COMBO.input === inp;
    if (e.key === 'ArrowDown' || e.key === 'ArrowUp') {
      e.preventDefault();
      if (!open) return comboOpen(inp, e.altKey || !inp.value.trim());
      comboAct(COMBO.act < 0 && e.key === 'ArrowUp' ? -1 : COMBO.act + (e.key === 'ArrowDown' ? 1 : -1));
    } else if (e.key === 'Enter' && open && COMBO.act >= 0) { e.preventDefault(); comboPick(COMBO.act); }
    else if (e.key === 'Escape' && open) { e.stopPropagation(); comboClose(); }
    else if (e.key === 'Tab' && open) comboClose();
  });
}
document.querySelectorAll('#ov-new input[list]').forEach(comboAttach);
/* Mark missing fields where they are; the footer counts them and each name jumps to its field. */
let NJ_PROB = [];
function njFooter() {
  const m = $('#n-msg'), t = njAttention(NJ_PROB);
  m.innerHTML = t ? esc(t.slice(0, t.indexOf(': ') + 2)) + NJ_PROB.map(x => `<a href="#" data-f="${x.field}">${esc(x.label)}</a>`).join(', ') : '';
}
function njMark(p) {
  document.querySelectorAll('#ov-new .nj-err').forEach(e => e.remove());
  Object.keys(NJ_LABELS).forEach(f => N(f).classList.remove('bad'));
  NJ_PROB = p;
  p.forEach(x => {
    const el = N(x.field); el.classList.add('bad'); el.setAttribute('aria-invalid', 'true');
    const lab = el.closest('label.f');
    if (lab && !lab.classList.contains('foot-name')) lab.insertAdjacentHTML('beforeend', `<div class="fieldmsg bad nj-err" data-for="${x.field}">${esc(x.msg)}</div>`);
  });
  njFooter();
}
function njClear(f) {
  if (!NJ_PROB.some(x => x.field === f)) return;
  N(f).classList.remove('bad'); N(f).removeAttribute('aria-invalid');
  document.querySelectorAll(`#ov-new .nj-err[data-for="${f}"]`).forEach(e => e.remove());
  NJ_PROB = NJ_PROB.filter(x => x.field !== f); njFooter();
}
/* Your name is picked from the saved names; "Add name" asks once and keeps it on this PC. */
function njFillNames(sel = N('by')) {
  // Settings -> Encoder names is the team's list. Names from the activity log (anything typed in a "who" box) are only
  // offered while that list is empty, so a typo or test entry never shows up here once the team's names are set.
  const saved = (META.settings.encoders || '').split('\n').filter(x => x.trim());
  const names = njNames(operator(), saved, saved.length ? [] : META.names || []), me = operator();
  sel.innerHTML = '<option value="" disabled hidden>Pick your name</option>' + names.map(n => `<option value="${esc(n)}">${esc(n)}</option>`).join('');
  sel.value = names.includes(me) ? me : '';
}
async function njAddName(sel) {
  const keep = sel.value, name = await askName('Add your name', 'Saved on this PC and added to the list.', '');
  njFillNames(sel); if (!name && keep) sel.value = keep;
  sel.focus();
}
$('#n-by-add').onclick = async () => { await njAddName(N('by')); if (N('by').value) njClear('by'); };
$('#b-by-add').onclick = async () => { await njAddName($('#b-by')); if ($('#b-by').value) $('#b-msg').textContent = ''; };
/* ───────────────────────── ribbon (rules live in ribbon.py; the server sends job.ribbon) ───────────────────────── */
// Same rule as ribbon.py, only for the live preview while a form is being filled in.
function ribbonFor(material, size, color) {
  const m = (META.materials || []).find(x => x.name === material);
  color = (color || '').trim();
  if (!m && !color) return null;
  const n = (String(size || '').match(/\d+(?:\.\d+)?|\.\d+/) || [])[0], lw = n && +n > 0 ? +n : null;
  if (color) {
    const c = (META.colored_ribbons || []).find(x => x.name.toLowerCase() === color.toLowerCase());
    return {code: c ? c.name : color, width: c ? c.width : null, color: c ? c.color : color, colored: true, material: m ? m.name : null,
            too_narrow: !!(c && lw && lw > c.inches)};
  }
  const width = lw ? META.ribbon_widths[lw <= META.ribbon_narrow_max ? 0 : 1] : null;
  return {code: m.ribbon, width, color: null, colored: false, material: m.name};
}
// Same arithmetic as ribbon.estimate (ribbon.py), for the New Job preview.
function ribbonUse(r, size, labels, hangtag) {
  const n = String(size || '').match(/\d+(?:\.\d+)?|\.\d+/g) || [], len = n.length > 1 ? +n[1] : 0;
  const st = META.settings || {};
  if (!r || !len || !(labels > 0)) return null;
  const m = r.colored && /x\s*(\d+(?:\.\d+)?)\s*m\b/i.exec(r.code || '');
  const rollM = m ? +m[1] : +(st.ribbon_roll_m || 450);
  const metres = labels * (len + (hangtag ? 0 : (+st.ribbon_gap_in || 0))) * 0.0254 * (1 + (+st.ribbon_waste_pct || 0) / 100);
  const rolls = metres / rollM;
  return {hangtag: !!hangtag, rolls: rolls.toFixed(2), pull: Math.max(1, Math.ceil(Math.round(rolls * 1000) / 1000)), metres: Math.round(metres), roll_m: rollM};
}
function ribbonHtml(r) {
  if (!r) return '';
  if (typeof r === 'string') return `<b class="data">${esc(r)}</b>`;
  if (r.colored) return `<b class="data">${esc(r.code)}</b> <span class="rb-color">${esc(r.color && r.color !== r.code ? r.color : 'Colored')}</span>`
    + (r.too_narrow ? ` <span class="rb-warn">Label is wider than this ${esc(r.width)} ribbon</span>` : '');
  return `<b class="data">${esc(r.code)}</b> ${r.width ? `<b>${esc(r.width)}</b> ribbon` : 'ribbon <span class="rb-miss">(add the label size for the width)</span>'}`;
}
function colorToggle(p) {
  const on = $('#' + p + '-colored').checked, inp = $('#' + p + '-rcolor');
  if (p !== 'n') inp.hidden = !on;
  if (on) inp.focus(); else inp.value = '';
  ribbonPreview(p);
}
// New Job: Standard / Colored ribbon choice (the hidden n-colored box keeps the shared code working)
function setRibbonKind(p, colored, quiet) {   // New job has no toggle: picking a colored ribbon is what makes it colored
  $('#' + p + '-colored').checked = colored;
  if (!colored) $('#' + p + '-rcolor').value = ''; else if (!quiet) $('#' + p + '-rcolor').focus();
  ribbonPreview(p);
}
$('#n-rcolor').addEventListener('change', () => { $('#n-colored').checked = !!$('#n-rcolor').value; });
// What the job's approved proof says (from /api/upc), and whether the ribbon picked matches it.
let N_PROOF = null;
function proofRibbonCheck() {
  const out = $('#n-ribbon-proof'), pr = N_PROOF;
  if (!out) return;
  if (!pr) { out.innerHTML = ''; return; }
  const picked = N('colored').checked ? N('rcolor').value : '';
  const wantCol = !!pr.ribbon_color, src = `Proof ${esc(pr.id)}`;
  if (!wantCol) out.innerHTML = picked ? `<span class="rb-warn">${src} prints with the standard ribbon, not a colored one.</span>` : `<span class="rb-ok">✓ ${src}: standard ribbon.</span>`;
  else if (!pr.ribbon) out.innerHTML = `<span class="rb-warn">${src} calls for ${esc(pr.ribbon_color)}, which isn't a stocked colored ribbon.</span>`;
  else if (picked === pr.ribbon) out.innerHTML = `<span class="rb-ok">✓ Matches ${src}: ${esc(pr.ribbon_color)}.</span>`;
  else out.innerHTML = `<span class="rb-warn">${src} calls for the ${esc(pr.ribbon_color)} colored ribbon.</span> <a onclick="useProofRibbon()">Use ${esc(pr.ribbon_color)}</a>`;
}
function useProofRibbon() {
  if (!N_PROOF) return;
  if (N_PROOF.ribbon) { setRibbonKind('n', true, true); N('rcolor').value = N_PROOF.ribbon; } else setRibbonKind('n', false);
  ribbonPreview('n');
}
/* New job asks for the ribbon once: Automatic (from the material and label size), one of the stocked colored
   ribbons, or Other (type it). The hidden colored-ribbon list and the name box behind it keep the shared code working. */
let N_RIB_OTHER = false;
function syncRibbonPick() {
  const sel = $('#n-rpick'); if (!sel) return;
  const auto = ribbonFor(N('material').value, N('size').value, '');
  const colors = [...N('rcolor').options].filter(o => o.value);
  sel.innerHTML = `<option value="">Automatic${auto ? ': ' + esc(auto.code) + (auto.width ? ' ' + esc(auto.width) : '') : ' (from material)'}</option>`
    + colors.map(o => `<option value="c:${esc(o.value)}">${esc(o.textContent)}</option>`).join('')
    + '<option value="other">Other (type it)</option>';
  const typed = N('ribbon').value.trim();
  N_RIB_OTHER = N_RIB_OTHER || !!typed;
  sel.value = N('colored').checked && N('rcolor').value ? 'c:' + N('rcolor').value : N_RIB_OTHER ? 'other' : '';
  $('#n-ribbon-wrap').hidden = sel.value !== 'other';
}
$('#n-rpick').addEventListener('change', () => {
  const v = $('#n-rpick').value;
  N_RIB_OTHER = v === 'other';
  if (v !== 'other') N('ribbon').value = '';
  N('rcolor').value = v.startsWith('c:') ? v.slice(2) : ''; N('colored').checked = v.startsWith('c:');
  ribbonPreview('n');
  if (v === 'other') N('ribbon').focus();
});
function ribbonPreview(p) {
  const size = p === 'n' ? N('size').value : $('#e-label_size').value;
  if (p === 'n') { proofRibbonCheck(); syncRibbonPick(); }
  let r = ribbonFor($('#' + p + '-material').value, size, $('#' + p + '-colored').checked ? $('#' + p + '-rcolor').value : '');
  const typed = $('#' + p + '-ribbon').value.trim();
  $('#' + p + '-ribbon').placeholder = r ? 'Automatic: ' + r.code : 'Automatic';
  if (typed) {
    const n = (String(size || '').match(/\d+(?:\.\d+)?|\.\d+/) || [])[0], lw = n && +n > 0 ? +n : null;
    r = {code: typed, width: r ? r.width : (lw ? META.ribbon_widths[lw <= META.ribbon_narrow_max ? 0 : 1] : null),
         colored: !!(r && r.colored), color: r && r.color, too_narrow: !!(r && r.too_narrow)};
  }
  const use = p === 'n' && r ? ribbonUse(r, size, prodQty(N('qty').value, N('ov').value), /hang[\s_-]*tags?\b/i.test(N('title').value + ' ' + N('part').value)) : null;
  $('#' + p + '-rcall').innerHTML = r ? 'Ribbon: ' + ribbonHtml(r)
    + (use ? ` \u00b7 <span title="${fmt(use.metres)} m of ${use.roll_m} m rolls${use.hangtag ? ', hang tags: no gap' : ''}">~${use.rolls} rolls, pull <b>${use.pull}</b></span>` : '') : '<span class="rb-miss">Pick the material to see the ribbon.</span>';
}
function setRibbonFields(p, material, color) {
  $('#' + p + '-material').value = material || ''; $('#' + p + '-colored').checked = !!color;
  const sel = $('#' + p + '-rcolor');
  sel.querySelectorAll('option[data-old]').forEach(o => o.remove());
  if (color && ![...sel.options].some(o => o.value === color))           // a name saved before the pick list existed
    sel.insertAdjacentHTML('beforeend', `<option data-old value="${esc(color)}">${esc(color)}</option>`);
  sel.value = color || ''; if (p !== 'n') sel.hidden = !color; ribbonPreview(p);
}
['n-size', 'n-material', 'n-rcolor', 'n-ribbon', 'n-title', 'n-part'].forEach(id => ['input', 'change'].forEach(ev => $('#' + id).addEventListener(ev, () => ribbonPreview('n'))));
['e-label_size', 'e-material', 'e-rcolor', 'e-ribbon'].forEach(id => ['input', 'change'].forEach(ev => $('#' + id).addEventListener(ev, () => ribbonPreview('e'))));

function openNewJob() {
  ['ticket', 'due', 'customer', 'title', 'size', 'inlay', 'part', 'ribbon', 'po', 'notes', 'upc', 'qty', 'lpr', 'qtydb', 'tq', 'start'].forEach(k => N(k).value = '');
  N_RIB_OTHER = false;
  N_STOCK = null; N_STOCK_FILLED = {size: '', inlay: ''}; $('#n-part-msg').textContent = ''; $('#n-part-msg').className = 'fieldmsg stockmsg';
  N_PROOF = null; setRibbonFields('n', '', ''); setRibbonKind('n', false, true);
  fillSheetOptions(); N('sheet').value = ''; N_SHEET_AUTO = ''; N_AUTO_SPECIAL = false;
  N('ov').value = META.settings.default_overage_pct && +META.settings.default_overage_pct ? META.settings.default_overage_pct : '';
  N_TEMPLATE = null; N_UPC_INFO = null; N_TMANUAL = false; N_MATCH = null; N_LAST_UPC = ''; N_START_UPC = ''; N_PROOF_Q = ''; $('#n-proof').hidden = true; $('#n-proof').innerHTML = ''; setSerialMode(''); $('#n-msg').textContent = ''; $('#n-upc-msg').textContent = ''; N('upc').classList.remove('bad');
  njMark([]); N('files').value = ''; njFillNames(); N_TICKET_DUP = null; $('#n-ticket-msg').textContent = ''; setJobType('standard');
  renderTemplateMatch();
  updateSummary(); njPreview(); openOv('ov-new'); setTimeout(() => N('ticket').focus(), 30);
  api('/api/meta').then(m => { META.cdo_next = m.cdo_next; META.seq_next = m.seq_next; sheetChanged(); }).catch(() => {});   // the CDO series moves as jobs are made
}
function updateSummary() {   // the only total still shown is the warning about a nearly empty last DB file
  const qty = +N('qty').value || 0, per = +N('qtydb').value || 0, sd = N_TYPE === 'special' ? sheetDef(N('sheet').value) : null;
  const files = qty && ((N_TYPE === 'standard' && N('upc').value.trim()) || sd) ? dbSplit(prodQty(qty, +N('ov').value || 0), per) : null;
  const sp = $('#n-spill'), last = files && files.length > 1 ? files[files.length - 1] : 0;
  sp.textContent = last && last < per * 0.1 ? `The last DB file only holds ${fmt(last)} rows because overage pushed past ${fmt(per)}. Leave Qty per DB file blank for a single file.` : '';
  sp.hidden = !sp.textContent;
}
['qty', 'ov', 'qtydb'].forEach(k => N(k).addEventListener('input', () => { updateSummary(); ribbonPreview('n'); if (!$('#n-start-row').hidden) { startHint(); checkRange(); } }));
N('upc').addEventListener('input', debounce(checkNewUpc, 250));
async function checkNewUpc() {
  const u = N('upc').value.trim(), msg = $('#n-upc-msg'); N_UPC_INFO = null; N('upc').classList.remove('bad');
  if (u !== N_START_UPC) { N_START_UPC = u; setSerialMode(''); N_PROOF = null; proofRibbonCheck(); }   // a serial choice belongs to one UPC: ask again
  if (!u) { msg.textContent = ''; msg.className = 'fieldmsg'; updateSummary(); return; }
  const p = upcProblem(u);
  if (p) {
    if (/^\d{12}$/.test(u)) { N('upc').classList.add('bad'); msg.className = 'fieldmsg bad';
      const fixed = u.slice(0, 11) + checkDigit(u.slice(0, 11));
      msg.innerHTML = `${esc(p)}. <a onclick="N('upc').value='${fixed}';checkNewUpc()">Use ${fixed}</a>`; }
    else { msg.className = 'fieldmsg'; msg.textContent = p; }
    updateSummary(); return;
  }
  try {
    const d = await api('/api/upc/' + u + '?customer=' + encodeURIComponent(N('customer').value.trim())); N_UPC_INFO = d;
    const hadProof = N_PROOF; N_PROOF = d.proof || null;
    if (N_PROOF && (!hadProof || hadProof.id !== N_PROOF.id)) useProofRibbon();   // the proof sets the ribbon; the operator can still change it
    proofRibbonCheck();
    msg.className = 'fieldmsg ok';
    const la = d.last_alloc;
    msg.innerHTML = d.is_new ? `New UPC. Serials start at ${fmt(d.next_start)}. <a onclick="toggleStart()">Ran before this app? Set the start</a>`
      : `${d.allocations ? `Used on ${d.allocations} earlier job${d.allocations > 1 ? 's' : ''}` : 'Earlier runs are on record'}${la ? `, last ended at ${fmt(la.end)} (${esc(la.job_number)}, ${esc(la.date)})` : ''}. Next serial ${fmt(d.next_start)}. <a onclick="toggleStart()">Set a different start</a>`;
    if (d.last_job) msg.innerHTML += ` <a onclick="fillFromLast()">Fill from last job</a>`;
    startHint(); smodeHint();
  } catch (e) { msg.className = 'fieldmsg bad'; msg.textContent = e.message; }
  updateSummary();
}
function confirmOffline() {
  const v = +($('#off-start').value.replace(/[^\d]/g, '')) || 0;
  if (!v) return $('#off-msg').textContent = 'Enter a start serial';
  if (N_SMODE !== 'manual' && v < N_OFFLINE.next) return $('#off-msg').textContent = `Must be at least ${fmt(N_OFFLINE.next)}`;
  if (!$('#off-ok').checked) return $('#off-msg').textContent = 'Tick the box to confirm';
  submitNewJob(false, v);
}
function fillFromLast() {
  const l = N_UPC_INFO.last_job;
  const map = {customer: 'customer', size: 'label_size', inlay: 'inlay_type', lpr: 'lpr', title: 'title', part: 'part_number', ribbon: 'ribbon'};
  Object.entries(map).forEach(([k, f]) => { if (!N(k).value && l[f]) N(k).value = l[f]; });
  updateSummary(); runMatch(); if (N('part').value) checkStock();
}
async function searchTemplates(q, listEl, selectedId, name) {
  if (!q.trim()) { listEl.innerHTML = '<div class="none">Type to search templates.</div>'; return; }
  const d = await api('/api/templates?q=' + encodeURIComponent(q));
  listEl.innerHTML = d.templates.length ? d.templates.map(t => `<label><input type="radio" name="${name}" value="${t.id}" ${t.id === selectedId ? 'checked' : ''}>
    <span><span class="tn">${esc(t.name)}</span><small title="${esc(t.file_path)}">${esc(tplWhere(t.file_path))}</small></span></label>`).join('')
    : `<div class="none">No templates match "${esc(q)}".</div>`;
}
/* Template matching: the UPC decides, customer / size / part # break ties.
   The best match is picked automatically until the user picks one themselves. */
const runMatch = debounce(async () => {
  const upc = N('upc').value.trim();
  if (upc !== N_LAST_UPC) { N_LAST_UPC = upc; N_TMANUAL = false; }      // new UPC: let matching take over again
  const usableUpc = upc && !upcProblem(upc) ? upc : '';
  const cust = N('customer').value.trim();
  if (!usableUpc && !cust) { N_MATCH = null; if (!N_TMANUAL) N_TEMPLATE = null; return renderTemplateMatch(); }
  const qs = new URLSearchParams({upc: usableUpc, customer: cust, label_size: N('size').value.trim(), part_number: N('part').value.trim()});
  try { N_MATCH = await api('/api/templates/match?' + qs); } catch (_) { return; }
  if (!N_TMANUAL) N_TEMPLATE = N_MATCH.auto_id;
  renderTemplateMatch();
}, 250);
function renderTemplateMatch() {
  if (N('tq').value.trim()) return;                  // the user is searching; leave their results alone
  const st = $('#n-tstat'), list = $('#n-tlist'), m = N_MATCH;
  const set = (cls, txt) => { st.className = 'tstat ' + cls; st.textContent = txt; };
  njPreview();
  if (!m) { set('muted', ''); list.innerHTML = '<div class="none">Enter the UPC (or customer) and the best template is picked for you.</div>'; return; }
  const c = m.candidates, upcOk = N('upc').value.trim() && !upcProblem(N('upc').value.trim());
  if (N_TMANUAL) set(N_TEMPLATE ? 'ok' : 'muted', N_TEMPLATE ? 'Picked by you' : 'No template');
  else if (m.auto_id && m.confidence === 'upc') set('ok', 'Matched by UPC');
  else if (m.auto_id && m.confidence === 'history') set('ok', 'Used before for this UPC');
  else if (m.ambiguous) set('warn', 'More than one template has this UPC. Pick one.');
  else if (m.auto_id) set('warn', 'Best guess from customer and size. Check it.');
  else if (upcOk) set('warn', c.length ? 'No template has this UPC. Pick one or search.' : 'No template has this UPC.');
  else set('muted', c.length ? 'Pick one, or enter the UPC' : '');
  const strong = r => r.startsWith('UPC') || r.startsWith('Used before for this UPC');
  list.innerHTML = c.map(t => `<label class="${t.id === N_TEMPLATE ? 'sel' : ''}"><input type="radio" name="ntpl" value="${t.id}" ${t.id === N_TEMPLATE ? 'checked' : ''}>
      <span><span class="tn">${esc(t.file_name)}</span><span class="why">${t.reasons.map(r => `<i class="${strong(r) || r.startsWith('Newest') ? 'k' : r === 'Older version' ? 'old' : ''}">${esc(r)}</i>`).join('')}</span><small title="${esc(t.file_path)}">${esc(tplWhere(t.file_path))}</small></span></label>`).join('')
    + `<label class="${!N_TEMPLATE ? 'sel' : ''}"><input type="radio" name="ntpl" value="" ${!N_TEMPLATE ? 'checked' : ''}><span>No template</span></label>`;
}
/* The proof for this UPC, beside the template it pulls with: approved, waiting for customer approval, or none.
   Says which status the job will start in (On Hold until the proof is approved). */
let N_PROOF_Q = '';
const runProofCheck = debounce(async () => {
  const box = $('#n-proof'), upc = N('upc').value.trim();
  if (N_TYPE !== 'standard' || !upc || upcProblem(upc)) { N_PROOF_Q = ''; box.hidden = true; box.innerHTML = ''; return; }
  const qs = new URLSearchParams({upc, customer: N('customer').value.trim(), label_size: N('size').value.trim(), ticket: N('ticket').value.trim()});
  const q = qs.toString(); N_PROOF_Q = q;
  let d; try { d = await api('/api/proof-check?' + qs); } catch (_) { return; }
  if (N_PROOF_Q !== q) return;                                         // typed on since
  if (d.state === 'unknown' && !d.message) { box.hidden = true; return; }
  const title = [d.proof_id || d.hold_id, d.message].filter(Boolean).join('\n');
  const h = proofCheckHtml(d.state, title, '', d.starts ? `Job starts ${esc(d.starts)}` : '');
  box.innerHTML = h; box.hidden = false;
}, 300);
['upc', 'customer', 'size', 'ticket'].forEach(k => N(k).addEventListener('input', runProofCheck));
/* Preview label: a button that opens the picked template's picture, with its date and whether a newer file exists */
const NJ_TPL = {};
function njPreview() {
  const b = $('#n-pv-btn'); if (!b) return;
  b.disabled = !N_TEMPLATE; b.title = N_TEMPLATE ? 'See the label picture for the picked template' : 'Pick a template first';
}
async function njPreviewOpen() {
  if (!N_TEMPLATE) return;
  const id = N_TEMPLATE;
  try { NJ_TPL[id] = await api(`/api/templates/${id}`); } catch (e) { return toast(e.message, true); }
  tlShowPic(id);
}
function njUseTemplate(id) { N_TEMPLATE = id; N_TMANUAL = true; N('tq').value = ''; renderTemplateMatch(); njPreviewOpen(); }
async function tlShowPic(id) {
  const t = NJ_TPL[id] || (TL.cur && TL.cur.id === id ? TL.cur : await api(`/api/templates/${id}`).catch(() => null)); if (!t) return;
  $('#pic-title').textContent = t.name;
  const body = $('#ov-pic .pic-body');
  body.innerHTML = t.has_thumb || t.preview === 'unknown'
    ? `<img id="pic-img" src="/api/templates/${id}/thumbnail?v=${TL.v}" alt="Label preview of ${esc(t.name)}" onerror="this.outerHTML='<div class=pic-none>No picture for this template yet. Add one to the Template Pictures folder.</div>'">`
    : '<div class="pic-none">No picture for this template yet. Add one to the Template Pictures folder.</div>';
  $('#pic-sub').textContent = `Last modified ${tlDate(t.modified, true)} (${tlAge(t.modified)})`;
  const w = $('#pic-warn'), inJob = $('#ov-new').classList.contains('on') && N_TEMPLATE === id;
  w.hidden = false; w.className = 'pic-warn';
  if (t.missing) { w.classList.add('bad'); w.textContent = 'This file is no longer on disk. Pick another template or rescan.'; }
  else if (t.newer) w.innerHTML = `<span><b>Older version.</b> A newer file for this label was saved ${esc(tlDate(t.newer.modified))}: ${esc(t.newer.name)}</span>`
      + (inJob ? `<button type="button" class="btn sm primary" onclick="njUseTemplate(${t.newer.id})">Use the newest</button>` : `<button type="button" class="btn sm" onclick="closeOv('ov-pic');tlGo(${t.newer.id})">Open it</button>`);
  else if ((t.family || []).length) { w.classList.add('ok'); w.textContent = 'This is the newest file for this label.'; }
  else w.hidden = true;
  openOv('ov-pic');
}
['upc', 'customer', 'size', 'part'].forEach(k => N(k).addEventListener('input', runMatch));
N('customer').addEventListener('change', runMatch);
N('tq').addEventListener('input', debounce(() => {
  const q = N('tq').value.trim();
  if (!q) return renderTemplateMatch();
  $('#n-tstat').className = 'tstat muted'; $('#n-tstat').textContent = 'Searching all templates';
  searchTemplates(q, $('#n-tlist'), N_TEMPLATE, 'ntpl');
}, 250));
$('#n-tlist').addEventListener('change', e => {
  if (e.target.name !== 'ntpl') return;
  N_TEMPLATE = e.target.value ? +e.target.value : null; N_TMANUAL = true;
  njPreview();
  if (!N('tq').value.trim()) renderTemplateMatch();
  else { $('#n-tstat').className = 'tstat ok'; $('#n-tstat').textContent = N_TEMPLATE ? 'Picked by you' : 'No template'; }
});

/* A ticket can only have one job. Say so as soon as the ticket is typed. */
let N_TICKET_DUP = null;
async function checkTicket() {
  const t = N('ticket').value.trim(), el = $('#n-ticket-msg'); N_TICKET_DUP = null; el.className = 'fieldmsg'; el.textContent = '';
  if (!t) return;
  try {
    const d = await api('/api/ticket-check?ticket=' + encodeURIComponent(t));
    if (N('ticket').value.trim() !== t) return;                       // typed on since
    if (d.exists) {
      N_TICKET_DUP = d.jobs; el.className = 'fieldmsg bad';
      el.innerHTML = `Ticket ${esc(t)} already has ${d.jobs.map(j => `${esc(j.job_number)} (${esc(j.status)})`).join(', ')}. ` +
        `<a style="cursor:pointer" onclick="closeOv('ov-new');openJob(${d.jobs[0].id})">Open it</a>`;
    }
  } catch (_) {}
}
N('ticket').addEventListener('input', debounce(checkTicket, 300));
Object.keys(NJ_LABELS).forEach(f => N(f).addEventListener('input', () => njClear(f)));
$('#n-msg').addEventListener('click', e => { const a = e.target.closest('a[data-f]'); if (a) { e.preventDefault(); N(a.dataset.f).focus(); } });
let N_OFFLINE = null;
const body_mode = () => (N_TYPE === 'standard' && N('upc').value.trim()) ? N_SMODE : '';
async function submitNewJob(allowDup = false, offline = null) {
  const body = {
    job_type: N_TYPE, created_by: N('by').value.trim(),
    offline_confirm: !!offline, offline_start: offline || '',
    job_ticket: N('ticket').value, due_date: N('due').value, customer: N('customer').value, title: N('title').value,
    label_size: N('size').value, inlay_type: N('inlay').value, part_number: N('part').value, ribbon: N('ribbon').value, po_number: N('po').value,
    material: N('material').value, ribbon_color: N('colored').checked ? N('rcolor').value.trim() : '',
    notes: N('notes').value, upc: N('upc').value.trim(), quantity: N('qty').value, overage_pct: N('ov').value,
    lpr: N('lpr').value, qty_db: N('qtydb').value, template_id: N_TEMPLATE,
    start_serial: startValue() || '', serial_mode: body_mode(),
    data_sheet: N_TYPE === 'special' ? N('sheet').value : '',
  };
  const msg = $('#n-msg'); njMark([]);
  if (N_TICKET_DUP) return msg.textContent = `Ticket ${body.job_ticket.trim()} already has ${N_TICKET_DUP[0].job_number}. A ticket can only have one job.`, N('ticket').focus();
  const missing = njProblems({type: N_TYPE, customer: body.customer, title: body.title, by: body.created_by, upc: body.upc, qty: body.quantity, sheet: body.data_sheet});
  if (missing.length) return njMark(missing), N(missing[0].field).focus();
  if (N('colored').checked && !body.ribbon_color) return msg.textContent = 'Pick the ribbon', $('#n-rpick').focus();
  if (body.upc && upcProblem(body.upc)) return msg.textContent = 'Fix the UPC first', N('upc').focus();
  if (body.upc && !N_SMODE) { $('#n-smode-hint').style.color = 'var(--red)'; return msg.textContent = 'Choose Automatic or specify the start serial.', $('#n-smode button').focus(); }
  if (startProblem()) return msg.textContent = 'Start serial: ' + startProblem(), N('start').focus();
  if (body.data_sheet && sheetProblem()) return msg.textContent = sheetProblem(), N('customer').focus();
  const btn = $('#n-create'); btn.disabled = true; btn.textContent = 'Creating…';
  try {
    localStorage.setItem('jm_operator', body.created_by);
    const r = await api('/api/jobs', {method: 'POST', body});
    closeOv('ov-new'); closeOv('ov-offline');
    const files = N('files').files;
    if (N_TYPE === 'special' && files.length) {
      const fd = new FormData(); fd.append('folder', 'Data'); [...files].forEach(f => fd.append('files', f));
      try { await api(`/api/jobs/${r.job.id}/upload`, {method: 'POST', body: fd}); } catch (e) { toast('Files not attached: ' + e.message, true); }
    }
    toast(`${r.job_number} created` + (r.serial_alloc ? ` — serials ${fmt(r.serial_alloc.start)}–${fmt(r.serial_alloc.end)}` : ''));
    const onRolls = $('#v-rolls').classList.contains('on');
    if (r.warnings.length) JOB_WARN[r.job.id] = r.warnings.slice();
    r.warnings.forEach(w => toast(w, true, onRolls));   // on Roll tracking no job pane opens, so they wait to be dismissed
    if (r.job.status === 'On Hold' && r.proof_check) toast(`${r.job_number} starts On Hold: proof ${r.proof_check.state === 'on_hold' ? 'waiting for customer approval' : 'not found'}`, true);
    if (r.rolls) printRollSheets([{id: r.job.id, number: r.job_number}]);
    STATUS_FILTER = 'all'; if (!$('#v-rolls').classList.contains('on')) { showView('jobs'); await loadJobs(); openJob(r.job.id); } else loadFloor();
    loadMeta();
  } catch (e) {
    if (e.status === 409 && e.data.duplicate_of) {
      msg.innerHTML = `${esc(e.message)} <a style="color:var(--accent);cursor:pointer;text-decoration:underline" onclick="closeOv('ov-new');openJob(${Number(e.data.duplicate_ids[0]) || 0})">Open ${esc(e.data.duplicate_of[0])}</a>`;
      checkTicket();
    } else if (e.status === 423 && e.data.serial_offline) {
      N_OFFLINE = {next: e.data.next_known};
      $('#off-why').textContent = `${e.message} The highest serial the app database and journal know for UPC ${body.upc} ends just before ${fmt(e.data.next_known)}.`;
      $('#off-start').value = Number(body.start_serial || e.data.next_known).toLocaleString('en-US'); $('#off-ok').checked = false;
      $('#off-hint').textContent = N_SMODE === 'manual' ? 'Checked against the ranges the app database and journal know.' : `At least ${fmt(e.data.next_known)}.`; $('#off-msg').textContent = '';
      openOv('ov-offline'); msg.textContent = 'Serial registry offline. Confirm to continue.';
    } else { msg.textContent = e.message; if (offline) $('#off-msg').textContent = e.message; }
  } finally { btn.disabled = false; btn.textContent = 'Create job'; }
}

/* ───────────────────────── batch ───────────────────────── */
/* batch-logic:start */
/* Batch add: columns, paste parsing and row checks (tests/batch_test.js). New columns go last so existing spreadsheets still paste in order. */
const BCOLS = [
  {k: 'kind', label: 'Type', w: 128, select: true},   // a drop-down, not pasted into by position
  {k: 'job_ticket', label: 'Ticket', w: 76},
  {k: 'customer', label: 'Customer', w: 146, list: 'dl-customers', req: true},
  {k: 'title', label: 'Item', w: 146, req: true},
  {k: 'label_size', label: 'Label size', w: 116, list: 'dl-sizes'},
  {k: 'inlay_type', label: 'Inlay', w: 124, list: 'dl-inlays'},
  {k: 'part_number', label: 'Item code', w: 124, list: 'dl-parts', data: true},
  {k: 'po_number', label: 'PO #', w: 76},
  {k: 'upc', label: 'UPC', w: 122, data: true, max: 12},
  {k: 'quantity', label: 'Qty', w: 66, num: true},
  {k: 'lpr', label: 'LPR', w: 58, num: true},
  {k: 'qty_db', label: 'Qty/DB', w: 64, num: true},
  {k: 'overage_pct', label: 'Over %', w: 58, pct: true},
  {k: 'ribbon', label: 'Ribbon', w: 96, list: 'dl-ribbons', max: 40},
  {k: 'due_date', label: 'Due date', w: 100, date: true},
  {k: 'notes', label: 'Notes', w: 170},
  {k: 'material', label: 'Material', w: 96, list: 'dl-bmaterials'},
  {k: 'start_serial', label: 'Start serial', w: 100, num: true},
];
const BPASTE = BCOLS.filter(c => !c.select);   // the columns a plain paste fills, left to right
const BHEAD = new Set(['ticket', 'job ticket', 'job ticket #', 'ticket #', 'customer', 'item', 'description', 'item / description', 'title',
  'label size', 'size', 'inlay', 'inlay type', 'item code', 'part', 'part #', 'part number', 'stock number', 'po', 'po #', 'po number', 'upc',
  'qty', 'quantity', 'lpr', 'labels per roll', 'qty/db', 'qty per db file', 'over %', 'overage', 'overage %', 'ribbon', 'due', 'due date', 'notes',
  'type', 'material', 'start serial']);
const BALIASES = {   // header names a pasted header row may use, per column (lower case)
  kind: ['type', 'job type', 'database', 'kind'],
  job_ticket: ['ticket', 'job ticket', 'job ticket #', 'ticket #', 'ticket no', 'job #'],
  customer: ['customer', 'customer name', 'cust'],
  title: ['item', 'item / description', 'description', 'title', 'product', 'item description'],
  label_size: ['label size', 'size'], inlay_type: ['inlay', 'inlay type'],
  part_number: ['item code', 'stock #', 'stock', 'stock number', 'stock no', 'part #', 'part', 'part number', 'part no'],
  po_number: ['po #', 'po', 'po number', 'purchase order'], upc: ['upc', 'upc code', 'gtin'],
  quantity: ['qty', 'quantity', 'order qty', 'labels'], lpr: ['lpr', 'labels per roll', 'per roll'],
  qty_db: ['qty/db', 'qty per db', 'qty per db file', 'db size'], overage_pct: ['over %', 'overage', 'overage %', 'over'],
  ribbon: ['ribbon', 'ribbon code'], due_date: ['due date', 'due', 'ship date', 'date due'], notes: ['notes', 'note', 'comments', 'instructions'],
  material: ['material', 'stock material', 'face stock'], start_serial: ['start serial', 'first serial', 'serial start'],
};
function bHeaderKeys(cells) {   // the column key for each cell of a pasted header row, or null when it isn't one
  const norm = v => String(v || '').trim().toLowerCase().replace(/\s+/g, ' ').replace(/[:.]$/, '');
  const keys = cells.map(c => { const n = norm(c); return Object.keys(BALIASES).find(k => BALIASES[k].includes(n)) || null; });
  return keys.filter(Boolean).length >= 2 && !cells.some(c => /^\d{6,}$/.test(String(c).trim())) ? keys : null;
}
function bKindOptions(sheets) {   // the Type drop-down: Auto, UPC item, each customer database, Special
  return [['', 'Auto'], ['upc', 'UPC item'], ...sheets.map(d => [d.key, d.customer + ' database']), ['special', 'Special (no UPC)']];
}
function bKindValue(text, sheets) {   // a pasted Type cell -> the option value ('' when it can't be matched: Auto)
  const n = String(text || '').trim().toLowerCase().replace(/\s+/g, ' ');
  if (['upc', 'upc item', 'standard', 'normal'].includes(n)) return 'upc';
  if (['special', 'special (no upc)', 'no upc', 'none'].includes(n)) return 'special';
  const d = sheets.find(x => [x.key, x.customer.toLowerCase(), x.customer.toLowerCase() + ' database'].includes(n));
  return d ? d.key : '';
}
function batchSplit(text) {   // Excel's tab-separated text: rows of cells; quoted cells may hold tabs, newlines and "" quotes
  const rows = []; let row = [], cell = '', i = 0, q = false; const s = String(text || '').replace(/\r\n?/g, '\n');
  for (; i < s.length; i++) {
    const c = s[i];
    if (q) { if (c === '"' && s[i + 1] === '"') { cell += '"'; i++; } else if (c === '"') q = false; else cell += c; }
    else if (c === '"' && cell === '') q = true;
    else if (c === '\t') { row.push(cell); cell = ''; }
    else if (c === '\n') { row.push(cell); rows.push(row); row = []; cell = ''; }
    else cell += c;
  }
  if (cell !== '' || row.length) { row.push(cell); rows.push(row); }
  return rows.map(r => r.map(v => v.replace(/\s*\n\s*/g, ' ').trim())).filter(r => r.some(v => v));   // a cell's line breaks become spaces: each box is one line
}
function batchIsHeader(cells) {   // two or more cells that are column names, and nothing that looks like a UPC
  return cells.filter(v => BHEAD.has(v.toLowerCase())).length >= 2 && !cells.some(v => /^\d{12}$/.test(v));
}
function batchDate(v) {   // '' -> '', 2026-12-31, 12/31/2026, 12/31/26, 12-31-2026 -> '2026-12-31', anything else -> null
  const s = String(v || '').trim(); if (!s) return '';
  let y, m, d, x;
  if ((x = s.match(/^(\d{4})-(\d{1,2})-(\d{1,2})$/))) [, y, m, d] = x;
  else if ((x = s.match(/^(\d{1,2})[/-](\d{1,2})[/-](\d{2}|\d{4})$/))) { [, m, d, y] = x; if (y.length === 2) y = '20' + y; }
  else return null;
  const t = new Date(Date.UTC(+y, +m - 1, +d));
  if (t.getUTCFullYear() !== +y || t.getUTCMonth() !== +m - 1 || t.getUTCDate() !== +d) return null;
  return `${y}-${String(m).padStart(2, '0')}-${String(d).padStart(2, '0')}`;
}
const batchNum = v => String(v || '').replace(/[,\s]/g, '').replace(/%$/, '');
function batchValues(o) {   // what is sent for one row
  const out = {};
  BCOLS.forEach(c => { let v = o[c.k] || ''; if (c.num || c.pct) v = batchNum(v); if (c.date) v = batchDate(v) || ''; out[c.k] = v; });
  return out;
}
/* rows: [{...values, _auto: {label_size, inlay_type}} or null for a blank row]. ctx: {upcProblem, existing: {ticket (lower case): ['JOB-0001']}, stock}.
   Returns one entry per row: null for a blank row, else {errors: [{k, msg}], warns: [{k, msg}], fill: {k: value}}. */
function batchCheck(rows, ctx) {
  const seen = {}, stock = ctx.stock || [], existing = ctx.existing || {};
  return rows.map((o, n) => {
    if (!o) return null;
    const errors = [], warns = [], fill = {}, auto = o._auto || {}, E = (k, msg) => errors.push({k, msg}), W = (k, msg) => warns.push({k, msg});
    if (!o.customer) E('customer', 'Customer is required');
    if (!o.title) E('title', 'Item is required');
    const up = ctx.upcProblem ? ctx.upcProblem(o.upc) : null; if (up) E('upc', 'UPC: ' + up);
    if (o.upc && !o.quantity) E('quantity', 'Qty is required when there is a UPC');
    BCOLS.forEach(c => {
      const v = o[c.k]; if (!v) return;
      if (c.num && !/^[1-9]\d*$/.test(batchNum(v))) E(c.k, `${c.label} must be a whole number`);
      if (c.pct) { const p = batchNum(v); if (!/^\d+(\.\d+)?$/.test(p) || +p > 100) E(c.k, 'Over % must be between 0 and 100'); }
      if (c.date && batchDate(v) === null) E(c.k, `Due date "${v}" isn't a date (use 12/31/2026)`);
    });
    const t = (o.job_ticket || '').toLowerCase();
    if (t) {
      if (seen[t] !== undefined) E('job_ticket', `Ticket ${o.job_ticket} is also on row ${seen[t] + 1}`); else seen[t] = n;
      if (existing[t] && existing[t].length) E('job_ticket', `Ticket ${o.job_ticket} already has ${existing[t].join(', ')}`);
    }
    // Stock list: fill a blank size or inlay (or one it filled earlier); never overwrite what was typed, but say when it differs.
    const p = (o.part_number || '').toLowerCase(), s = p && stock.find(x => x.part.toLowerCase() === p && x.size && x.inlay);
    [['label_size', 'size'], ['inlay_type', 'inlay']].forEach(([k, sk]) => {
      const cur = o[k] || '', mine = !cur || (auto[k] && cur === auto[k]);
      if (s && mine) { if (cur !== s[sk]) fill[k] = s[sk]; }
      else if (!s && auto[k] && cur === auto[k]) fill[k] = '';
      else if (s && cur.toLowerCase() !== s[sk].toLowerCase()) W(k, `Stock list says ${s.part} is ${s.size}, ${s.inlay}`);
    });
    return {errors, warns, fill};
  });
}
/* The server check (POST /api/jobs/batch/check) runs the same steps as Create: Type, data sheet, fills from the last
   job for the UPC, template, and fields a complete job should have. Its messages say which box they are about. */
const B_SRV_ERR = [[/^Type/, 'kind'], [/^A UPC item|^This type has no UPC/, 'upc'], [/database is only/, 'customer'], [/^UPC/, 'upc'],
  [/^Due date/, 'due_date'], [/^Customer/, 'customer'], [/^Item is/, 'title'], [/start serial/i, 'start_serial'], [/^Quantity/, 'quantity'],
  [/^Labels per roll/, 'lpr'], [/^Qty per DB/, 'qty_db'], [/^Over/, 'overage_pct'], [/^Ticket|^Same ticket/, 'job_ticket'], [/^Material/, 'material'],
  [/^Item code/, 'part_number']];
const B_SRV_MISS = {'Ticket': ['job_ticket'], 'Item code': ['part_number'], 'Material': ['material'], 'LPR': ['lpr'], 'Due date': ['due_date'],
  'Label size / inlay': ['label_size', 'inlay_type']};
const bSrvKey = msg => (B_SRV_ERR.find(([re]) => re.test(msg)) || [null, ''])[1];
/* c: batchCheck's entry for a row, s: the server's (null while it hasn't answered for these values).
   Returns {errors: [{k, msg}], warns: [{k, msg}], blanks: [k], missing: [label], info: [text], filled: {k: {value, from}}}. */
function batchMerge(c, s) {
  if (!c) return null;
  if (!s) return {errors: c.errors, warns: c.warns, blanks: [], missing: [], info: [], filled: {}};
  const errors = s.errors.map(msg => ({k: bSrvKey(msg), msg}));   // the server checks everything batchCheck does, and knows what it fills in
  const warns = [...c.warns, ...(s.warns || []).map(msg => ({k: bSrvKey(msg), msg}))];
  const missing = errors.length ? [] : s.missing, blanks = missing.flatMap(m => B_SRV_MISS[m.replace(/ \(.*\)$/, '')] || []);
  const info = errors.length ? [] : [s.data_sheet ? 'Special, ' + s.data_sheet.split(':')[0] + ' data sheet' : '',
    s.template ? 'Template ' + (s.template.name || 'picked') : '', missing.length ? 'Blank: ' + missing.join(', ') : 'Ready'].filter(Boolean);
  return {errors, warns, blanks, missing, info, filled: s.filled || {}};
}
function batchSummary(ready, bad, blank) {
  if (!ready && !bad) return '';
  return `${ready + bad} row${ready + bad > 1 ? 's' : ''}` + (bad ? `, ${bad} need${bad > 1 ? '' : 's'} fixing` : '')
    + (blank ? `, ${blank} with blank fields` : '') + (!bad && !blank ? ' ready' : '');
}
/* batch-logic:end */
const BT = {tickets: {}, asked: new Set(), srv: null, seq: 0, confirm: ''};   // srv: the last server check {key, rows}
function openBatch() {
  $('#b-cols').innerHTML = '<col style="width:40px">' + BCOLS.map(c => `<col style="width:${c.w + 6}px">`).join('') + '<col style="width:34px">';
  $('#b-table').style.width = (40 + 34 + BCOLS.reduce((t, c) => t + c.w + 6, 0)) + 'px';
  $('#b-head').innerHTML = '<th class="bn" scope="col">#</th>' + BCOLS.map(c => `<th scope="col" class="${c.req ? 'req' : ''}">${c.label}</th>`).join('') + '<th class="bx" aria-label="Remove row"></th>';
  $('#dl-bmaterials').innerHTML = ((META && META.materials) || []).map(m => `<option value="${esc(m.name)}">`).join('');
  if (!batchBodies().length) addBatchRows(8);
  $('#b-msg').textContent = ''; njFillNames($('#b-by')); validateBatch(); openOv('ov-batch');
}
const batchBodies = () => [...$('#b-table').tBodies];
const bInputs = tb => tb.querySelectorAll('input,select');
function addBatchRows(n) {
  const kinds = bKindOptions(sheetDefs()).map(([v, t]) => `<option value="${esc(v)}">${esc(t)}</option>`).join('');
  for (let i = 0; i < n; i++) {
    const tb = document.createElement('tbody'); tb.className = 'brow';
    tb.innerHTML = `<tr class="in"><th class="bn" scope="row"></th>` + BCOLS.map(c => c.select
        ? `<td><select data-k="${c.k}" title="Auto: a UPC makes a UPC item; no UPC makes a special job, with the customer's database if it has one">${kinds}</select></td>`
        : `<td><input data-k="${c.k}"${c.list ? ` list="${c.list}"` : ''}${c.max ? ` maxlength="${c.max}"` : ''}${c.data ? ' class="data"' : ''}${c.num ? ' inputmode="numeric"' : ''}${c.date ? ' placeholder="mm/dd/yyyy"' : ''} autocomplete="off"></td>`).join('')
      + `<td class="bx"><button type="button" tabindex="-1">✕</button></td></tr><tr class="note" hidden><td colspan="${BCOLS.length + 2}"><div class="nt" aria-live="polite"></div></td></tr>`;
    tb.querySelectorAll('input[list]').forEach(comboAttach);
    $('#b-table').appendChild(tb);
  }
  batchNumber();
}
function batchNumber() {
  batchBodies().forEach((tb, i) => {
    tb.querySelector('.bn').textContent = tb.classList.contains('done') ? '✓' : i + 1; tb.querySelector('.bx button').setAttribute('aria-label', `Remove row ${i + 1}`);
    bInputs(tb).forEach(inp => inp.setAttribute('aria-label', `${BCOLS.find(c => c.k === inp.dataset.k).label}, row ${i + 1}`));
  });
}
function batchFilled() { return batchBodies().filter(tb => !tb.classList.contains('done') && [...tb.querySelectorAll('input')].some(i => i.value.trim())).length; }
async function clearBatch() {
  const n = batchFilled();
  if (n && !await ask({title: `Clear ${n} row${n > 1 ? 's' : ''}?`, text: 'They have not been created as jobs yet, so what was typed is lost.', ok: 'Clear rows', danger: true})) return;
  batchBodies().forEach(tb => tb.remove()); addBatchRows(8); $('#b-msg').textContent = $('#b-paste').textContent = ''; validateBatch();
}
function clearDoneBatch() {
  batchBodies().filter(tb => tb.classList.contains('done')).forEach(tb => tb.remove());
  if (!batchBodies().length) addBatchRows(8); else batchNumber();
  validateBatch();
}
$('#b-table').addEventListener('click', e => {
  const b = e.target.closest('.bx button'); if (!b) return;
  b.closest('tbody').remove(); if (!batchBodies().length) addBatchRows(1); batchNumber(); validateBatch();
});
$('#b-table').addEventListener('keydown', e => {   // Enter moves down a row, like a spreadsheet (the dropdown takes Enter first when it is open)
  if (e.key !== 'Enter' || e.defaultPrevented || e.target.tagName !== 'INPUT') return;
  e.preventDefault();
  const k = e.target.dataset.k, nxt = e.target.closest('tbody').nextElementSibling || (addBatchRows(1), $('#b-table').lastElementChild);
  nxt.querySelector(`[data-k="${k}"]`).focus();
});
$('#b-table').addEventListener('paste', e => {
  const t = e.target; if (t.tagName !== 'INPUT' || t.readOnly) return;
  const text = (e.clipboardData || window.clipboardData).getData('text');
  if (!text.includes('\t') && !text.includes('\n')) return;
  e.preventDefault();
  let lines = batchSplit(text); const said = [];
  let keys = lines.length ? bHeaderKeys(lines[0]) : null, extra = 0;
  if (keys) { lines = lines.slice(1); said.push(`Columns read from the header row: ${keys.filter(Boolean).length} of ${keys.length} matched.`); }
  else {
    if (lines.length && batchIsHeader(lines[0])) { lines = lines.slice(1); said.push('Skipped the header row.'); }
    keys = BPASTE.slice(Math.max(0, BPASTE.findIndex(c => c.k === t.dataset.k))).map(c => c.k);
    extra = Math.max(0, ...lines.map(l => l.length - keys.length));
  }
  let tb = t.closest('tbody');
  lines.forEach(line => {
    while (tb && tb.classList.contains('done')) tb = tb.nextElementSibling;
    if (!tb) { addBatchRows(1); tb = $('#b-table').lastElementChild; }
    line.forEach((v, i) => {
      const inp = keys[i] && tb.querySelector(`[data-k="${keys[i]}"]`); if (!inp) return;
      inp.value = inp.tagName === 'SELECT' ? bKindValue(v, sheetDefs()) : v; delete inp.dataset.auto;
    });
    tb = tb.nextElementSibling;
  });
  said.unshift(`Pasted ${lines.length} row${lines.length === 1 ? '' : 's'}.`);
  if (extra) said.push(`${extra} column${extra > 1 ? 's' : ''} past ${BPASTE[BPASTE.length - 1].label} ${extra > 1 ? 'were' : 'was'} left out.`);
  $('#b-paste').textContent = said.join(' ');
  validateBatch();
});
$('#b-table').addEventListener('input', debounce(() => validateBatch(), 250));
function batchRows() {   // every row in screen order; blank and already created ones are null
  return batchBodies().map(tb => {
    if (tb.classList.contains('done')) return {tb, o: null, done: true};
    const o = {_auto: {}}; bInputs(tb).forEach(i => { o[i.dataset.k] = i.value.trim(); if (i.dataset.auto) o._auto[i.dataset.k] = i.dataset.auto; });
    return {tb, o: BPASTE.some(c => o[c.k]) ? o : null};
  });
}
const batchKey = rows => JSON.stringify(rows.filter(r => r.o).map(r => batchValues(r.o)));
function batchNote(tb, html) { const n = tb.querySelector('tr.note'); n.hidden = !html; n.querySelector('.nt').innerHTML = html || ''; }
function validateBatch(quiet) {
  const rows = batchRows(), res = batchCheck(rows.map(r => r.o), {upcProblem, existing: BT.tickets, stock: (META && META.stock) || []});
  res.forEach((r, i) => { if (r) Object.entries(r.fill).forEach(([k, v]) => { const inp = rows[i].tb.querySelector(`[data-k="${k}"]`); inp.value = v; if (v) inp.dataset.auto = v; else delete inp.dataset.auto; rows[i].o[k] = v; }); });
  const key = batchKey(rows), srv = BT.srv && BT.srv.key === key ? BT.srv.rows : null;
  let ready = 0, bad = 0, blank = 0, n = 0;
  rows.forEach(({tb, o, done}, i) => {
    if (done) return;
    const r = batchMerge(res[i], o && srv ? srv[n++] : null), bn = tb.querySelector('.bn');
    bInputs(tb).forEach(inp => {
      const k = inp.dataset.k, e = r && r.errors.some(x => x.k === k), f = r && r.filled[k];
      inp.classList.toggle('bad', !!e); inp.toggleAttribute('aria-invalid', !!e);
      if (inp.tagName === 'SELECT') return;
      inp.classList.toggle('warn', !!(r && r.warns.some(x => x.k === k)));
      inp.classList.toggle('blank', !!(r && !e && r.blanks.includes(k) && !inp.value));
      inp.classList.toggle('auto', !!inp.dataset.auto && inp.value === inp.dataset.auto);
      inp.placeholder = f ? f.value : k === 'due_date' ? 'mm/dd/yyyy' : '';
      inp.title = inp.classList.contains('auto') ? 'Filled in from the stock list' : f && !inp.value ? `Blank, so ${f.value} will be used (${f.from})` : '';
    });
    bn.className = 'bn' + (r && r.errors.length ? ' bad' : '');
    if (!r) { batchNote(tb, ''); return; }
    if (r.errors.length) bad++; else { ready++; if (r.missing.length) blank++; }
    batchNote(tb, [...new Set(r.errors.map(x => x.msg))].map(m => `<span class="e">${esc(m)}</span>`).join('')
      + [...new Set(r.warns.map(x => x.msg))].map(m => `<span class="w">${esc(m)}</span>`).join('')
      + (r.info.length ? `<span class="${r.missing.length ? 'w' : 'i'}">${esc(r.info.join('. '))}</span>` : ''));
  });
  if (!quiet) $('#b-msg').textContent = batchSummary(ready, bad, blank);
  const go = $('#b-go'); go.disabled = !ready || bad > 0;
  if (go.textContent !== 'Creating…') go.textContent = BT.confirm === key && blank ? 'Create anyway' : ready && !bad ? `Create ${ready} job${ready > 1 ? 's' : ''}` : 'Create jobs';
  $('#b-clear-done').hidden = !batchBodies().some(tb => tb.classList.contains('done'));
  batchAskTickets(rows);
  if (!srv) batchCheckServerSoon();
  return {ok: ready > 0 && bad === 0, blank, key, checked: !!srv};
}
/* Ask the server what Create would do with each row. Answers for values that have since changed are dropped. */
async function batchCheckServer() {
  const rows = batchRows(), key = batchKey(rows), seq = ++BT.seq;
  if (key === '[]' || (BT.srv && BT.srv.key === key)) return;
  let d;
  try { d = await api('/api/jobs/batch/check', {method: 'POST', body: {jobs: JSON.parse(key)}}); }
  catch (e) { if (seq === BT.seq) $('#b-msg').textContent = e.message; return; }
  if (seq !== BT.seq) return;
  BT.srv = {key, rows: d.rows};
  if ($('#ov-batch').classList.contains('on')) validateBatch();
}
const batchCheckServerSoon = debounce(batchCheckServer, 300);
async function batchAskTickets(rows) {   // tickets that already have a job, looked up once each
  const todo = [...new Set(rows.filter(r => r.o && r.o.job_ticket).map(r => r.o.job_ticket.toLowerCase()))].filter(t => !BT.asked.has(t));
  if (!todo.length) return;
  todo.forEach(t => BT.asked.add(t));
  const got = await Promise.all(todo.map(t => api('/api/ticket-check?ticket=' + encodeURIComponent(t)).then(d => [t, d.jobs.map(j => j.job_number)], () => { BT.asked.delete(t); return [t, []]; })));
  let hit = false; got.forEach(([t, jobs]) => { BT.tickets[t] = jobs; hit = hit || jobs.length > 0; });
  if (hit && $('#ov-batch').classList.contains('on')) validateBatch();
}
async function submitBatch() {
  let v = validateBatch();
  if (v.ok && !v.checked) { await batchCheckServer(); v = validateBatch(); }
  if (!v.ok || !v.checked) return;
  const by = $('#b-by').value.trim();
  if (!by) { $('#b-msg').textContent = 'Pick your name'; $('#b-by').focus(); return; }
  if (v.blank && BT.confirm !== v.key) {
    BT.confirm = v.key; $('#b-go').textContent = 'Create anyway';
    $('#b-msg').textContent = `${v.blank} row${v.blank > 1 ? 's have' : ' has'} blank fields (amber). Fill them in, or click Create anyway.`;
    return;
  }
  const rows = batchRows().filter(r => r.o), btn = $('#b-go'); btn.disabled = true; btn.textContent = 'Creating…';
  localStorage.setItem('jm_operator', by);
  const jobs = rows.map(({o}) => ({...batchValues(o), created_by: by}));
  try {
    const d = await api('/api/jobs/batch', {method: 'POST', body: {jobs}});
    d.results.forEach(res => {
      const {tb} = rows[res.row], bn = tb.querySelector('.bn');
      if (res.ok) {
        tb.classList.add('done');
        bInputs(tb).forEach(i => { if (i.tagName === 'SELECT') i.disabled = true; else { if (!i.value && res.filled && res.filled[i.dataset.k]) i.value = res.filled[i.dataset.k].value; i.readOnly = true; i.classList.remove('bad', 'warn', 'auto', 'blank'); } });
        bn.className = 'bn ok'; bn.textContent = '✓';
        if (jobs[res.row].job_ticket) BT.tickets[jobs[res.row].job_ticket.toLowerCase()] = [res.job_number];
        const what = [res.data_sheet ? res.data_sheet.split(':')[0] + ' data sheet' : !jobs[res.row].upc ? 'special, no serials' : '',
          res.template ? 'template ' + res.template : 'no template', res.missing && res.missing.length ? 'blank: ' + res.missing.join(', ') : ''].filter(Boolean).join(' · ');
        batchNote(tb, `<span class="k">Created <a onclick="openJob(${+res.job_id})">${esc(res.job_number)}</a> · ${esc(what)}</span>` + res.warnings.map(w => `<span class="w">${esc(w)}</span>`).join(''));
      } else {
        if (res.duplicate_of && jobs[res.row].job_ticket) BT.tickets[jobs[res.row].job_ticket.toLowerCase()] = res.duplicate_of;
        bn.className = 'bn bad';
        batchNote(tb, `<span class="e">Not created: ${esc(res.error || 'unknown error')}</span>`);
      }
    });
    if (d.created) { loadJobs(); loadMeta(); }
    printRollSheets(d.results.filter(res => res.ok && res.rolls && res.job_id).map(res => ({id: res.job_id, number: res.job_number})));
    btn.textContent = 'Create jobs'; BT.confirm = ''; BT.srv = null;
    validateBatch(true);
    $('#b-msg').textContent = `${d.created} created` + (d.failed ? `, ${d.failed} not created: see the red notes` : '');
    batchNumber();
  } catch (e) { btn.textContent = 'Create jobs'; validateBatch(true); $('#b-msg').textContent = e.message; }
}

/* ───────────────────────── template pick (existing job) ───────────────────────── */
let TP_ID = null;
function openTemplatePick() {
  TP_ID = null; const j = CURRENT.job;
  $('#tp-q').value = [j.customer.split(/\s+/)[0], j.label_size].filter(Boolean).join(' ');
  searchTemplates($('#tp-q').value, $('#tp-list'), null, 'tp'); openOv('ov-tpick');
}
$('#tp-q').addEventListener('input', debounce(() => searchTemplates($('#tp-q').value, $('#tp-list'), TP_ID, 'tp'), 250));
$('#tp-list').addEventListener('change', e => { if (e.target.name === 'tp') TP_ID = +e.target.value; });
async function applyTemplate(btn) {
  if (!TP_ID) return toast('Pick a template first', true);
  btn.disabled = true;
  try { await api(`/api/jobs/${CURRENT.job.id}/template`, {method: 'POST', body: {template_id: TP_ID}}); closeOv('ov-tpick'); toast('Template copied into Print'); openJob(CURRENT.job.id); }
  catch (e) { toast(e.message, true); } finally { btn.disabled = false; }
}

/* ───────────────────────── templates page ───────────────────────── */
const TL = {customer: null, sort: 'modified', dir: 'desc', page: 1, per: 24, layout: 'grid', sel: null, cur: null, data: null, custs: null, v: Date.now()};
try { TL.layout = localStorage.getItem('jm_tpl_layout') === 'list' ? 'list' : 'grid'; } catch (_) { TL.layout = 'grid'; }
const kb = n => n == null ? '—' : n >= 1048576 ? (n / 1048576).toFixed(1) + ' MB' : Math.max(1, Math.round(n / 1024)) + ' KB';
const thumbUrl = id => `/api/templates/${id}/thumbnail?v=${TL.v}`;
/* '2026-12-03 14:05' -> 12/03/26 (+ the time) */
const tlDate = (ts, time = false) => ts ? (time ? dayTime(ts) : day(ts)) : '—';
/* how long ago, in days, months or years */
function tlAge(ts) {
  if (!ts) return '';
  const days = Math.floor((Date.now() - new Date(ts.slice(0, 10) + 'T00:00')) / 86400000);
  if (days <= 0) return 'today'; if (days === 1) return 'yesterday';
  if (days < 45) return `${days} days ago`;
  if (days < 548) { const m = Math.round(days / 30.4); return `${m} month${m === 1 ? '' : 's'} ago`; }
  const y = Math.round(days / 365); return `${y} years ago`;
}
const tlRecent = ts => ts && (Date.now() - new Date(ts.slice(0, 10) + 'T00:00')) / 86400000 < 14;
/* the part of the name after "Customer - ", when a customer is picked */
const tlShort = t => TL.customer && t.name.toLowerCase().startsWith(t.customer.toLowerCase() + ' - ') ? t.name.slice(t.customer.length + 3) : t.name;
const tlThumb = t => t.has_thumb || t.preview === 'unknown'
  ? `<img src="${thumbUrl(t.id)}" alt="" loading="lazy" onerror="this.replaceWith(document.createTextNode('No preview'))">` : 'No preview';

async function loadTemplates() {
  try { await tlLoadCustomers(); await tlLoadList(); } catch (e) { toast(e.message, true); }
  tlSyncControls();
  if (!TL.sel) $('#tl-detail').innerHTML = '<div class="none"><b style="display:block;color:var(--ink);font-size:14.5px;margin-bottom:6px">Pick a template</b>Its label picture shows here, with when the file was last changed and whether a newer file exists.</div>';
}
function tlSyncControls() {
  $('#tl-v-list').setAttribute('aria-pressed', TL.layout === 'list'); $('#tl-v-grid').setAttribute('aria-pressed', TL.layout === 'grid');
  $('#tl-v-list').classList.toggle('on', TL.layout === 'list'); $('#tl-v-grid').classList.toggle('on', TL.layout === 'grid');
  $('#tl-sort').value = `${TL.sort}:${TL.dir}`;
}
function tlSetLayout(l) { TL.layout = l; try { localStorage.setItem('jm_tpl_layout', l); } catch (_) {} tlSyncControls(); if (TL.data) tlRenderList(); }

/* customers (left pane) */
async function tlLoadCustomers() {
  TL.custs = await api('/api/templates/customers');
  if (TL.customer !== null && !TL.custs.customers.some(c => c.name.toLowerCase() === TL.customer.toLowerCase())) TL.customer = null;
  tlRenderCustomers();
}
function tlRenderCustomers() {
  const d = TL.custs, cur = TL.customer === null ? '' : TL.customer.toLowerCase(), q = $('#tl-cq').value.trim().toLowerCase();
  const sub = c => `<span class="s">${c.latest ? `<span title="Last change ${esc(tlDate(c.latest, true))}">Updated ${esc(tlAge(c.latest))}</span>` : 'No dates yet'}${c.older ? ` <span class="old">${c.older} older</span>` : ''}</span>`;
  const shown = d.customers.filter(c => !q || c.name.toLowerCase().includes(q));
  const av = n => { const w = n.split(/\s+/).filter(Boolean); let h = 0; for (const ch of n) h = (h * 31 + ch.charCodeAt(0)) % 360;
    return `<span class="av" style="--h:${h}" aria-hidden="true">${esc(((w[0] || '?')[0] + (w[1] ? w[1][0] : '')).toUpperCase())}</span>`; };
  $('#tl-clist').innerHTML = (q ? '' : `<button type="button" class="tl-c all${cur === '' ? ' on' : ''}" data-c="" ${cur === '' ? 'aria-current="true"' : ''}><span class="av" aria-hidden="true">All</span><span class="n">All customers</span><span class="c">${fmt(d.total)}</span></button>`)
    + shown.map(c => `<button type="button" class="tl-c${c.name.toLowerCase() === cur ? ' on' : ''}" data-c="${esc(c.name)}" ${c.name.toLowerCase() === cur ? 'aria-current="true"' : ''}>
      ${av(c.name)}<span class="n">${esc(c.name)}</span><span class="c">${fmt(c.count)}</span>${sub(c)}</button>`).join('')
    + (shown.length ? '' : '<div class="tl-cnone">No customer matches that.</div>');
  $('#tl-cust-sel').innerHTML = `<option value="">All customers (${fmt(d.total)})</option>` + d.customers.map(c => `<option value="${esc(c.name)}"${c.name.toLowerCase() === cur ? ' selected' : ''}>${esc(c.name)} (${fmt(c.count)})</option>`).join('');
}
$('#tl-clist').addEventListener('click', e => { const b = e.target.closest('.tl-c'); if (b) tlPickCustomer(b.dataset.c); });
$('#tl-cq').oninput = () => TL.custs && tlRenderCustomers();
$('#tl-cq').addEventListener('keydown', e => { if (e.key === 'Enter') { const b = $('#tl-clist .tl-c'); if (b) { e.preventDefault(); tlPickCustomer(b.dataset.c); } } });
function tlPickCustomer(c) {
  TL.customer = c === '' ? null : c; TL.page = 1;
  if (TL.custs) tlRenderCustomers();
  tlLoadList().catch(e => toast(e.message, true));
}

/* list */
async function tlLoadList() {
  const p = new URLSearchParams({per: TL.per, page: TL.page, sort: TL.sort, dir: TL.dir, q: $('#q-templates').value.trim()});
  if (TL.customer !== null) p.set('customer', TL.customer);
  const d = await api('/api/templates?' + p); TL.data = d; TL.page = d.page;
  tlRenderPath(); tlRenderList(); tlRenderPager(d);
}
function tlRenderPath() {
  const q = $('#q-templates').value.trim(), c = TL.customer;
  const info = c && TL.custs ? TL.custs.customers.find(x => x.name.toLowerCase() === c.toLowerCase()) : null;
  let h = c ? `<button type="button" class="btn sm quiet" onclick="tlPickCustomer('')">All customers</button> / <b>${esc(c)}</b>` : '<b>All customers</b>';
  if (info) h += ` <span>· ${fmt(info.count)} template${info.count === 1 ? '' : 's'} · last change ${esc(tlDate(info.latest))}</span>`;
  if (q) h += ` <span>matching “${esc(q)}”</span> <button type="button" class="btn sm quiet" onclick="$('#q-templates').value='';TL.page=1;tlLoadList()">Clear search</button>`;
  $('#tl-path').innerHTML = h;
}
function tlRenderList() {
  const d = TL.data, box = $('#tl-list');
  if (TL.custs && !TL.custs.root_ok) { box.innerHTML = `<div class="empty">The Master Templates folder isn't reachable:<br><span class="data">${esc(TL.custs.root)}</span><br>Check the path in Settings, then rescan.</div>`; return; }
  if (!d.templates.length) {
    const q = $('#q-templates').value.trim();
    box.innerHTML = `<div class="empty">${q ? 'No templates match that search.' : TL.customer !== null ? 'No templates for this customer yet.' : 'No templates yet.'}
      <br>${q ? '' : 'Use <b>Add template</b> to put a .btw file here, or <b>Rescan folder</b> to pick up files added on disk.'}</div>`; return;
  }
  const oldBadge = t => t.newer ? `<span class="tl-badge old" title="A newer file for this label was saved ${esc(tlDate(t.newer.modified, true))}: ${esc(t.newer.name)}">Older version</span>` : '';
  if (TL.layout === 'grid') {
    box.innerHTML = `<div class="tgrid">${d.templates.map(t => `<button type="button" class="tcard${t.id === TL.sel ? ' sel' : ''}${t.newer ? ' older' : ''}" data-id="${t.id}" aria-label="${esc(t.name)}" aria-pressed="${t.id === TL.sel}">
      <span class="img">${tlThumb(t)}</span>
      <span class="b">${esc(tlShort(t))}
        <small class="${tlRecent(t.modified) ? 'recent' : ''}">Modified ${esc(tlDate(t.modified))} · ${esc(tlAge(t.modified))}</small>${oldBadge(t)}${t.missing ? '<span class="tl-flag">file missing</span>' : ''}</span></button>`).join('')}</div>`;
    return;
  }
  const sortBtn = (k, label, cls = '') => `<th class="${cls}" scope="col" aria-sort="${TL.sort === k ? (TL.dir === 'asc' ? 'ascending' : 'descending') : 'none'}"><button type="button" class="th-sort${TL.sort === k ? ' on' : ''}" onclick="tlSortBy('${k}')">${label}<span class="arrow" aria-hidden="true">${TL.sort === k ? (TL.dir === 'asc' ? '▲' : '▼') : '↕'}</span></button></th>`;
  box.innerHTML = `<table class="tl-table"><thead><tr><th class="th" scope="col"><span class="sr">Preview</span></th>${sortBtn('name', 'Template')}${sortBtn('modified', 'Last modified')}${sortBtn('used', 'Used', 'num tl-hide-sm')}</tr></thead>
    <tbody id="tl-rows">${d.templates.map(t => `<tr tabindex="0" data-id="${t.id}" class="${t.id === TL.sel ? 'sel' : ''}${t.newer ? ' older' : ''}" ${t.id === TL.sel ? 'aria-current="true"' : ''}>
      <td class="th"><span class="thumb">${tlThumb(t)}</span></td>
      <td><span class="tl-nm">${esc(tlShort(t))}${oldBadge(t)}${t.missing ? '<span class="tl-flag">file missing</span>' : ''}<small>${TL.customer ? '' : esc(t.customer) + ' · '}${esc(t.folder || 'Top level')}</small></span></td>
      <td class="tl-mod${tlRecent(t.modified) ? ' recent' : ''}"><b>${esc(tlDate(t.modified))}</b><small>${esc(tlAge(t.modified))}</small></td>
      <td class="num tl-hide-sm">${t.used ? fmt(t.used) + (t.used === 1 ? ' job' : ' jobs') : '<span class="sub">–</span>'}</td></tr>`).join('')}</tbody></table>`;
}
function tlSortBy(k) { if (TL.sort === k) TL.dir = TL.dir === 'asc' ? 'desc' : 'asc'; else { TL.sort = k; TL.dir = k === 'name' ? 'asc' : 'desc'; } TL.page = 1; tlSyncControls(); tlLoadList(); }
$('#tl-sort').onchange = e => { [TL.sort, TL.dir] = e.target.value.split(':'); TL.page = 1; tlLoadList(); };
function tlRenderPager(d) {
  const el = $('#tl-pager');
  if (!d.matched) { el.innerHTML = `<span>${fmt(d.total)} templates in the library</span>`; return; }
  const a = (d.page - 1) * d.per + 1, b = Math.min(d.matched, d.page * d.per);
  el.innerHTML = `<span>Showing <b>${fmt(a)}–${fmt(b)}</b> of <b>${fmt(d.matched)}</b>${d.matched !== d.total ? ` (${fmt(d.total)} in the library)` : ''}</span>
    ${d.pages > 1 ? `<div class="pg-ctl"><button type="button" class="pg" ${d.page <= 1 ? 'disabled' : ''} onclick="tlPage(${d.page - 1})" aria-label="Previous page">‹</button>
      <span>Page <b>${d.page}</b> of ${d.pages}</span>
      <button type="button" class="pg" ${d.page >= d.pages ? 'disabled' : ''} onclick="tlPage(${d.page + 1})" aria-label="Next page">›</button></div>` : ''}`;
}
function tlPage(p) { TL.page = p; tlLoadList(); }
$('#q-templates').oninput = debounce(() => { TL.page = 1; tlLoadList().catch(e => toast(e.message, true)); }, 250);

/* pick a template: click, Enter/Space, or arrow keys inside the list */
$('#tl-list').addEventListener('click', e => { const r = e.target.closest('[data-id]'); if (r) tlSelect(+r.dataset.id); });
$('#tl-list').addEventListener('keydown', e => {
  const r = e.target.closest('tr[data-id]'); if (!r) return;
  if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); tlSelect(+r.dataset.id); }
  else if (e.key === 'ArrowDown' || e.key === 'ArrowUp') {
    e.preventDefault(); const n = e.key === 'ArrowDown' ? r.nextElementSibling : r.previousElementSibling;
    if (n) { n.focus(); tlSelect(+n.dataset.id); }
  }
});
async function tlSelect(id) {
  TL.sel = id;
  document.querySelectorAll('#tl-list [data-id]').forEach(el => {
    const on = +el.dataset.id === id; el.classList.toggle('sel', on);
    if (el.tagName === 'TR') el.toggleAttribute('aria-current', on); else el.setAttribute('aria-pressed', on);
  });
  try { TL.cur = await api(`/api/templates/${id}`); } catch (e) { TL.sel = null; TL.cur = null; toast(e.message, true); return loadTemplates(); }
  if (TL.sel === id) tlRenderDetail(TL.cur);
}
/* open a template from the detail pane (e.g. the newer version), switching customer if needed */
async function tlGo(id) {
  const t = await api(`/api/templates/${id}`).catch(e => { toast(e.message, true); return null; }); if (!t) return;
  if (TL.customer !== null && TL.customer.toLowerCase() !== t.customer.toLowerCase()) { TL.customer = t.customer; tlRenderCustomers(); }
  TL.page = 1; await tlLoadList(); await tlSelect(id);
  const r = document.querySelector(`#tl-list [data-id="${id}"]`); if (r) r.scrollIntoView({block: 'nearest'});
}
function tlRenderDetail(t) {
  const jobsMore = t.used - t.jobs.length;
  const pvNote = t.preview === 'uploaded'
    ? `Preview picture added ${esc(tlDate(t.preview_date))}${t.preview_date && t.modified && t.preview_date < t.modified ? ' <span class="warn">older than the file: it may not match</span>' : ''}`
    : t.preview === 'folder' ? `From Template Pictures: ${esc(t.picture_file || '')}, saved ${esc(tlDate(t.preview_date))}${t.preview_date && t.modified && t.preview_date < t.modified ? ' <span class="warn">older than the template: it may not match</span>' : ''}`
    : t.preview === 'auto' ? 'Preview from inside the BarTender file' : '';
  const fam = t.family || [];
  $('#tl-detail').innerHTML = `
    ${t.missing ? '<div class="td-warn" role="alert">The file is no longer on disk. Rescan the folder, or replace it with a new file.</div>' : ''}
    <div class="td-img">${t.has_thumb ? `<img src="${thumbUrl(t.id)}" alt="Preview of ${esc(t.name)}" title="Show larger" onclick="tlShowPic(${t.id})">` : 'No preview yet. Paste a screenshot (Ctrl+V) or add a picture.'}</div>
    <div class="td-pv">${pvNote ? `<span>${pvNote}</span>` : ''}
      <label class="btn sm quiet">${t.preview === 'uploaded' ? 'Change picture' : 'Add picture'}<input type="file" accept="image/*" hidden onchange="tlPreview(${t.id}, this)"></label>
      ${t.preview === 'uploaded' ? `<button type="button" class="btn sm quiet" onclick="tlPreviewReset(${t.id})">Remove added picture</button>` : ''}</div>
    <h2>${esc(t.name)}</h2>
    <div class="td-big"><span>Last modified</span><b>${esc(tlDate(t.modified, true))}</b><small>${esc(tlAge(t.modified))}</small></div>
    ${t.newer ? `<div class="td-old" role="status"><b>A newer file exists.</b> <a onclick="tlGo(${t.newer.id})">${esc(t.newer.name)}</a> was saved ${esc(tlDate(t.newer.modified, true))}. Check which one the job should use.</div>`
      : fam.length ? '<div class="td-ok" role="status">This is the newest file for this label.</div>' : ''}
    <div class="td-path"><span>${esc(t.file_path)}</span><button type="button" class="btn sm quiet" onclick="tlCopyPath()">Copy path</button></div>
    <dl class="td-meta"><dt>Customer</dt><dd>${esc(t.customer)}</dd><dt>Folder</dt><dd>${esc(t.folder || 'Top level')}</dd><dt>Size</dt><dd>${kb(t.size)}</dd>
      <dt>Used on</dt><dd>${t.used ? fmt(t.used) + (t.used === 1 ? ' job' : ' jobs') : 'no jobs yet'}</dd></dl>
    <div class="td-acts">
      <a class="btn primary full" href="/api/templates/${t.id}/download" ${t.missing ? 'aria-disabled="true"' : ''}>Download .btw to edit in BarTender</a>
      <label class="btn">Replace file<input type="file" accept=".btw" hidden onchange="tlReplace(${t.id}, this)"></label>
      <button type="button" class="btn" onclick="tlRename()">Rename</button>
      <button type="button" class="btn" onclick="tlMove()">Move to folder</button>
      <button type="button" class="btn" onclick="tlDuplicate()">Duplicate</button>
      <button type="button" class="btn danger full" onclick="tlRemove()">Remove from library</button></div>
    <p class="td-note">BarTender files can't be edited in the browser. Download, change it in BarTender, then use Replace file. The old file is kept under Previous versions.</p>
    ${fam.length ? `<div class="td-sec"><h3>Other files for this label</h3><ul>${fam.map(f => `<li><a onclick="tlGo(${f.id})">${esc(f.name)}</a><span class="sub">${esc(tlDate(f.modified))}</span></li>`).join('')}</ul></div>` : ''}
    <div class="td-sec"><h3>Used on jobs</h3>${t.jobs.length ? `<ul>${t.jobs.map(j => `<li><a onclick="openJob(${j.id})">${esc(j.customer || '')} ${esc(j.job_ticket || j.job_number)}</a><span class="sub">${esc(j.status)}</span></li>`).join('')}</ul>${jobsMore > 0 ? `<p class="td-note">and ${fmt(jobsMore)} more</p>` : ''}` : '<p class="td-note">No job has copied this template yet.</p>'}</div>
    <div class="td-sec"><h3>Previous versions</h3>${t.versions.length ? `<ul>${t.versions.map(v => `<li><a href="/api/templates/${t.id}/versions/${encodeURIComponent(v.file)}">${esc(tlDate(v.modified, true))}</a><span class="sub">${kb(v.size)}</span></li>`).join('')}</ul>` : '<p class="td-note">None. Replacing the file saves the old one here.</p>'}</div>`;
}
function tlCopyPath() { copyText(TL.cur.file_path).then(() => toast('Path copied')); }

/* changing templates */
async function tlWho() { return operator() || !!(await askName('Who is changing this template?', 'Saved on this PC and shown in the activity log.')); }
let TL_DLG = null;
function tlDialog({title, sub = '', label, value = '', ok = 'OK', list = [], submit}) {
  $('#tp2-title').textContent = title; $('#tp2-sub').textContent = sub; $('#tp2-label').textContent = label; $('#tp2-msg').textContent = '';
  $('#tp2-input').value = value; $('#tp2-ok').textContent = ok;
  $('#tp2-list').innerHTML = list.map(v => `<option value="${esc(v)}">`).join(''); TL_DLG = {submit};
  openOv('ov-tpl'); setTimeout(() => { $('#tp2-input').focus(); $('#tp2-input').select(); }, 30);
}
async function tlDlgDone(ok) {
  if (!ok) { closeOv('ov-tpl'); TL_DLG = null; return; }
  const btn = $('#tp2-ok'); btn.disabled = true;
  try { await TL_DLG.submit($('#tp2-input').value.trim()); closeOv('ov-tpl'); TL_DLG = null; }
  catch (e) { $('#tp2-msg').textContent = e.message; } finally { btn.disabled = false; }
}
$('#tp2-ok').onclick = () => tlDlgDone(true); $('#tp2-cancel').onclick = () => tlDlgDone(false);
$('#tp2-input').addEventListener('keydown', e => { if (e.key === 'Enter') { e.preventDefault(); tlDlgDone(true); } });
async function tlRefresh(selectId) {
  await tlLoadCustomers(); await tlLoadList(); tlSyncControls();
  if (selectId) await tlSelect(selectId);
}
async function tlRename() {
  const t = TL.cur; if (!await tlWho()) return;
  tlDialog({title: 'Rename template', sub: 'Jobs that already have a copy keep their old name. Keep the "Customer - UPC" pattern so matching still finds it.', label: 'File name',
    value: t.name, ok: 'Rename', submit: async v => { await api(`/api/templates/${t.id}/rename`, {method: 'POST', body: {name: v}}); toast('Renamed'); await tlRefresh(t.id); }});
}
async function tlMove() {
  const t = TL.cur; if (!await tlWho()) return;
  const folders = await api('/api/templates/folders').then(d => d.folders.map(f => f.path)).catch(() => []);
  tlDialog({title: 'Move to folder', sub: 'Pick a folder, or type a new name to create one. Leave it blank for the top level.', label: 'Folder',
    value: t.folder, ok: 'Move', list: folders,
    submit: async v => { await api(`/api/templates/${t.id}/move`, {method: 'POST', body: {folder: v}}); toast('Moved'); await tlRefresh(t.id); }});
}
async function tlDuplicate() {
  const t = TL.cur; if (!await tlWho()) return;
  tlDialog({title: 'Duplicate template', sub: 'The copy goes in the same folder. Handy as a starting point for a new customer.', label: 'Name of the copy',
    value: `${t.name} copy`, ok: 'Duplicate', submit: async v => { const d = await api(`/api/templates/${t.id}/duplicate`, {method: 'POST', body: {name: v}}); toast('Copy created'); await tlRefresh(d.id); }});
}
async function tlReplace(id, input) {
  const f = input.files[0]; input.value = ''; if (!f) return;
  if (!await ask({title: 'Replace this template file?', text: `"${TL.cur.name}" will use "${f.name}". The current file is kept under Previous versions. Jobs that already copied it aren't changed.`, ok: 'Replace file'})) return;
  if (!await tlWho()) return;
  const fd = new FormData(); fd.append('file', f);
  try { await api(`/api/templates/${id}/replace`, {method: 'POST', body: fd}); toast('File replaced'); await tlRefresh(id); }
  catch (e) { toast(e.message, true); }
}
async function tlRemove() {
  const t = TL.cur;
  if (!await ask({title: `Remove "${t.name}" from the library?`, text: "The file moves to the _Removed folder inside Master Templates, so it can be put back by hand. Jobs that already copied it aren't affected.", ok: 'Remove template', danger: true})) return;
  if (!await tlWho()) return;
  try { await api(`/api/templates/${t.id}/remove`, {method: 'POST'}); toast('Removed'); TL.sel = null; TL.cur = null; await loadTemplates(); }
  catch (e) { toast(e.message, true); }
}
/* new uploads go in the folder where most of the picked customer's templates already are */
function tlCustFolder() {
  const c = TL.customer && TL.custs ? TL.custs.customers.find(x => x.name.toLowerCase() === TL.customer.toLowerCase()) : null;
  return c ? c.folder || '' : '';
}
async function tlPreviewReset(id) {
  try { await api(`/api/templates/${id}/thumbnail`, {method: 'DELETE'}); toast('Added picture removed'); TL.v = Date.now(); await tlRefresh(id); }
  catch (e) { toast(e.message, true); }
}
/* paste a screenshot (e.g. Win+Shift+S in BarTender, then Ctrl+V here) as the selected template's preview */
document.addEventListener('paste', async e => {
  if (!$('#v-templates').classList.contains('on')) return;
  if (!TL.cur || e.target.closest('input, textarea, [contenteditable]')) return;
  const item = [...(e.clipboardData?.items || [])].find(i => i.type.startsWith('image/')); if (!item) return;
  e.preventDefault();
  const f = item.getAsFile(), fd = new FormData(); fd.append('file', f, 'pasted.png');
  try { await api(`/api/templates/${TL.cur.id}/thumbnail`, {method: 'POST', body: fd}); toast('Preview saved from the clipboard'); TL.v = Date.now(); await tlRefresh(TL.cur.id); }
  catch (err) { toast(err.message, true); }
});
async function tlPreview(id, input) {
  const f = input.files[0]; input.value = ''; if (!f) return;
  const fd = new FormData(); fd.append('file', f);
  try { await api(`/api/templates/${id}/thumbnail`, {method: 'POST', body: fd}); toast('Preview saved'); TL.v = Date.now(); await tlRefresh(id); }
  catch (e) { toast(e.message, true); }
}
$('#tl-upload').onchange = async e => {
  const f = e.target.files[0]; e.target.value = ''; if (!f) return;
  if (!await tlWho()) return;
  const fd = new FormData(); fd.append('file', f); fd.append('folder', tlCustFolder());
  try { const d = await api('/api/templates/upload', {method: 'POST', body: fd}); toast(`Added ${f.name}`); await tlRefresh(d.id); }
  catch (err) { toast(err.message, true); }
};
/* bulk preview pictures: check the zip first, show what matches, then import */
let TL_PICS = null;
$('#tl-pics').onchange = async e => {
  const f = e.target.files[0]; e.target.value = ''; if (!f) return;
  if (!await tlWho()) return;
  const fd = new FormData(); fd.append('file', f); fd.append('apply', '0'); fd.append('replace', '1');
  let d; try { d = await api('/api/templates/thumbnails/import', {method: 'POST', body: fd}); } catch (err) { return toast(err.message, true); }
  TL_PICS = {file: f, check: d}; tlPicsRender(); openOv('ov-timp');
};
function tlPicsRender() {
  const d = TL_PICS.check, rep = $('#ti-replace') ? $('#ti-replace').checked : false;
  const had = d.matched.filter(m => m.had_picture), fresh = d.matched.filter(m => !m.had_picture);
  const n = fresh.length + (rep ? had.length : 0);
  const list = (title, items, open = false) => items.length ? `<details ${open ? 'open' : ''}><summary>${title} (${fmt(items.length)})</summary><ul class="ti-list">${items.map(x => `<li>${x}</li>`).join('')}</ul></details>` : '';
  $('#ti-body').className = 'm-body stack ti-body';
  $('#ti-body').innerHTML = `<p style="margin:0;font-size:13.5px;color:var(--muted)">${esc(TL_PICS.file.name)}: each picture goes to the template with the same name (the extension and upper/lower case don't matter).</p>
    <div class="ti-sum"><div><b>${fmt(fresh.length)}</b>new pictures</div><div><b>${fmt(had.length)}</b>templates already have one</div><div><b>${fmt(d.unmatched.length)}</b>pictures with no matching template</div></div>
    ${had.length ? `<label class="ck" style="display:flex;gap:8px;font-size:13.5px"><input type="checkbox" id="ti-replace" ${rep ? 'checked' : ''} onchange="tlPicsRender()"> Replace the ${fmt(had.length)} picture${had.length === 1 ? '' : 's'} already added</label>` : ''}
    ${list('Will be added', fresh.map(m => esc(m.template)), !had.length && fresh.length <= 30)}
    ${list(rep ? 'Will be replaced' : 'Kept as they are', had.map(m => esc(m.template)))}
    ${list('No template with this name', d.unmatched.map(esc), true)}
    ${list('Skipped', d.bad.map(b => `${esc(b.file)} <span class="sub">(${esc(b.why)})</span>`))}`;
  $('#ti-ok').textContent = n ? `Import ${fmt(n)} picture${n === 1 ? '' : 's'}` : 'Nothing to import';
  $('#ti-ok').disabled = !n; $('#ti-msg').textContent = '';
}
async function tlPicsApply(btn) {
  const fd = new FormData(); fd.append('file', TL_PICS.file); fd.append('apply', '1');
  fd.append('replace', $('#ti-replace') && $('#ti-replace').checked ? '1' : '0');
  btn.disabled = true;
  try {
    const d = await api('/api/templates/thumbnails/import', {method: 'POST', body: fd});
    closeOv('ov-timp'); toast(`Imported ${fmt(d.matched.length)} picture${d.matched.length === 1 ? '' : 's'}`);
    TL.v = Date.now(); await tlRefresh(TL.sel);
  } catch (e) { $('#ti-msg').textContent = e.message; } finally { btn.disabled = false; }
}
async function syncTemplates(btn) {
  btn.disabled = true; btn.textContent = 'Scanning…';
  try { const d = await api('/api/templates/sync', {method: 'POST'}); toast(`Found ${fmt(d.found)} templates. ${d.added} added, ${d.hidden} no longer on disk.`); if (d.warning) toast(d.warning, true); await loadTemplates(); }
  catch (e) { toast(e.message, true); } finally { btn.disabled = false; btn.textContent = 'Rescan folder'; }
}

/* ───────────────────────── settings ───────────────────────── */
async function loadSettings() {
  await loadMeta(); const s = META.settings;
  $('#s-operator').value = operator(); $('#s-btw').value = s.btw_template_dir; $('#s-pics').value = s.template_pictures_dir || ''; $('#s-ovg').value = s.default_overage_pct; $('#s-autoarch').value = s.auto_archive_hours; $('#s-autoarch-cx').checked = s.auto_archive_cancelled;
  $('#s-rroll').value = s.ribbon_roll_m; $('#s-rgap').value = s.ribbon_gap_in; $('#s-rwaste').value = s.ribbon_waste_pct;
  $('#s-bdir').value = s.backup_dir; $('#s-bint').value = s.backup_interval_hours; $('#s-bkeep').value = s.backup_keep; $('#s-bauto').value = s.backup_auto ? '1' : '0';
  $('#s-printers').value = s.printers || ''; $('#s-encoders').value = s.encoders || '';
  loadDataPanel(); loadBackups(); showHelperState(); showPrintState(); loadRewind(); loadFloorLink();
  setSettingsSection(pref('setsec', 'data'));
}
/* Default name on this PC: kept in this browser only, saved as soon as the box is left. */
function saveOperator(inp) {
  const v = inp.value.trim().slice(0, 40); inp.value = v;
  const m = $('#s-operator-msg');
  try { if (v) localStorage.setItem('jm_operator', v); else localStorage.removeItem('jm_operator'); }
  catch (_) { m.className = 'fieldmsg bad'; m.textContent = 'This browser would not save the name.'; return; }
  m.className = 'fieldmsg ok'; m.textContent = v ? `Saved. Actions on this PC are offered as ${v}.` : 'Cleared. The app will ask for a name each time.';
}
/* sections-logic:start */
/* Which Tools / Settings section to show from the saved choice (tests/tools_settings_test.js). */
const SECTION_ALIASES = {backup: 'data'};   // "Backup schedule" was merged into Backups
function pickSection(saved, keys, fallback) {
  const k = SECTION_ALIASES[saved] || saved;
  return keys.includes(k) ? k : fallback;
}
/* sections-logic:end */
const navKeys = (sel, attr) => [...document.querySelectorAll(sel + ' button[' + attr + ']')].map(b => b.getAttribute(attr));
let RB_INV = null;
async function loadRibbonNeeds() {
  const box = $('#rb-needs');
  try { RB_INV = await api('/api/ribbon/inventory'); } catch (e) { box.innerHTML = `<p class="fieldmsg bad">${esc(e.message)}</p>`; return; }
  const d = RB_INV, n = v => (Math.round(v * 100) / 100).toLocaleString();
  const ST = {short: ['bad', 'Short'], low: ['warn', 'Reorder'], ok: ['ok', 'OK']};
  const rows = d.ribbons.map((g, i) => `<tr class="rbrow-${g.state}">
      <td class="rb-name" title="${esc(g.code)}">${g.color ? `<span class="rb-color">${esc(g.color)}</span> <span class="data">${esc(g.code.replace(/^RL GENIUS CSO /, '').replace(/x300m$/, ''))}</span>` : `<b class="data">${esc(g.code)}</b>`}</td><td>${esc(g.width || '')}</td>
      <td><input class="i rb-num" id="rb-oh-${i}" type="number" min="0" step="0.5" value="${g.on_hand}" aria-label="Rolls on hand of ${esc(g.code)} ${esc(g.width)}"
        onkeydown="if(event.key==='Enter')rbSave(${i},'count')"></td>
      <td><span class="rb-acts"><button class="btn sm quiet" onclick="rbAdjust(${i}, 1)" title="Rolls received">+ In</button><button class="btn sm quiet" onclick="rbAdjust(${i}, -1)" title="Rolls used">− Out</button></span></td>
      <td class="num" title="${esc(g.jobs.map(x => x.job + ': ' + x.rolls).join(', '))}">${g.needed ? n(g.needed) : '—'}${g.jobs.length ? ` <small>(${g.jobs.length} job${g.jobs.length > 1 ? 's' : ''})</small>` : ''}</td>
      <td class="num"><b>${n(g.after)}</b></td>
      <td><input class="i rb-num" id="rb-ro-${i}" type="number" min="0" step="0.5" value="${g.reorder_at ?? ''}" placeholder="—" aria-label="Reorder at"
        onkeydown="if(event.key==='Enter')rbSave(${i},'reorder')"></td>
      <td><span class="rb-st ${ST[g.state][0]}">${ST[g.state][1]}</span></td>
      <td><button class="btn sm" onclick="rbSave(${i})">Save</button></td></tr>`).join('');
  box.innerHTML = `<div style="overflow:auto"><table class="dtab rb-inv"><thead><tr><th>Ribbon</th><th>Width</th><th>On hand</th><th></th>
      <th class="num">Jobs need</th><th class="num">Left</th><th>Reorder</th><th>Status</th><th></th></tr></thead><tbody>${rows}</tbody></table></div>`
    + (d.missing.length ? `<details style="margin-top:10px"><summary>${d.missing.length} open job${d.missing.length > 1 ? 's are' : ' is'} not counted (no material or label size)</summary><p class="d">${d.missing.map(x => `<a onclick="openJob(${x.id})">${esc(x.job)}</a> (${esc(x.why)})`).join(', ')}.</p></details>` : '')
    + (d.log.length ? `<details style="margin-top:10px"><summary>Recent changes</summary><table class="dtab"><tbody>${d.log.map(l =>
        `<tr><td class="nw">${esc(l.ts)}</td><td><span class="data">${esc(l.code)}</span> ${esc(l.width)}</td><td class="num">${l.change > 0 ? '+' : ''}${n(l.change)}</td><td class="num">${n(l.on_hand)} on hand</td><td>${esc(l.note || '')}</td><td>${esc(l.who || '')}</td></tr>`).join('')}</tbody></table></details>` : '')
    + `<div style="margin-top:10px"><button class="btn sm" onclick="loadRibbonNeeds()">Refresh</button></div>`;
}
async function rbPost(body) {
  try { await api('/api/ribbon/inventory', {method: 'POST', body: {...body, operator: operator()}}); toast('Ribbon inventory saved'); }
  catch (e) { toast(e.message, true); }
  loadRibbonNeeds();
}
function rbSave(i) {
  const g = RB_INV.ribbons[i], oh = $('#rb-oh-' + i).value, ro = $('#rb-ro-' + i).value;
  const body = {code: g.code, width: g.width, reorder_at: ro};
  if (oh !== '' && +oh !== g.on_hand) body.on_hand = oh;
  rbPost(body);
}
async function rbAdjust(i, sign) {
  const g = RB_INV.ribbons[i], inn = sign > 0;
  const saved = await ask({title: inn ? 'Rolls received' : 'Rolls used', ok: inn ? 'Add rolls' : 'Take off rolls',
    html: `<p>${esc(g.code)} ${esc(g.width || '')}. On hand now: ${g.on_hand}.</p>
      <label class="f">How many rolls?<input class="i" id="rb-n" type="number" min="0" step="0.5" value="1" onkeydown="if(event.key==='Enter'){event.preventDefault();$('#ask-ok').click()}"></label>`,
    run: async () => {
      const n = +$('#rb-n').value;
      if (!(n > 0)) throw new Error('Type how many rolls');
      await api('/api/ribbon/inventory', {method: 'POST', body: {code: g.code, width: g.width, add: sign * n, note: inn ? 'received' : 'used', operator: operator()}});
    }});
  if (saved) { toast('Ribbon inventory saved'); loadRibbonNeeds(); }
}
function setToolsSection(k) {
  k = pickSection(k, navKeys('#tool-nav', 'data-tool'), 'roll');
  setPref('toolsec', k);
  document.querySelectorAll('#tool-nav button').forEach(b => { const on = b.dataset.tool === k; b.classList.toggle('on', on); b.setAttribute('aria-current', on ? 'page' : 'false'); });
  document.querySelectorAll('#v-tools .panel[data-tool]').forEach(el => el.classList.toggle('show', el.dataset.tool === k));
  if (k === 'ribbon' && META) loadRibbonNeeds();
}
setToolsSection(pref('toolsec', ''));
function setSettingsSection(k) {
  k = pickSection(k, navKeys('#set-nav', 'data-sec'), 'data');
  setPref('setsec', k);
  document.querySelectorAll('#set-nav button').forEach(b => { const on = b.dataset.sec === k; b.classList.toggle('on', on); b.setAttribute('aria-current', on ? 'page' : 'false'); });
  document.querySelectorAll('#v-settings .panel[data-sec]').forEach(el => el.classList.toggle('show', el.dataset.sec === k));
  if (k === 'stock') stockSearch();
}
async function saveShared(btn) {
  btn.disabled = true;
  try { await api('/api/settings', {method: 'POST', body: {btw_template_dir: $('#s-btw').value.trim(), template_pictures_dir: $('#s-pics').value.trim(), default_overage_pct: $('#s-ovg').value || 0, auto_archive_hours: $('#s-autoarch').value === '' ? 32 : $('#s-autoarch').value, auto_archive_cancelled: $('#s-autoarch-cx').checked,
    ribbon_roll_m: $('#s-rroll').value, ribbon_gap_in: $('#s-rgap').value, ribbon_waste_pct: $('#s-rwaste').value}}); await loadMeta(); toast('Shared settings saved'); }
  catch (e) { toast(e.message, true); } finally { btn.disabled = false; }
}
async function saveEncoders() {
  try { await api('/api/settings', {method: 'POST', body: {encoders: $('#s-encoders').value}}); await loadMeta(); $('#s-encoders').value = META.settings.encoders; toast('Encoder names saved'); ENCODERS_LOADED = false; await loadEncoders(); if (WORK) renderWorkKeep(); }
  catch (e) { toast(e.message, true); }
}
async function savePrinters() {
  try { await api('/api/settings', {method: 'POST', body: {printers: $('#s-printers').value}}); await loadMeta(); $('#s-printers').value = META.settings.printers; toast('Printers saved'); loadPrinters(); }
  catch (e) { toast(e.message, true); }
}
function copyPlain(btn) { copyText(btn.dataset.path); toast('Path copied'); }
/* backups-logic:start */
/* The Backups health card: level, title and plain lines from /api/data/status (tests/backups_test.js). */
const BK_TITLES = {ok: '✓ Backups are healthy', warn: '⚠ Backups need attention', bad: '✗ Backups are not safe'};
function bkSummary(b, health, warnings) {
  const v = b.verify, lines = [];
  let level = (health && BK_TITLES[health.level]) ? health.level : 'warn';
  if (v && v.ok === false) level = 'bad';  // a failed check outranks the schedule's view of health
  lines.push(b.newest ? `Last backup ${b.age_text}: ${b.newest.file} (${b.newest.size})` : 'No backups yet');
  lines.push(!v ? 'Not checked since the app started' : v.ok ? `Last check passed: ${v.file}` : `Last check failed: ${v.error || v.integrity || 'the zip is damaged'}`);
  lines.push(`Going to ${b.dir}, ${b.explicit ? 'on the share' : 'on this PC only'}`);
  lines.push(b.auto ? `Automatic every ${b.interval_hours} h, keeping the newest ${b.keep}` : 'Automatic backups are off');
  const same = t => t.toLowerCase().replace(/backups/g, 'backup').replace(/[^a-z0-9]/g, '');
  const shown = new Set(lines.map(same));
  // Same words as the note at the top of the screen when the health check gives them (one wording per state).
  const title = level !== 'ok' && health && health.level === level && health.text ? BK_TITLES[level].slice(0, 2) + health.text : BK_TITLES[level];
  return {level, title, lines, warnings: (warnings || []).filter(w => !shown.has(same(w.text))).map(w => ({level: w.level, text: w.text}))};
}
/* backups-logic:end */
async function loadDataPanel() {
  let d;
  try { d = await api('/api/data/status'); } catch (e) {
    $('#bk-card').dataset.level = 'bad'; $('#bk-title').textContent = "✗ Couldn't check backups";
    $('#dp-warn').innerHTML = `<div class="dwarn bad">${esc(e.message)}</div>`; return;
  }
  const sum = bkSummary(d.backups, d.health, d.warnings);
  $('#bk-card').dataset.level = sum.level;
  $('#bk-title').textContent = sum.title;
  $('#dp-bk').innerHTML = sum.lines.map(l => `<li>${esc(l)}</li>`).join('');
  $('#dp-warn').innerHTML = sum.warnings.map(w => `<div class="dwarn ${esc(w.level)}">${esc(w.text)}</div>`).join('')
    + (sum.warnings.length ? `<div class="dwarn-help">${helpLink('jm/backups', 'What to do about these warnings')}</div>` : '');
  $('#dp-count').textContent = d.stores.length;
  $('#dp-rows').innerHTML = d.stores.map(x => `<tr><td><b>${esc(x.name)}</b></td>
    <td>${esc(x.holds)}${x.detail ? `<div class="sub2">${esc(x.detail)}</div>` : ''}</td>
    <td><div class="pth">${esc(x.path)}</div>${x.path.includes(':') || x.path.includes('/') || x.path.includes('\\') ? `<button class="btn sm quiet" data-path="${esc(x.path)}" onclick="copyPlain(this)">Copy path</button>` : ''}</td>
    <td><span class="st ${x.level}">${esc(x.status)}</span></td><td>${esc(x.backup)}</td></tr>`).join('');
}
async function verifyBackup(btn) {
  const m = $('#dp-verify'); m.className = 'fieldmsg'; m.textContent = ''; btn.disabled = true;
  try {
    const v = await api('/api/backups/verify', {method: 'POST'});
    m.className = 'fieldmsg ' + (v.ok ? 'ok' : 'bad');
    m.textContent = v.ok ? `✓ ${v.file}: the zip is sound, the database passes SQLite's integrity check, and the serial history is complete for ${fmt(v.upcs_checked)} UPCs (${fmt(v.jobs)} jobs, ${fmt(v.serial_ranges)} serial ranges, ${fmt(v.registry_files)} registry files).`
      : `✗ ${v.file}: ${v.error || v.integrity || 'damaged'}. Make a new backup now.`;
    loadDataPanel();
  } catch (e) { m.className = 'fieldmsg bad'; m.textContent = e.message; } finally { btn.disabled = false; }
}
function showBackupStatus(b) {
  const el = $('#backup-status'); if (!el) return;
  if (!b || b.level === 'ok') { el.hidden = true; el.textContent = ''; return; }
  el.hidden = false; el.textContent = '⚠ ' + b.text; el.className = 'conn ' + (b.level === 'bad' ? 'bad' : 'warn');
}
async function saveBackup(btn) {
  btn.disabled = true;
  try { await api('/api/settings', {method: 'POST', body: {backup_dir: $('#s-bdir').value, backup_interval_hours: $('#s-bint').value || 6, backup_keep: $('#s-bkeep').value || 60, backup_auto: $('#s-bauto').value}}); toast('Backup settings saved'); loadBackups(); loadDataPanel(); loadMeta(); }
  catch (e) { toast(e.message, true); } finally { btn.disabled = false; }
}
async function backupNow(btn) {
  btn.disabled = true; btn.textContent = 'Backing up…';
  try { const r = await api('/api/backups', {method: 'POST'}); toast(`Backed up and checked: ${r.file}`); loadBackups(); if ($('#dp-rows')) loadDataPanel(); loadMeta(); }
  catch (e) { toast(e.message, true); } finally { btn.disabled = false; btn.textContent = 'Back up now'; }
}
async function loadBackups() {
  const d = await api('/api/backups'), BK_SHOW = 5;
  $('#blist').innerHTML = !d.reachable ? `<div class="bk-bad">Backup folder not reachable: ${esc(d.dir)}</div>`
    : d.backups.length ? d.backups.map((b, i) => `<div class="bk-row"${i >= BK_SHOW ? ' hidden' : ''}><span class="data">${esc(b.file)}</span><span>${esc(b.modified || '')} · ${fmt(b.size_kb)} KB</span></div>`).join('')
      + (d.backups.length > BK_SHOW ? `<button class="btn sm quiet bk-more" onclick="bkShowMore(this)">Show ${d.backups.length - BK_SHOW} more</button>` : '')
    : '<div class="bk-empty">No backups yet.</div>';
}
function bkShowMore(btn) {
  const rows = [...btn.parentNode.querySelectorAll('.bk-row[hidden]')];
  rows.forEach(r => r.hidden = false);
  if (rows[0]) { rows[0].tabIndex = -1; rows[0].focus(); }  // keep keyboard focus in the list
  btn.remove();
}

/* ───────────────────────── notes (shared by drawer + roll tracking) ───────────────────────── */
function ago(ts) {
  if (!ts) return '';
  const d = new Date(ts.replace(' ', 'T')), s = (Date.now() - d) / 1000;
  if (s < 60) return 'just now';
  if (s < 3600) return Math.floor(s / 60) + ' min ago';
  if (s < 86400 && d.getDate() === new Date().getDate()) return d.toTimeString().slice(0, 5);
  return ts.slice(5, 10).replace('-', '/') + ' ' + ts.slice(11, 16);
}
function composerHtml(ctx, rolls, sel = '') {
  return `<div class="composer">
    <textarea id="${ctx}-note-body" placeholder="Add a note: lane issue, swapped inlay roll, customer request…" maxlength="2000"></textarea>
    <div class="row">
      <select class="i" id="${ctx}-note-roll" aria-label="Note is about" data-for="${sel}">
        <option value="">Whole job</option>${(rolls || []).map(r => `<option value="${r.roll_number}" ${String(sel) === String(r.roll_number) ? 'selected' : ''}>Roll ${r.roll_number}</option>`).join('')}
      </select>
      <label class="ck"><input type="checkbox" id="${ctx}-note-imp"> Important</label>
      <button class="btn sm primary" onclick="addNote('${ctx}')">Add note</button>
    </div></div>`;
}
function notesHtml(notes) {
  if (!notes || !notes.length) return '<div style="color:var(--muted);font-size:13px">No notes yet.</div>';
  return notes.map(n => `<div class="note ${n.important ? 'important' : ''}">
    <div class="m"><b style="color:var(--ink)">${esc(n.author || 'Someone')}</b><span>${ago(n.created_at)}</span>
      ${n.roll_number ? `<span class="tag">Roll ${n.roll_number}</span>` : ''}${n.important ? '<span class="tag" style="color:var(--amber)">Important</span>' : ''}
      <span class="acts"><button onclick="toggleImportant(${n.id}, ${n.important ? 0 : 1})">${n.important ? 'Unmark' : 'Mark important'}</button>
      <button onclick="deleteNote(${n.id})">Delete</button></span></div>
    <p>${esc(n.body)}</p></div>`).join('');
}
function noteJobId(ctx) { return ctx === 'd' ? CURRENT.job.id : WORK.job.id; }
async function addNote(ctx) {
  const body = $(`#${ctx}-note-body`).value.trim();
  if (!body) return $(`#${ctx}-note-body`).focus();
  const who = await askName('Who is adding this note?'); if (!who) return;
  try {
    await api(`/api/jobs/${noteJobId(ctx)}/notes`, {method: 'POST', body: {
      body, author: who, roll_number: +$(`#${ctx}-note-roll`).value || null, important: $(`#${ctx}-note-imp`).checked}});
    $(`#${ctx}-note-body`).value = ''; $(`#${ctx}-note-imp`).checked = false;
    toast('Note added'); afterNoteChange();
  } catch (e) { toast(e.message, true); }
}
async function toggleImportant(id, imp) {
  try { await api('/api/notes/' + id, {method: 'PATCH', body: {important: !!imp}}); afterNoteChange(); }
  catch (e) { toast(e.message, true); }
}
async function deleteNote(id) {
  if (!await ask({title: 'Delete this note?', ok: 'Delete note', danger: true})) return;
  try { await api('/api/notes/' + id, {method: 'DELETE'}); afterNoteChange(); }
  catch (e) { toast(e.message, true); }
}
function afterNoteChange() {
  if ($('#v-rolls').classList.contains('on') && WORK) { openWork(WORK.job.id); loadFloor(true); }
  if (CURRENT && jobOpen()) openJob(CURRENT.job.id);
  if ($('#v-jobs').classList.contains('on')) loadFeed();
}

/* ───────────────────────── uploads ───────────────────────── */
async function uploadFiles(jobId, input) {
  if (!input.files.length) return;
  const fd = new FormData(); fd.append('folder', $('#up-folder').value);
  [...input.files].forEach(f => fd.append('files', f));
  try { const r = await api(`/api/jobs/${jobId}/upload`, {method: 'POST', body: fd}); toast(`Added ${r.saved.join(', ')}`); openJob(jobId); }
  catch (e) { toast(e.message, true); }
  input.value = '';
}

/* ───────────────────────── who did it? (asked when it matters) ───────────────────────── */
let NM_RESOLVE = null;
function askName(title, sub = '', initial = operator()) {
  return new Promise(resolve => {
    $('#nm-title').textContent = title; $('#nm-sub').textContent = sub; $('#nm-msg').textContent = '';
    $('#nm-input').value = initial; NM_RESOLVE = resolve; openOv('ov-name');
    setTimeout(() => { $('#nm-input').focus(); $('#nm-input').select(); }, 30);
  });
}
function nmDone(ok) {
  const v = $('#nm-input').value.trim();
  if (ok && !v) { $('#nm-msg').textContent = 'Enter a name'; return; }
  if (ok) localStorage.setItem('jm_operator', v);
  closeOv('ov-name'); const r = NM_RESOLVE; NM_RESOLVE = null; if (r) r(ok ? v : null);
}
$('#nm-ok').onclick = () => nmDone(true);
$('#nm-cancel').onclick = () => nmDone(false);
$('#nm-input').addEventListener('keydown', e => { if (e.key === 'Enter') { e.preventDefault(); nmDone(true); } if (e.key === 'Escape') { e.stopPropagation(); nmDone(false); } });

/* ───────────────────────── roll tracking page ───────────────────────── */
/* roll-tracker-logic:start */
function rtRowAction(st, pick, namesOn) {
  pick = pick || {};
  const kind = st === 'pending' ? 'start' : st === 'running' ? 'complete' : null;
  const missing = {printer: kind === 'start' && !pick.printer, name: !!namesOn && kind !== null && !pick.name};
  return {kind, ready: kind !== null && !missing.printer && !missing.name, missing};
}
function rtNeedText(n, missing) {
  const what = missing.printer && missing.name ? 'a printer and your name' : missing.name ? 'your name' : 'a printer';
  return 'Roll ' + n + ': pick ' + what + ' first.';
}
function rtEpcTail(epcStart, epcEnd) {
  return epcStart && epcEnd ? String(epcStart).slice(-5) + '\u2013' + String(epcEnd).slice(-5) : '\u2014';
}
function rtNextOpen(rolls, n, isDoneFn) {
  const open = rolls.filter(r => r.roll_number !== n && !isDoneFn(r));
  const after = open.find(r => r.roll_number > n);
  const hit = after || open[0];
  return hit ? hit.roll_number : null;
}
/* The name offered on a roll: this PC's saved name, but only when it is one of the encoder names. It stays visible in
   the Name box, so whoever is at the PC can see who an action will be signed as and change it. */
function rtDefaultName(stored, encoders) {
  const k = String(stored || '').trim().toLowerCase();
  return (k && (encoders || []).find(x => String(x).trim().toLowerCase() === k)) || '';
}
function rtPick(pick, dflt) {
  const p = {...(pick || {})};
  if (p.name === undefined) p.name = dflt || '';
  return p;
}
/* roll-tracker-logic:end */
/* db-guide-logic:start */
/* Plain helpers for the database guide (tested in tests/db_guide_test.js). g is db_guide from /api/jobs/<id>. */
const DB_STATE = {ok: ['Clear to print', 'st-complete'], soon: ['Change soon', 'st-pending'], action: ['Action needed', 'st-pending'], error: ['Stop', 'bad']};
function dbState(status) { const s = DB_STATE[status] || DB_STATE.ok; return {word: s[0], cls: s[1]}; }
function dbFile(g, key) { return (g && g.files || []).find(f => f.key === key) || null; }
function dbFileWords(f) { return f ? f.label + (f.name ? ' (' + f.name + ')' : '') : ''; }
/* The badge on a roll row: where this roll changes database, or null. */
function dbRowBadge(g, n) {
  if (!g || !g.multi) return null;
  const c = (g.changes || []).filter(x => x.roll_number === n);
  if (!c.length) return null;
  const f = dbFile(g, c[0].to_key), short = f ? f.short : '';
  const lbl = x => (dbFile(g, x.to_key) || {}).label || 'the next database', at = x => Number(x.at).toLocaleString('en-US');
  // a roll can start one database and switch to the next part way: the line names every change, in order
  const line = c.map((x, i) => (i ? 'switch to ' : x.inside ? 'Switch to ' : 'Load ') + lbl(x) + (x.inside ? ` at label ${at(x)}` + (i || c.length > 1 ? '' : ` of roll ${n}`) : ` before roll ${n}`)).join(', then ');
  return c[0].inside ? {text: '\u21C4 ' + short + ' @' + c[0].at, cross: true, line, title: 'Switch to ' + dbFileWords(f) + ' at label ' + at(c[0]) + ' of this roll'}
    : {text: '\u25B6 ' + short, cross: false, line, title: 'This roll starts ' + dbFileWords(f)};
}
/* What the roll prints, one line per database it uses. */
function dbRollLines(g, n) {
  const segs = g && g.rolls ? g.rolls[String(n)] || [] : [];
  return segs.map((s, i) => ({key: s.key, file: dbFile(g, s.key), from: s.from, to: s.to, at: s.at, count: s.count, switchAt: i > 0 ? s.at : null}));
}
/* The databases drawn in the panel. A long job shows the done ones as a count, then the database in use and the next
   two, then a count of the rest; all of them once opened. Returns {before, list, after}. */
const DB_TILES = 6;
function dbTiles(g, all) {
  const f = g.files || [];
  if (all || f.length <= DB_TILES) return {before: 0, list: f, after: 0};
  const at = Math.max(0, f.findIndex(x => x.key === g.current.key)), from = Math.max(0, Math.min(at, f.length - 3));
  const list = f.filter((x, i) => (i >= from && i < from + 3) || x.missing || x.state === 'active');
  const first = f.indexOf(list[0]);
  return {before: first, list, after: f.length - first - list.length};
}
/* Where one database stands: the word on its tile. */
function dbTileState(g, f) {
  if (f.missing) return {word: 'Missing', cls: 'bad'};
  if (f.state === 'done') return {word: 'Done', cls: 'done'};
  if (f.key === g.current.key) return {word: f.printing || f.produced ? 'In use' : 'Load first', cls: 'now'};
  if (f.state === 'active') return {word: 'In use', cls: 'now'};
  if (g.next && g.next.to_key === f.key) return {word: 'Next', cls: 'nx'};
  return {word: 'Later', cls: ''};
}
/* Running roll waiting on a switch confirmation, or null. */
function dbRollSwitch(g, n) { return (g && g.switches || []).find(s => s.roll_number === n) || null; }
/* db-guide-logic:end */
let FLOOR = [], FLOOR_FILTER = pref('floor_filter', 'running'), WORK = null, WORK_ROLL = null, ROLL_FILTER = 'all', RECS = {};
let PRINTERS = {printers: [], busy: []};
function setRollFilter(k) { ROLL_FILTER = k; renderWorkKeep(); }
function setFloorFilter(k) { FLOOR_FILTER = k; setPref('floor_filter', k); renderFloor(); }
const FFILTERS = [['all', 'All', () => true], ['running', 'Active', j => j.status === 'In Progress'], ['queued', 'Queued', j => j.status === 'Pending'],
  ['hold', 'On hold', j => j.status === 'On Hold']];
/* Encoder names come from Settings (GET /api/floor/config), loaded once. Empty list: no Name pickers, actions ask by popup. */
let ENCODERS = [], ENCODERS_LOADED = false;
async function loadEncoders() {
  if (ENCODERS_LOADED) return;
  try { ENCODERS = (await api('/api/floor/config')).encoders || []; ENCODERS_LOADED = true; } catch (_) { /* try again next load */ }
}
async function loadFloor(keepWork) {
  let d;
  try { d = await api('/api/floor'); }
  catch (e) {
    loadErr('floor-err', 'jobs', e, () => loadFloor(keepWork));
    if (!FLOOR.length) $('#floor-cards').innerHTML = '<div class="empty" style="padding:24px 10px">Jobs could not be loaded.</div>';
    return;
  }
  loadErr('floor-err'); FLOOR = d.jobs;
  await Promise.all([loadPrinters(), loadEncoders()]);
  renderFloor();
  if (WORK && !keepWork) openWork(WORK.job.id, true);
  else if (!WORK && !WORK_WANT && $('#v-rolls').classList.contains('on') && innerWidth > 1100) {   // desktop, nothing picked yet: open the job at the top
    const first = document.querySelector('#floor-cards .fc');        // (the most recently touched running job)
    if (first) first.click();
  }
}
function renderFloor() {
  if (!FFILTERS.some(f => f[0] === FLOOR_FILTER)) FLOOR_FILTER = 'running';
  $('#floor-sel').innerHTML = FFILTERS.map(([k, l, f]) =>
    `<option value="${k}" ${k === FLOOR_FILTER ? 'selected' : ''}>${l} (${FLOOR.filter(f).length})</option>`).join('');
  const q = $('#q-floor').value.toLowerCase().trim();
  const f = FFILTERS.find(x => x[0] === FLOOR_FILTER)[2];
  const rows = FLOOR.filter(f).filter(j => !q || [j.job_ticket, j.customer, j.title, j.upc, j.job_number].join(' ').toLowerCase().includes(q));
  $('#floor-cards').innerHTML = rows.length ? rows.map(j => {
    const total = j.roll_total || 0, pct = total ? j.roll_done / total * 100 : 0;
    const runN = (j.running_rolls ? j.running_rolls.split(',').length : 0) + (j.paused_count || 0);
    const due = j.due_date ? ` \u00b7 due ${esc(dueMD(j.due_date))}` : '';
    const sub = j.status === 'On Hold' ? 'On hold'
      : j.running_rolls ? esc(runnersText(j.running_rolls)) + due
      : j.paused_count ? `${j.paused_count} left in progress${due}`
      : (j.status === 'Pending' ? 'Queued' : 'Nothing running') + due;
    return `<button class="fc ${WORK && WORK.job.id === j.id ? 'on' : ''}" onclick="openWork(${j.id})">
      <span class="fc-l1"><b>${esc(j.customer)}</b><span class="pill ${stc(j.status)}">${esc(j.status)}</span></span>
      <span class="fc-l2"><span class="tk">${esc(j.job_ticket || j.job_number)}</span><span class="ti">${esc(j.title)}</span><span class="fr">${j.roll_done}/${total}</span></span>
      <span class="fc-bar"><i style="width:${pct}%"></i><i class="r" style="width:${total ? runN / total * 100 : 0}%"></i></span>
      <span class="fc-l3">${sub}${j.important_count ? `<span class="flag"> \u00b7 ${j.important_count} important</span>` : ''}</span>
    </button>`;
  }).join('') : `<div class="empty" style="padding:24px 10px">${q ? 'No jobs match.' : FLOOR_FILTER === 'running' ? 'No jobs are running. Start one from Queued.' : 'Nothing here.'}</div>`;
}
$('#q-floor').addEventListener('input', debounce(renderFloor, 150));
function dueMD(d) {
  const iso = dueIso(d); return iso ? iso.slice(5, 7) + '/' + iso.slice(8, 10) : d;
}
function runnersText(s) {
  return s.split(',').map(x => { const [n, w, p] = x.split(':'); return `Roll ${n} ${p ? 'on ' + p : '(no printer)'}${w ? ', ' + w : ''}`; }).join('; ');
}
async function loadPrinters() {
  try { PRINTERS = await api('/api/printers'); } catch (_) { /* keep what we had */ }
}
const busyOn = (name, job, roll) => PRINTERS.busy.find(b => b.printer.toLowerCase() === name.toLowerCase() && !(b.job_id === job && b.roll_number === roll));

function trackJob(id) { closeDrawer(); showView('rolls'); openWork(id); }

const workBusy = () => { const a = document.activeElement, p = $('#pausebox');
  return !!((a && a.closest && a.closest('#work') && a.matches('input,textarea,select')) || (p && p.classList.contains('on'))); };
/* The job somebody asked for and is still loading. Only the last one asked for is drawn, and a background refresh or
   the "open the top job" on arrival never replaces it. */
let WORK_WANT = null;
async function openWork(id, quiet) {
  if (quiet) { if (WORK_WANT) return; } else WORK_WANT = {id};
  const want = WORK_WANT;
  let d;
  try { d = await api('/api/jobs/' + id); }
  catch (e) { if (!quiet && WORK_WANT === want) { WORK_WANT = null; toast(e.message, true); } return; }
  if (WORK_WANT !== want) return;
  WORK_WANT = null;
  const draft = noteDraft();
  const sameJob = WORK && WORK.job.id === id;
  if (quiet && sameJob && workBusy()) return;   // background refresh: don't wipe an open dropdown or a typed note
  if (!sameJob) {
    WORK_ROLL = null; ROLL_FILTER = 'all'; ROW_NEED = null; PANEL_NAME = null; PANEL_NEED = false;
    Object.keys(ROW_PICK).forEach(k => { if (!k.startsWith(id + ':')) delete ROW_PICK[k]; });
  }
  WORK = d; renderWork();
  if (sameJob) noteDraftRestore(draft);
  renderFloor();
  if (!quiet && !sameJob) {   // narrow screens stack the job list above the job: bring the job into view
    const w = $('#work'), l = document.querySelector('.floor-list');
    if (w && l && w.getBoundingClientRect().top >= l.getBoundingClientRect().bottom - 1) w.scrollIntoView({block: 'start', behavior: 'smooth'});
  }
}
// "In progress" = started or left unfinished (older "paused" rolls count as in progress).
const RSTATE = r => isDone(r) ? 'done' : (r.status === 'running' || r.status === 'paused') ? 'running' : 'pending';
const RLABEL = {pending: 'Not started', running: 'In progress', done: 'Done'};
const RGLYPH = {pending: '○', running: '▶', done: '✓'};   // not shown with colour alone
function pickDefaultRoll(rolls) {
  const me = operator();
  const f = pred => rolls.find(pred);
  const r = f(x => RSTATE(x) === 'running' && x.started_by === me) || f(x => RSTATE(x) === 'running')
         || f(x => !isDone(x)) || rolls[0];
  return r ? r.roll_number : null;
}
/* Rolls are listed as rectangles joined into one continuous rail (green done, blue in progress, grey waiting).
   Past 10 rolls they cascade into blocks of 10 whose headers show that block's progress; numbering keeps
   counting on from one block to the next, and finished blocks fold away. */
const BATCH = 10, BATCH_OPEN = {};
function toggleBatch(b) {
  const k = WORK.job.id + ':' + b, el = document.querySelector(`.rb[data-b="${b}"]`);
  BATCH_OPEN[k] = el.classList.contains('closed'); renderWorkKeep();
}
/* Record numbers: what an encoder types into BarTender ("print records 1 to 500"). A roll's records follow on from
   the rolls before it. When the job's database is split into files of qty_db rows, numbering restarts in each file. */
function recSegs(before, qty, qdb) {
  const segs = []; let a = before + 1; const end = before + qty;
  while (a <= end) {
    const file = qdb ? Math.floor((a - 1) / qdb) + 1 : 1, fileEnd = qdb ? file * qdb : end, b = Math.min(end, fileEnd);
    segs.push({file, from: qdb ? (a - 1) % qdb + 1 : a, to: qdb ? (b - 1) % qdb + 1 : b}); a = b + 1;
  }
  return segs;
}
function recMap(job, rolls, additions = []) {
  /* The original rolls and each addition live in their own data files, so numbering starts again at 1 for each group. */
  const seqOf = {}; additions.forEach(a => seqOf[a.id] = a.seq);
  const groups = new Map();
  rolls.forEach(r => { const g = r.addition_id || 0; if (!groups.has(g)) groups.set(g, []); groups.get(g).push(r); });
  const m = {};
  groups.forEach((rs, g) => {
    let cum = 0; const total = rs.reduce((a, r) => a + r.quantity, 0), qdb = job.qty_db && job.qty_db < total ? job.qty_db : 0;
    const tag = g ? `ADD${seqOf[g] || ''}` : (additions.length ? 'Original' : '');
    rs.forEach(r => {
      const segs = recSegs(cum, r.quantity, qdb).map(sg => ({...sg, file: tag ? (qdb ? `${tag} DB ${sg.file}` : tag) : sg.file}));
      m[r.roll_number] = {segs, multi: !!qdb || additions.length > 0}; cum += r.quantity;
    });
  });
  return m;
}
const recText = sg => `${fmt(sg.from)}–${fmt(sg.to)}`;
const recCopy = sg => `${sg.from}-${sg.to}`;
/* One roll per row: [# glyph records] [EPC tail / serials] [printer] [name] [action]. Picks live in ROW_PICK until the action runs. */
const ROW_PICK = {};
let ROW_NEED = null;   // {n, missing:{printer, name}} after pressing a not-ready Start/Complete
const rowKey = n => WORK.job.id + ':' + n;
const defaultSigner = () => rtDefaultName(operator(), ENCODERS);
const pickOf = k => rtPick(ROW_PICK[k], defaultSigner());
/* Picking a name on a roll makes it this PC's name, so the next roll offers the same person. */
function rememberSigner(v) { if (v) { try { localStorage.setItem('jm_operator', v); } catch (_) { /* not saved */ } } }
const rollByNo = n => WORK.rolls.find(x => x.roll_number === n);
const noteRollSet = () => new Set(WORK.notes.filter(n => n.roll_number).map(n => n.roll_number));
function rowSelectHtml(kind, r, st, value, missing) {
  const j = WORK.job, none = kind === 'printer' ? (st === 'running' && r.printer ? 'No printer' : 'Printer') : 'Name\u2026';
  let names = kind === 'printer' ? [...PRINTERS.printers] : [...ENCODERS];
  if (value && !names.some(x => x.toLowerCase() === value.toLowerCase())) names.push(value);
  const cur = names.find(x => x.toLowerCase() === (value || '').toLowerCase()) || '';
  const opts = names.map(x => {
    const busy = kind === 'printer' && st !== 'done' && busyOn(x, j.id, r.roll_number);
    return `<option value="${esc(x)}" ${x === cur ? 'selected' : ''}>${esc(x)}${busy ? ' \u00b7 busy' : ''}</option>`;
  }).join('');
  const aria = kind === 'printer' ? `Printer for roll ${r.roll_number}` : `Who is working roll ${r.roll_number}`;
  return `<select class="rr-sel rr-${kind} ${st === 'running' && kind === 'printer' ? 'run' : ''} ${cur ? 'set' : ''} ${missing ? 'need' : ''}" aria-label="${aria}" title="${esc(cur || none)}"
    ${st === 'done' ? 'disabled' : ''} onchange="rowPick(${r.roll_number},'${kind}',this.value)"><option value="" ${cur ? '' : 'selected'}>${none}</option>${opts}</select>`;
}
function rollRowHtml(r, noteRolls) {
  const st = RSTATE(r), who = st === 'done' ? r.completed_by : (r.paused_by || r.started_by);
  const on = r.roll_number === WORK_ROLL, rec = RECS[r.roll_number], sg = rec.segs[0], n = r.roll_number;
  const pk = pickOf(rowKey(n)), namesOn = ENCODERS.length > 0;
  const rng = recText(sg) + (rec.segs.length > 1 ? ' +' : '');
  const fileTag = typeof sg.file === 'number' ? 'DB ' + sg.file : sg.file;
  const lbl = `Roll ${n}, records ${recText(sg)}${rec.multi ? ` in database file ${fileTag}` : ''}, ${RLABEL[st]}${r.printer ? ' on ' + r.printer : ''}${who ? ' by ' + who : ''}${noteRolls.has(n) ? ', has notes' : ''}`;
  const tip = (rec.multi ? fileTag + ' \u00b7 ' : '') + RLABEL[st] + (who ? ' \u00b7 ' + who : '');
  const act = rtRowAction(st, pk, namesOn), need = ROW_NEED && ROW_NEED.n === n ? ROW_NEED.missing : {};
  const printerVal = st === 'pending' ? pk.printer : r.printer, nameVal = st === 'done' ? r.completed_by : pk.name;
  const tail = st === 'done'
    ? `<span class="rr-when">${r.completed_at ? esc(r.completed_at.slice(5, 16).replace('-', '/')) : 'Done'}</span>`
    : `<button class="rr-act ${st === 'running' ? 'complete' : 'start'} ${act.ready ? '' : 'dash'}" onclick="rowAct(${n})"
        aria-label="${st === 'running' ? 'Complete' : 'Start'} roll ${n}" ${act.ready ? '' : `title="${esc(rtNeedText(n, act.missing))}"`}>${st === 'running' ? '\u2713 Complete' : '\u25b6 Start'}</button>`;
  return `<div class="rrow s-${st} ${on ? 'on' : ''}" data-n="${n}" role="listitem">
    <button class="rr-pick" ${on ? 'aria-current="true"' : ''} title="${esc(tip)}" aria-label="${esc(lbl)}" onclick="openRoll(${n})">
      <b class="rr-n">${n}</b><span class="g" aria-hidden="true">${RGLYPH[st]}</span><span class="rr-rec data">${esc(rng)}</span>${noteRolls.has(n) ? '<span class="dot" title="Has notes"></span>' : ''}</button>
    <button class="rr-cp" data-copy="${esc(recCopy(sg))}" onclick="copyRaw(this)" title="Copy records ${esc(recCopy(sg))}" aria-label="Copy records ${esc(recCopy(sg))} for roll ${n}">${COPY_ICON}</button>
    <span class="rr-epc data" title="${r.epc_start ? esc('First ' + r.epc_start + '  Last ' + r.epc_end) : ''}"><span>${esc(rtEpcTail(r.epc_start, r.epc_end))}</span>${r.serial_start ? `<small title="Serials ${fmt(r.serial_start)}\u2013${fmt(r.serial_end)}">${fmt(r.serial_start)}\u2013${fmt(r.serial_end)}</small>` : ''}</span>
    ${rowSelectHtml('printer', r, st, printerVal, need.printer)}${namesOn ? rowSelectHtml('name', r, st, nameVal, need.name) : ''}${tail}</div>`;
}
const rtAlertHtml = () => ROW_NEED ? `<div class="rt-alert" role="alert">${esc(rtNeedText(ROW_NEED.n, ROW_NEED.missing))}</div>` : '';
function rowRefresh(n, focusKey) {
  const el = document.querySelector(`.rrow[data-n="${n}"]`);
  if (el) el.outerHTML = rollRowHtml(rollByNo(n), noteRollSet());
  if (focusKey) rowFocus(n, focusKey);
  const a = $('#rt-need'); if (a) a.innerHTML = rtAlertHtml();
}
/* Whole row opens the roll; selects, buttons and links keep their own behaviour. */
document.addEventListener('click', e => {
  const row = e.target.closest && e.target.closest('.rlist .rrow');
  if (!row || e.target.closest('select,button,a,input,textarea,label')) return;
  openRoll(+row.dataset.n);
});
function rowFocus(n, key) { const s = document.querySelector(`.rrow[data-n="${n}"] select.rr-${key}`); if (s) s.focus(); }
const INFLIGHT = new Set();   // roll keys with a request on the way, so a double click sends one
/* Who signs this action: the name picked on the row, else the popup when there are no encoder names to pick from. */
async function rollWho(n, prompt, sub = '') {
  const pk = pickOf(rowKey(n));
  if (pk.name) return pk.name;
  return ENCODERS.length ? null : askName(prompt, sub);
}
/* Bring a row into view inside the roll list only; never scroll the page (that would hide the alert and header). */
function listReveal(sel) {
  const l = document.querySelector('.rlist'), r = l && l.querySelector(sel); if (!r) return;
  const lt = l.getBoundingClientRect(), rt = r.getBoundingClientRect();
  if (rt.top < lt.top) l.scrollTop -= lt.top - rt.top; else if (rt.bottom > lt.bottom) l.scrollTop += rt.bottom - lt.bottom;
}
function rowNeed(n, missing) {
  ROW_NEED = {n, missing}; WORK_ROLL = n; renderWorkKeep();
  listReveal(`.rrow[data-n="${n}"]`);
}
async function busyOk(name, r) {
  const o = name && busyOn(name, WORK.job.id, r.roll_number);
  return !o || ask({title: `${name} is already running a roll`, text: `${o.customer} ${o.job_ticket || o.job_number}, roll ${o.roll_number}. Put roll ${r.roll_number} on it too?`, ok: `Use ${name} anyway`});
}
async function rowPick(n, key, value) {
  const r = rollByNo(n), j = WORK.job, k = rowKey(n), st = RSTATE(r);
  if (!r || st === 'done' || INFLIGHT.has(k)) return;
  if (st === 'running' && key === 'printer') {
    if (value === (r.printer || '')) return rowRefresh(n, key);
    if (ENCODERS.length && !pickOf(k).name) { rowNeed(n, {printer: false, name: true}); return; }
    if (!await busyOk(value, r)) return rowRefresh(n, key);
    const who = await rollWho(n, value ? `Who is loading roll ${n} on ${value}?` : `Who is taking roll ${n} off its printer?`); if (!who) return rowRefresh(n, key);
    INFLIGHT.add(k);
    try {
      if (!await dbSend(`/api/jobs/${j.id}/rolls/${n}/printer`, {printer: value, operator: who})) return rowRefresh(n, key);
      toast(value ? `Roll ${n} is on ${value}` : `Roll ${n} taken off its printer`);
      delete ROW_PICK[k]; ROW_NEED = null; await openWork(j.id); loadFloor(true); rowFocus(n, key);
    } catch (e) { toast(e.message, true); rowRefresh(n, key); }
    finally { INFLIGHT.delete(k); }
    return;
  }
  ROW_PICK[k] = {...(ROW_PICK[k] || {}), [key]: value};
  if (key === 'name') rememberSigner(value);
  if (ROW_NEED && ROW_NEED.n === n) {
    ROW_NEED.missing = {...ROW_NEED.missing, [key]: false};
    if (!ROW_NEED.missing.printer && !ROW_NEED.missing.name) ROW_NEED = null;
  }
  if (key === 'name' && value) { renderWorkKeep(); rowFocus(n, key); }   // other rows now offer this name too
  else rowRefresh(n, key);
}
async function rowAct(n) {
  const r = rollByNo(n), j = WORK.job, k = rowKey(n), st = RSTATE(r);
  if (INFLIGHT.has(k)) return;
  const act = rtRowAction(st, pickOf(k), ENCODERS.length > 0);
  if (!act.kind) return;
  if (!act.ready) return rowNeed(n, act.missing);
  const pk = pickOf(k);
  INFLIGHT.add(k);
  try {
    if (act.kind === 'start') {
      if (!await busyOk(pk.printer, r)) { ROW_PICK[k] = {...pk, printer: ''}; return rowRefresh(n); }
      const who = await rollWho(n, `Who is loading roll ${n} on ${pk.printer}?`); if (!who) return;
      if (!await dbSend(`/api/jobs/${j.id}/rolls/${n}/printer`, {printer: pk.printer, operator: who})) return;
      toast(`Roll ${n} is on ${pk.printer}`);
    } else {
      const who = await rollWho(n, `Who completed roll ${n}?`, `${j.customer}, ticket ${j.job_ticket || j.job_number}`); if (!who) return;
      if (!await dbSend(`/api/jobs/${j.id}/rolls/${n}`, {status: 'complete', operator: who})) return;
      toast(`Roll ${n} done`);
      const next = rtNextOpen(WORK.rolls, n, isDone); if (next) WORK_ROLL = next;
    }
    delete ROW_PICK[k]; ROW_NEED = null;
    await openWork(j.id); loadFloor(true);
    listReveal('.rrow.on');
  } catch (e) { toast(e.message, true); }
  finally { INFLIGHT.delete(k); }
}
/* A line above each roll where the database changes, so the change is seen before the roll is started.
   Only the next change is highlighted. */
function rollRowsHtml(list, noteRolls) {
  const g = WORK.db_guide, next = g && g.next ? g.next.roll_number : null;
  return list.map(r => { const bd = dbRowBadge(g, r.roll_number);
    return (bd ? `<div class="rr-sep ${r.roll_number === next ? 'nx' : ''}" role="presentation" title="${esc(bd.title)}">${esc(bd.line)}</div>` : '')
      + rollRowHtml(r, noteRolls); }).join('');
}
function rollBatchesHtml(rolls, noteRolls) {
  const shown = rolls.filter(r => ROLL_FILTER === 'all' || RSTATE(r) === ROLL_FILTER || r.roll_number === WORK_ROLL);
  if (!shown.length) return '<div class="empty" style="padding:18px 8px">No rolls here.</div>';
  if (rolls.length <= BATCH) return `<div class="rb-body">${rollRowsHtml(shown, noteRolls)}</div>`;
  const blocks = {};
  shown.forEach(r => (blocks[Math.floor((r.roll_number - 1) / BATCH)] = blocks[Math.floor((r.roll_number - 1) / BATCH)] || []).push(r));
  return Object.keys(blocks).map(b => {
    const all = rolls.filter(r => Math.floor((r.roll_number - 1) / BATCH) === +b), n = all.filter(isDone).length;
    const lo = all[0].roll_number, hi = all[all.length - 1].roll_number;
    const dflt = all.some(r => !isDone(r)) || all.some(r => r.roll_number === WORK_ROLL);
    const open = BATCH_OPEN[WORK.job.id + ':' + b] ?? dflt;
    return `<div class="rb ${open ? '' : 'closed'} ${n === all.length ? 'full' : ''}" data-b="${b}">
      <button class="rb-head" aria-expanded="${open}" onclick="toggleBatch(${b})"><span class="caret" aria-hidden="true">${open ? '▾' : '▸'}</span>
        <b>Rolls ${lo}–${hi}</b><span class="rb-n">${n === all.length ? '✓ all done' : `${n} of ${all.length} done`}</span>
        <span class="rb-bar" aria-hidden="true"><i style="width:${n / all.length * 100}%"></i></span></button>
      ${open ? `<div class="rb-body">${rollRowsHtml(blocks[b], noteRolls)}</div>` : ''}</div>`;
  }).join('');
}
/* Keep a typed note across re-renders. The "Note is about" choice is kept only while the panel shows the same roll
   it was drawn for; when the selected roll changes, the new roll's default wins so a note isn't filed on the old roll. */
function noteDraft() {
  const b = $('#w-note-body'), r = $('#w-note-roll');
  return b ? {body: b.value, imp: $('#w-note-imp').checked, roll: r.value, drawnFor: r.dataset.for} : null;
}
function noteDraftRestore(d) {
  const b = $('#w-note-body'); if (!d || !b) return;
  b.value = d.body; $('#w-note-imp').checked = d.imp;
  const r = $('#w-note-roll'); if (r.dataset.for === d.drawnFor) r.value = d.roll;
}
function renderWorkKeep() {
  const draft = noteDraft();
  renderWork();
  noteDraftRestore(draft);
}
function renderWork() {
  const {job: j, rolls, notes, total_qty} = WORK;
  const oldList = document.querySelector('.rlist'), keepTop = oldList && +oldList.dataset.job === j.id ? oldList.scrollTop : 0;
  RECS = recMap(j, rolls, WORK.additions || []);
  if (!rolls.some(r => r.roll_number === WORK_ROLL)) WORK_ROLL = pickDefaultRoll(rolls);
  const cnt = s => rolls.filter(r => RSTATE(r) === s).length;
  const done = cnt('done');
  const noteRolls = new Set(notes.filter(n => n.roll_number).map(n => n.roll_number));
  const statusBtns = {
    'Pending': `<button class="btn primary" onclick="workStatus('In Progress')">Start job</button>`,
    'In Progress': `<button class="btn" onclick="workStatus('On Hold')">Hold job</button>`,
    'On Hold': `<button class="btn primary" onclick="workStatus('In Progress')">Resume job</button>`,
  }[j.status] || '';
  const qty = [j.upc && `<span class="data">${esc(j.upc)}</span>`, total_qty && `${fmt(total_qty)} labels \u00b7 ${rolls.length} rolls of ${fmt(j.lpr)}`].filter(Boolean).join(' \u00b7 ');
  const qtyTxt = qty ? `<span class="wh-qty">${qty}</span>` : '';

  const listHtml = !rolls.length ? `<div class="ticketnote">This job has no rolls to track (no UPC or labels per roll).</div>` : `
    ${done === rolls.length ? `<div class="alldone"><b>All ${rolls.length} rolls done.</b>
      ${j.status !== 'Complete' ? `<button class="btn primary sm" onclick="workStatus('Complete', this)">Mark job complete</button>` : ''}</div>` : ''}
    ${dbPanelHtml()}
    <div class="rt-card"><div class="seg sm rfilter" role="group" aria-label="Filter rolls">${[['all', 'All', rolls.length], ['pending', 'Not started', cnt('pending')], ['running', 'In progress', cnt('running')], ['done', 'Done', done]].map(([k, l, n]) =>
      `<button class="${k === ROLL_FILTER ? 'on' : ''}" aria-pressed="${k === ROLL_FILTER}" onclick="setRollFilter('${k}')">${l}<b>${n}</b></button>`).join('')}</div>
    <div id="rt-need">${rtAlertHtml()}</div>
    <div class="rt-head"><span class="c1"># RECORDS</span><span class="c2">EPC LAST 5 HEX / SERIALS</span><span class="c3">PRINTER</span>${ENCODERS.length ? '<span class="c4">NAME</span>' : ''}<span class="c5">ACTION</span></div>
    <div class="rlist" role="list" aria-label="Rolls" data-job="${j.id}">${rollBatchesHtml(rolls, noteRolls)}</div></div>`;

  $('#work').innerHTML = `
    <div class="w-head">
      <div class="wh-l1"><h2>${esc(j.customer)}</h2><span class="pill ${stc(j.status)}">${esc(j.status)}</span>
        <span class="wh-tk">ticket <b>${esc(j.job_ticket || '\u2014')}</b> ${j.inlay_type ? ' \u00b7 ' + esc(j.inlay_type) : ''}${j.ribbon ? ' \u00b7 ribbon ' + ribbonHtml(j.ribbon) : ''}${j.ribbon_use ? ' \u00b7 pull ' + j.ribbon_use.pull + ' roll' + (j.ribbon_use.pull > 1 ? 's' : '') : ''}</span>
        ${qtyTxt}${j.due_date ? `<span class="wh-qty">due ${dueHtml(j, localIso())}</span>` : ''}<span class="wh-acts">${statusBtns}
        <button class="btn" onclick="openFolder(${j.id}, ${esc(JSON.stringify(j.folder_path || ''))})" ${j.folder_path ? '' : 'disabled'}>Open folder</button>
        <button class="btn" onclick="window.open('/jobs/${j.id}/roll-sheet?print=1','_blank')" ${rolls.length ? '' : 'disabled'}>Print roll sheet</button>
        <button class="btn" onclick="openJob(${j.id})">Job details</button></span></div>
      <div class="wh-l2">${importantNotesHtml()}</div>
    </div>
    <div class="w-body2 ${PANEL_OPEN || !currentRoll() ? '' : 'closed'}">
      <div class="w-rolls">${listHtml}</div>
      <div class="w-roll" id="rollpanel">${rollPanelHtml()}</div>
    </div>`;
  if (keepTop && $('.rlist')) $('.rlist').scrollTop = keepTop;
  if (NOTE_TAB === 'hist') loadJobHistory(j.id);
}


/* ── Database guide (db_guide.py) ──
   The card above the rolls answers: which database now, what to do next, and where each database stands. Starting a
   roll on a new database, or completing a roll that crosses into the next one, asks the encoder to confirm the file
   first (the server refuses until they do). */
let DB_ALL = null;                                         // job id whose whole list of databases is open
function dbToggleAll() { DB_ALL = DB_ALL === WORK.job.id ? null : WORK.job.id; renderWorkKeep(); }
/* Full path of a data file, for BarTender's file box; '' when the file or the job folder is not known. */
function dbPath(f) { return f && f.name && WORK.job.folder_path ? fullPath(WORK.job.folder_path, 'Data/' + f.name) : ''; }
function dbCopyBtn(f) {
  const p = dbPath(f);
  return p ? `<button class="rr-cp" data-path="${esc(p)}" onclick="copyThis(this)" title="Copy the path of ${esc(f.name)}" aria-label="Copy the path of ${esc(f.name)}">${COPY_ICON}</button>` : '';
}
function dbTileHtml(g, f) {
  const st = dbTileState(g, f), rolls = f.first_roll ? (f.first_roll === f.last_roll ? `Roll ${f.first_roll}` : `Rolls ${f.first_roll}–${f.last_roll}`) : '';
  const left = f.state === 'done' ? `${fmt(f.records)} records` : f.produced ? `${fmt(f.left)} of ${fmt(f.records)} left` : `${fmt(f.records)} records`;
  return `<li class="db-tile ${st.cls}" title="${esc(f.name || 'File not found')}">
    <span class="t"><b>${esc(f.label)}</b><span class="w">${st.word}</span>${dbCopyBtn(f)}</span>
    <span class="minibar" aria-hidden="true"><i style="width:${f.records ? Math.min(100, f.produced / f.records * 100) : 0}%"></i><i class="r" style="width:${f.records ? Math.min(100, f.printing / f.records * 100) : 0}%"></i></span>
    <span class="s">${[left, rolls].filter(Boolean).join(' · ')}</span></li>`;
}
function dbPanelHtml() {
  const g = WORK.db_guide; if (!g) return '';
  const st = dbState(g.status), one = g.files[0], open = g.total > g.produced;
  const notes = [...g.problems.slice(1).map(p => ['bad', p]), ...g.warnings.map(w => ['', w])]
    .map(([c, t]) => `<p class="db-note ${c}">${esc(t)}</p>`).join('');
  const quiet = g.status === 'ok' && !g.multi;             // one file, nothing to change: one line is enough
  const head = !open ? 'Every roll is done.' : g.multi ? `Print from ${g.current.label}` : one.name || 'One database for the whole job';
  const say = quiet ? (open ? `${fmt(one.records)} records, one database for the whole job.` : '') : g.action;
  let tiles = '';
  if (g.multi) {
    const t = dbTiles(g, DB_ALL === WORK.job.id);
    const more = (n, w) => n > 0 ? `<li class="db-more"><button class="btn sm quiet" onclick="dbToggleAll()">${n} ${w}</button></li>` : '';
    tiles = `<ul class="db-tiles" aria-label="Databases">${more(t.before, 'before')}${t.list.map(f => dbTileHtml(g, f)).join('')}${more(t.after, 'more')}${
      DB_ALL === WORK.job.id && g.files.length > DB_TILES ? '<li class="db-more"><button class="btn sm quiet" onclick="dbToggleAll()">Show less</button></li>' : ''}</ul>`;
  }
  return `<section class="rt-card db-card s-${g.status}" aria-label="Database">
    <div class="db-head"><span class="pill ${st.cls}">${st.word}</span>
      <div class="db-say" aria-live="polite"><b>${esc(head)}</b>${say ? `<span>${esc(say)}</span>` : ''}</div>
      <div class="db-acts">${quiet ? dbCopyBtn(one) : ''}<button class="btn sm" onclick="dbCheck(this)" title="Read each data file and compare it with the plan">Check files</button>
        <button class="btn sm" onclick="dbHistory()">History${g.events.length ? ` (${g.events.length})` : ''}</button>
        <button class="btn sm" onclick="dbReport()">Report a problem</button></div></div>
    ${tiles}${notes}</section>`;
}
/* The selected roll's lines in the side panel: which records it prints from which database. */
function rpDbHtml(r, st) {
  const g = WORK.db_guide; if (!g) return '';
  const lines = dbRollLines(g, r.roll_number); if (!lines.length) return '';
  const sw = st === 'running' ? dbRollSwitch(g, r.roll_number) : null, now = g.roll_now[String(r.roll_number)];
  const unconf = st === 'running' && (g.unconfirmed || []).includes(r.roll_number);
  const ln = l => `<div class="rp-kv"><span>${esc(l.file ? l.file.label : 'Database')}</span><span class="data">${fmt(l.from)}–${fmt(l.to)}${l.switchAt ? `<small>from label ${fmt(l.switchAt)}</small>` : ''}</span>${dbCopyBtn(l.file)}</div>`;
  const ask = (text, btn, key) => `<div class="warnbox">${text}<button class="btn primary sm" onclick="dbConfirm(${r.roll_number}, '${esc(key)}')">${esc(btn)}</button></div>`;
  return `<div class="rp-data" aria-label="Database for this roll">${lines.map(ln).join('')}
    ${sw ? ask(`At label ${fmt(sw.at)}, load ${esc(dbFile(g, sw.key).label)} and print records ${fmt(sw.from_record)}–${fmt(sw.to_record)}.`, `I switched to ${dbFile(g, sw.key).label}`, sw.key) : ''}
    ${unconf ? ask('Started without a database confirmation. Check the printer.', `${dbFile(g, now).label} is loaded`, now) : ''}</div>`;
}
/* Send a roll action; when the server asks for a database confirmation, show it big and resend with the answer. */
async function dbSend(url, body) {
  try { await api(url, {method: 'POST', body}); return true; }
  catch (e) {
    if (e.status !== 409 || !e.data || !['db_change', 'db_switch'].includes(e.data.problem)) throw e;
    const need = e.data.need || [], f = need[0] || {}, seg = f.seg || {};
    const start = e.data.problem === 'db_change';
    const html = `<p>${start ? `Load this database on <b>${esc(body.printer || 'the printer')}</b>:` : `Roll ${f.roll_number} goes into the next database at label <b>${fmt(seg.at)}</b>. Did you switch to:`}</p>
      <div class="db-big"><b>${esc(f.label)}</b>${dbCopyBtn(f)}${f.name ? `<span class="data">${esc(f.name)}</span>` : ''}<span>Records ${fmt(seg.from)}–${fmt(seg.to)}</span></div>
      <p class="hint">${esc(e.data.error)}</p>`;
    const ok = await ask({title: start ? `Roll ${f.roll_number}: load ${f.label}` : `Roll ${f.roll_number}: switch to ${f.label}`, html,
                          ok: start ? `I loaded ${f.label}` : `I switched to ${f.label}`});
    if (!ok) { toast('Nothing changed. The roll waits for the database.'); return false; }
    await api(url, {method: 'POST', body: {...body, db_ack: start ? f.key : need.map(x => x.key)}});
    return true;
  }
}
async function dbConfirm(n, key) {
  const who = panelName() || defaultSigner() || await askName(`Who is confirming the database on roll ${n}?`); if (!who) return;
  try { await api(`/api/jobs/${WORK.job.id}/rolls/${n}/db-confirm`, {method: 'POST', body: {file_key: key, operator: who}});
    toast('Database confirmed'); await openWork(WORK.job.id); loadFloor(true); }
  catch (e) { toast(e.message, true); }
}
const DB_ISSUES = [['partial', 'Partial roll', 'The roll ended short. Write how many good labels it has.'],
  ['damaged', 'Damaged labels', 'Torn, void or failed. Write which ones (label numbers or serials).'],
  ['reprint', 'Reprint', 'Records printed again. Write which records and why. Serials are never reused on another roll.'],
  ['quantity', 'Quantity change', 'More or fewer labels than planned. Your lead decides; this records it.'],
  ['mismatch', 'Database does not match', 'The file, records or EPCs don’t match this screen. Stop and tell your lead.'],
  ['other', 'Other problem', 'Anything else about the database or records.']];
/* The report stays open until it is saved, so a refused save never loses what was typed. */
async function dbReport() {
  const job = WORK.job.id, me = panelName() || defaultSigner(), names = [...ENCODERS]; if (me && !names.includes(me)) names.push(me);
  await ask({title: 'Report a problem', ok: 'Save report', html: `
    <label class="f">What happened<select class="i" id="dbr-kind" onchange="$('#dbr-help').textContent=(DB_ISSUES.find(x=>x[0]===this.value)||['','',''])[2]">
      <option value="">Pick one…</option>${DB_ISSUES.map(([k, l]) => `<option value="${k}">${l}</option>`).join('')}</select><span class="hint" id="dbr-help" aria-live="polite"></span></label>
    <div class="grid2"><label class="f">Roll<select class="i" id="dbr-roll"><option value="">Whole job</option>${WORK.rolls.map(r => `<option value="${r.roll_number}" ${r.roll_number === WORK_ROLL ? 'selected' : ''}>Roll ${r.roll_number}</option>`).join('')}</select></label>
      <label class="f">Labels affected<input class="i" id="dbr-count" type="number" min="0" step="1" inputmode="numeric" placeholder="Optional"></label></div>
    <label class="f">In your words<textarea class="i" id="dbr-note" rows="3" maxlength="1000"></textarea></label>
    <label class="f">Your name${names.length ? `<select class="i" id="dbr-who"><option value="">Name…</option>${names.map(x => `<option ${x === me ? 'selected' : ''}>${esc(x)}</option>`).join('')}</select>`
      : '<input class="i" id="dbr-who" list="dl-names" maxlength="40" autocomplete="off">'}</label>
    <p class="hint">Saved in the database history and as a roll note. Serials, rolls and files are not changed.</p>`,
  run: async () => {
    const kind = $('#dbr-kind').value, note = $('#dbr-note').value.trim(), who = $('#dbr-who').value.trim();
    if (!kind) throw new Error('Pick what happened');
    if ((kind === 'other' || kind === 'mismatch') && !note) throw new Error('Write what happened');
    if (!who) throw new Error('Pick your name');
    await api(`/api/jobs/${job}/db-issues`, {method: 'POST', body: {issue: kind, roll_number: $('#dbr-roll').value, count: $('#dbr-count').value, note, operator: who}});
    rememberSigner(who); toast('Problem saved');
    if (WORK.job.id === job) await openWork(job);
  }});
}
const DB_EV = {loaded: 'Loaded', switch: 'Switched to', issue: 'Problem:', check: 'File check:'};
function dbHistory() {
  const g = WORK.db_guide, ev = g.events || [];
  const line = e => {
    const f = dbFile(g, e.file_key), what = e.kind === 'issue' ? (DB_ISSUES.find(x => x[0] === e.issue) || ['', 'other'])[1]
      : e.kind === 'check' ? (e.issue === 'ok' ? 'files match the plan' : 'files do NOT match') : (f ? f.label : e.file_key);
    const bad = e.kind === 'issue' || (e.kind === 'check' && e.issue !== 'ok');
    return `<div class="fi ${bad ? 'bad' : ''}"><b>${DB_EV[e.kind] || esc(e.kind)} ${esc(what)}</b>${e.note ? `<br>${esc(e.note)}` : ''}
      <span class="meta">${[esc(e.actor || ''), esc(dayTime(e.ts)), e.roll_number && 'roll ' + e.roll_number, e.printer && esc(e.printer), e.count != null && fmt(e.count) + ' labels'].filter(Boolean).join(' · ')}</span></div>`;
  };
  ask({title: 'Database history', html: `<div class="feed-list db-hist">${ev.length ? ev.map(line).join('') : '<div class="empty">Nothing recorded yet.</div>'}</div>`, cancel: 'Close'});
}
async function dbCheck(btn) {
  btn.disabled = true; btn.textContent = 'Checking…';
  try {
    const d = await api(`/api/jobs/${WORK.job.id}/db-check`, {method: 'POST', body: {operator: panelName() || defaultSigner()}});
    await openWork(WORK.job.id);
    if (d.ok) toast(d.lines.length > 1 ? `All ${d.lines.length} data files match the plan` : 'The data file matches the plan');
    else ask({title: 'A data file does not match', cancel: 'Close', html: `<p>Stop printing this job and tell your lead.</p>
      <ul class="db-lines">${d.lines.map(l => `<li class="${l.endsWith('match') ? 'ok' : 'bad'}">${esc(l)}</li>`).join('')}</ul>`});
  } catch (e) { toast(e.message, true); btn.disabled = false; btn.textContent = 'Check files'; }
}

/* Selected roll: notes/history tabs (the panel itself is rollPanelHtml, below). */
let NOTE_TAB = 'roll';
const currentRoll = () => (WORK.rolls || []).find(x => x.roll_number === WORK_ROLL) || null;
function notesBlockHtml(r) {
  const {rolls, notes} = WORK, tab = (!r && NOTE_TAB === 'roll') ? 'job' : NOTE_TAB;
  const rn = r ? notes.filter(n => n.roll_number === r.roll_number) : [];
  const tabs = [...(r ? [['roll', `Roll ${r.roll_number} notes`, rn.length]] : []), ['job', 'Job notes', notes.length], ['hist', 'History']];
  const body = tab === 'hist' ? '<div id="w-hist" class="feed-list"></div>'
    : `${composerHtml('w', rolls, tab === 'roll' && r ? r.roll_number : '')}<div>${tab === 'roll' && !rn.length ? `<div style="color:var(--muted);font-size:13px">No notes on roll ${r.roll_number} yet.</div>` : notesHtml(tab === 'roll' ? rn : notes)}</div>`;
  return `<div class="rtabs" role="tablist" aria-label="Notes and history">${tabs.map(([k, l, n]) =>
    `<button role="tab" aria-selected="${k === tab}" class="${k === tab ? 'on' : ''}" onclick="setNoteTab('${k}')">${l}${n !== undefined ? ` (${n})` : ''}</button>`).join('')}</div>${body}`;
}
function setNoteTab(t) {
  const d = $('#w-note-body') ? [$('#w-note-body').value, $('#w-note-imp').checked] : null;
  NOTE_TAB = t; $('#rollnotes').innerHTML = notesBlockHtml(currentRoll());
  if (d && $('#w-note-body')) { $('#w-note-body').value = d[0]; $('#w-note-imp').checked = d[1]; }
  if (t === 'hist') loadJobHistory(WORK.job.id);
}
function refreshCard() {
  const d = $('#w-note-body') ? [$('#w-note-body').value, $('#w-note-imp').checked] : null;
  $('#rollpanel').innerHTML = rollPanelHtml();
  if (d && $('#w-note-body')) { $('#w-note-body').value = d[0]; $('#w-note-imp').checked = d[1]; }
  if (NOTE_TAB === 'hist') loadJobHistory(WORK.job.id);
}
function copyRaw(btn) { copyText(btn.dataset.copy); toast('Copied'); }
/* Roll panel (right of the table): header with roll nav + status + sign-off actions, BarTender records, notes/history tabs.
   Reset / Reopen / "Left in progress" are signed with the panel Name pick (PANEL_NAME, memory only); pending rolls get no panel actions. */
let PANEL_OPEN = true, PANEL_NAME = null, PANEL_NEED = false;   // PANEL_NAME null: nothing chosen yet, offer this PC's name
const panelName = () => PANEL_NAME === null ? defaultSigner() : PANEL_NAME;
try { PANEL_OPEN = localStorage.getItem('jm_rt_panel') !== '0'; } catch (_) { /* private mode: stay open */ }
function togglePanel() {
  PANEL_OPEN = !PANEL_OPEN;
  try { localStorage.setItem('jm_rt_panel', PANEL_OPEN ? '1' : '0'); } catch (_) { /* not saved */ }
  const b = $('.w-body2'); if (b) b.classList.toggle('closed', !PANEL_OPEN && !!currentRoll());
  refreshCard();
}
function panelNeed(on) {
  PANEL_NEED = on;
  const s = $('#rp-name'); if (s) s.classList.toggle('need', on);
  const a = $('#rp-need'); if (a) a.innerHTML = on ? '<div class="rp-alert" role="alert">Pick your name to sign this action.</div>' : '';
}
function setPanelName(v) {
  PANEL_NAME = v; rememberSigner(v);
  if (v) { renderWorkKeep(); const f = $('#rp-name'); if (f) f.focus(); }   // the roll rows offer this name too
  const s = $('#rp-name'); if (s) s.classList.toggle('set', !!v);
  panelNeed(false);
}
/* Who signs a panel action: the panel pick; with names configured and none picked, flag the select; with no names, ask by popup. */
async function panelWho(prompt, sub = '') {
  if (panelName()) return panelName();
  if (ENCODERS.length) { panelNeed(true); const s = $('#rp-name'); if (s) s.focus(); return null; }
  return askName(prompt, sub);
}
function panelNameHtml() {
  const cur = panelName(), names = [...ENCODERS]; if (cur && !names.includes(cur)) names.push(cur);
  return `<select class="rr-sel rp-name ${cur ? 'set' : ''} ${PANEL_NEED ? 'need' : ''}" id="rp-name" aria-label="Your name for roll actions" onchange="setPanelName(this.value)">
    <option value="">Name\u2026</option>${names.map(x => `<option value="${esc(x)}" ${x === cur ? 'selected' : ''}>${esc(x)}</option>`).join('')}</select>`;
}
/* Important notes + ticket notes live at the top of the side panel so the roll table gets the full width. */
function importantNotesHtml() {
  const imp = (WORK.notes || []).filter(n => n.important);
  return imp.length ? `<div class="imp"><b>Important</b>${imp.map(n => `<p>${n.roll_number ? `<b style="display:inline;color:inherit">Roll ${n.roll_number}:</b> ` : ''}${esc(n.body)} <span style="color:var(--muted);font-size:12px">\u2014 ${esc(n.author || '')}</span></p>`).join('')}</div>` : '';
}
function panelJobNotesHtml() {
  const j = WORK.job;
  return j.notes ? `<div class="rp-jobnotes" id="rp-jobnotes"><div class="ticketnote"><b>Notes from the ticket</b>${esc(j.notes)}</div></div>` : '';
}
const COPY_ICON = '<svg viewBox="0 0 16 16" width="14" height="14" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linejoin="round" aria-hidden="true"><rect x="5.5" y="5.5" width="8" height="8.5" rx="1.5"/><path d="M10.5 3.5v-.5A1.5 1.5 0 0 0 9 1.5H4A1.5 1.5 0 0 0 2.5 3v7A1.5 1.5 0 0 0 4 11.5h.5"/></svg>';
function rollPanelHtml() {
  const {job: j, rolls} = WORK;
  const r = currentRoll();
  if (!r) return `<section class="rp" aria-label="Job notes">${panelJobNotesHtml()}<div class="rc-notes rp-notes" id="rollnotes">${notesBlockHtml(null)}</div></section>`;
  if (!PANEL_OPEN) return `<button class="rp-closed" onclick="togglePanel()" aria-label="Show roll ${r.roll_number} details" title="Show roll details"><span aria-hidden="true">\u00ab</span><span class="v">Roll ${r.roll_number} details${WORK.notes.some(x => x.important) || j.notes ? ' \u00b7 notes' : ''}</span></button>`;
  const st = RSTATE(r), idx = rolls.indexOf(r), prev = rolls[idx - 1], next = rolls[idx + 1], n = r.roll_number;
  const t = s => s ? esc(s.slice(5, 16).replace('-', '/')) : '';
  const epc = e => `${esc(e.slice(0, -5))}<b>${esc(e.slice(-5))}</b>`;
  const lastAt = r.paused_at || r.started_at, lastBy = r.paused_by || r.started_by;
  const sub = st === 'running' ? [r.printer && esc(r.printer), lastBy && esc(lastBy), lastAt && t(lastAt)].filter(Boolean).join(' \u00b7 ')
    : st === 'done' ? `Done ${t(r.completed_at)}${r.completed_by ? ' by ' + esc(r.completed_by) : ''}` : 'Not started';
  const acts = st === 'running' ? `<button class="rp-link" onclick="rollAction('pending', 'Reset roll ${n} to not started?')">Reset</button>
      <button class="rp-btn" onclick="showLeft()">Left in progress\u2026</button>`
    : st === 'done' ? `<button class="rp-btn" onclick="rollAction('running', 'Reopen roll ${n}?')">Reopen</button>` : '';
  const cp = (v, what) => `<button class="rp-copy" data-copy="${esc(String(v))}" onclick="copyRaw(this)" title="Copy ${what}" aria-label="Copy ${what}">${COPY_ICON}</button>`;
  const tags = r.serial_start ? `<div class="rp-kv"><span>Serials</span><span class="data rp-ser">${fmt(r.serial_start)}\u2013${fmt(r.serial_end)}</span>${cp(r.serial_start + '-' + r.serial_end, 'serial range')}</div>
      <div class="rp-kv"><span>First EPC</span><span class="data">${epc(r.epc_start)}</span>${cp(r.epc_start, 'first EPC')}</div>
      <div class="rp-kv"><span>Last EPC</span><span class="data">${epc(r.epc_end)}</span>${cp(r.epc_end, 'last EPC')}</div>
      ${!j.upc ? `<div class="ticketnote" style="margin:4px 0 0"><span class="chip-special">Data sheet</span> Serials and EPCs for this roll come from the customer's data sheet.</div>` : ''}`
    : `<div class="ticketnote" style="margin:4px 0 0"><span class="chip-special">Special job</span> No UPC, so no serials are given out.</div>`;
  return `<section class="rp" aria-label="Selected roll">
    <div class="rp-head">
      <div class="rp-nav">
        <button class="rp-ico hide" onclick="togglePanel()" aria-label="Hide roll details" title="Hide roll details">\u00bb</button>
        <button class="rp-ico" onclick="openRoll(${prev ? prev.roll_number : n})" ${prev ? '' : 'disabled'} aria-label="Previous roll">\u2039</button>
        <h3>Roll ${n} <span>of ${rolls.length}</span></h3>
        <button class="rp-ico" onclick="openRoll(${next ? next.roll_number : n})" ${next ? '' : 'disabled'} aria-label="Next roll">\u203a</button>
        <span class="grow"></span>${acts}
      </div>
      <div class="rp-sub"><span class="rstate s-${st}">${RGLYPH[st]} ${RLABEL[st]}</span><span class="rp-st" title="${sub}">${sub}</span>${acts && ENCODERS.length ? panelNameHtml() : ''}</div>
      <div id="rp-need" class="rp-needrow">${PANEL_NEED ? '<div class="rp-alert" role="alert">Pick your name to sign this action.</div>' : ''}</div>
    </div>
    ${st === 'running' ? `<div class="rp-pause" id="pausebox"><input class="i" id="pause-why" aria-label="Where did it stop" placeholder="Where did it stop? (optional, saved as a note)" maxlength="300"
        onkeydown="if(event.key==='Enter')rollAction('paused')"><button class="rp-save" onclick="rollAction('paused')">Save as in progress</button>
        <button class="rp-link" onclick="$('#pausebox').classList.remove('on')">Cancel</button></div>` : ''}
    <div class="rp-data">${tags}</div>
    ${rpDbHtml(r, st)}
    ${panelJobNotesHtml()}
    <div class="rc-notes rp-notes" id="rollnotes">${notesBlockHtml(r)}</div>
  </section>`;
}
function openRoll(n) {
  if (n !== WORK_ROLL) { PANEL_NAME = null; PANEL_NEED = false; }
  WORK_ROLL = n;
  refreshCard();
  document.querySelectorAll('.rlist .rrow').forEach(b => { const on = +b.dataset.n === n; b.classList.toggle('on', on); const p = b.querySelector('.rr-pick'); if (on) p.setAttribute('aria-current', 'true'); else p.removeAttribute('aria-current'); });
  let b = document.querySelector('.rlist .rrow.on');
  if (!b) { delete BATCH_OPEN[WORK.job.id + ':' + Math.floor((n - 1) / BATCH)]; renderWorkKeep(); }
  listReveal('.rrow.on');
}
function showLeft() { const b = $('#pausebox'); if (b) { b.classList.add('on'); $('#pause-why').focus(); } }
async function rollAction(status, confirmText) {
  const n = WORK_ROLL, pk = 'panel:' + WORK.job.id + ':' + n;
  if (INFLIGHT.has(pk)) return;
  INFLIGHT.add(pk);
  try { await rollActionRun(n, status, confirmText); } finally { INFLIGHT.delete(pk); }
}
async function rollActionRun(n, status, confirmText) {
  const q = {paused: `Who is leaving roll ${n} in progress?`, running: `Who is reopening roll ${n}?`, pending: `Who is resetting roll ${n}?`}[status];
  const who = await panelWho(q); if (!who) return;
  if (confirmText && !await ask({title: confirmText, text: status === 'running' ? 'It goes back to in progress.' : 'Its printer and times are cleared. The serials stay the same.', ok: status === 'running' ? 'Reopen roll' : 'Reset roll', danger: status === 'pending'})) return;
  const note = status === 'paused' ? ($('#pause-why')?.value || '').trim() : '';
  if (status === 'paused' && (currentRoll() || {}).status === 'paused') {
    /* Already left in progress: the server ignores paused -> paused, so keep the note through the job notes endpoint. */
    if (!note) { $('#pausebox').classList.remove('on'); return; }
    try {
      await api(`/api/jobs/${WORK.job.id}/notes`, {method: 'POST', body: {body: note, author: who, roll_number: n, important: false}});
      toast(`Note added to roll ${n}`); PANEL_NAME = null; PANEL_NEED = false;
      await openWork(WORK.job.id); loadFloor(true);
    } catch (e) { toast(e.message, true); }
    return;
  }
  try {
    await api(`/api/jobs/${WORK.job.id}/rolls/${n}`, {method: 'POST', body: {status, note, operator: who}});
    toast({paused: `Roll ${n} saved as in progress`, running: `Roll ${n} reopened`, pending: `Roll ${n} reset`}[status]);
    PANEL_NAME = null; PANEL_NEED = false;
    await openWork(WORK.job.id); loadFloor(true);
  } catch (e) { toast(e.message, true); }
}

function rangesText(nums) {
  const a = [...nums].sort((x, y) => x - y), out = [];
  for (let i = 0; i < a.length; i++) { let k = i; while (k + 1 < a.length && a[k + 1] === a[k] + 1) k++; out.push(k > i ? `${a[i]}–${a[k]}` : `${a[i]}`); i = k; }
  return out.join(', ');
}
async function workStatus(s, btn) {
  let who = ''; const at = btn && btn.getBoundingClientRect();
  if (s === 'Complete') { who = await askName('Who is completing this job?', `${WORK.job.customer}, ticket ${WORK.job.job_ticket || WORK.job.job_number}`); if (!who) return; }
  try { if (!await patchStatus(WORK.job.id, s, who)) return;
    toast(`Status set to ${s}`); if (s === 'Complete') jmConfetti(at);
    await openWork(WORK.job.id); loadFloor(true); }
  catch (e) { toast(e.message, true); }
}
async function loadJobHistory(id) {
  try {
    const d = await api('/api/activity?limit=30&job_id=' + id); const el = $('#w-hist'); if (!el) return;
    const j = WORK.job, label = `${j.customer} ${j.job_ticket || j.job_number}`;
    d.items.forEach(it => { it.message = it.message.replace(label + ': ', '').replace(label + ' ', ''); it.message = it.message.charAt(0).toUpperCase() + it.message.slice(1); });
    el.innerHTML = feedHtml(d.items, false) || '<div class="fi day">Nothing yet.</div>';
  }
  catch (_) {}
}

/* ───────────────────────── activity feed ───────────────────────── */
let FEED_FILTER = 'main';
document.querySelectorAll('#feed-seg button').forEach(b => b.onclick = () => {
  FEED_FILTER = b.dataset.f; FEED_SHOW = FEED_PAGE; document.querySelectorAll('#feed-seg button').forEach(x => x.classList.toggle('on', x === b)); loadFeed();
});
function feedHtml(items, withDays = true) {
  let h = '', lastDay = null;
  items.forEach(it => {
    const d = it.ts.slice(0, 10);
    if (withDays && d !== lastDay) { h += `<div class="fi day">${esc(feedDay(d))}</div>`; lastDay = d; }
    h += `<button class="fi k-${esc(it.kind)}" ${it.job_id && withDays ? `onclick="openJob(${it.job_id})"` : 'style="cursor:default"'}>
      ${esc(it.message)}<span class="meta">${esc(it.actor || '')}${it.actor ? ', ' : ''}${ago(it.ts)}</span></button>`;
  });
  return h;
}
/* The sidebar keeps each entry to two short lines: the job, then what happened. Runs of
   updates to one job's rolls fold into one entry, and routine items (template copies,
   priority moves, edits) only show under All. Hover an entry for the full wording; the
   job's own history (feedHtml above) still lists every entry in full. */
const FEED_ROUTINE = new Set(['template', 'priority', 'edited', 'proof', 'print', 'upload', 'import', 'data_added', 'serials']);
const FEED_PAGE = 10;
let FEED_SHOW = FEED_PAGE;
function feedJob(it) { return it.job_id ? `${it.customer || ''} ${it.job_ticket || it.job_number || ''}`.trim() : ''; }
function feedWhat(it) {
  const label = feedJob(it); let m = it.message || '';
  if (it.kind === 'created') {
    const n = /—\s*([\d,]+ labels(?: in \d+ rolls?)?)/.exec(m);
    return 'New job' + (n ? ', ' + n[1] : '');
  }
  if (label && m.startsWith(label)) m = m.slice(label.length).replace(/^[:\s]+/, '');
  if (it.kind === 'template' && it.job_id) return 'Template copied into Print';
  if (!it.kind.startsWith('note')) m = m.split(' — ')[0].split('; ')[0];
  return m ? m[0].toUpperCase() + m.slice(1) : '';
}
function feedGroups(items) {
  const out = [];
  items.forEach(it => {
    const key = it.job_id && it.kind.startsWith('roll') ? 'roll' : it.kind;
    const g = out[out.length - 1];
    if (g && it.job_id && g.job_id === it.job_id && g.key === key && !key.startsWith('note')
        && g.items[0].ts.slice(0, 10) === it.ts.slice(0, 10)) g.items.push(it);
    else out.push({key, job_id: it.job_id, items: [it]});
  });
  return out;
}
function feedLine(g) {
  const top = g.items[0];
  if (g.items.length > 1 && g.key === 'roll') {
    const p = /\((\d+) of (\d+)\)\s*$/.exec(top.message || '');
    if (p) return esc(`Rolls: ${p[1]} of ${p[2]} done`);
  }
  return esc(feedWhat(top));
}
/* One entry per job: back-to-back activity on the same job (same day) shares one name line. */
function feedBlocks(groups) {
  const out = [];
  groups.forEach(g => {
    const b = out[out.length - 1];
    if (b && g.job_id && b.job_id === g.job_id && b.groups[0].items[0].ts.slice(0, 10) === g.items[0].ts.slice(0, 10)) b.groups.push(g);
    else out.push({job_id: g.job_id, groups: [g]});
  });
  return out;
}
function feedAgo(ts) {
  const d = new Date(ts.replace(' ', 'T')), m = (Date.now() - d) / 60000;
  if (m < 1) return 'now';
  if (m < 60) return Math.floor(m) + 'm';
  if (m < 24 * 60 && d.getDate() === new Date().getDate()) return ts.slice(11, 16);
  return d.toLocaleDateString(undefined, {month: 'short', day: 'numeric'});
}
/* One calm row per job: the job, its latest change, and the time. Everything else that
   happened to it in that stretch is in the hover text and the job's own history. */
function feedRow(b) {
  const g = b.groups[0], top = g.items[0], job = feedJob(top);
  const all = b.groups.flatMap(x => x.items);
  const full = all.map(i => (i.actor ? i.actor + ': ' : '') + i.message).join('\n');
  const what = job ? feedLine(g) : '';
  return `<button class="af k-${esc(top.kind)}" title="${esc(full)}" ${top.job_id ? `onclick="openJob(${top.job_id})"` : 'style="cursor:default"'}>
    <span class="l1"><b>${/^(note_important|deleted|print_failed|serial_conflict)$/.test(top.kind) ? '<span class="dot"></span>' : ''}${esc(job || feedWhat(top))}</b>${what ? `<span class="l2">${what}</span>` : ''}</span>
    <span class="when"><time>${esc(feedAgo(top.ts))}</time>${top.actor ? `<span class="op">${esc(top.actor)}</span>` : ''}</span></button>`;
}
function feedDay(d) {
  if (d === localIso()) return 'Today';
  if (d === localIso(new Date(Date.now() - 864e5))) return 'Yesterday';
  return new Date(d + 'T12:00').toLocaleDateString(undefined, {weekday: 'short', month: 'short', day: 'numeric'});
}
async function loadFeed() {
  try {
    const d = await api('/api/activity?limit=150');
    const keep = {main: i => !FEED_ROUTINE.has(i.kind), all: () => true,
                  notes: i => i.kind.startsWith('note'), rolls: i => i.kind.startsWith('roll')}[FEED_FILTER];
    const groups = feedBlocks(feedGroups(d.items.filter(keep))), shown = groups.slice(0, FEED_SHOW);
    let h = '', lastDay = null;
    shown.forEach(g => {
      const day = g.groups[0].items[0].ts.slice(0, 10);
      if (day !== lastDay) { h += `<div class="fi day">${esc(feedDay(day))}</div>`; lastDay = day; }
      h += feedRow(g);
    });
    if (groups.length > shown.length) h += `<div class="feed-more"><button class="btn sm quiet" onclick="FEED_SHOW+=${FEED_PAGE};loadFeed()">Show more</button></div>`;
    else if (shown.length) h += '<div class="feed-end">Older activity is in each job\'s history.</div>';
    $('#feed-list').innerHTML = shown.length ? h : '<div class="empty" style="padding:24px 12px">Activity shows up here as jobs are created, rolls are checked off and notes are added.</div>';
  } catch (_) {}
}

/* ───────────────────────── open folder helper (settings) ───────────────────────── */
function showHelperState() {
  const on = localStorage.getItem('jm_helper') === '1';
  $('#helper-state').innerHTML = on
    ? '<span class="pill st-complete">On for this PC</span> Open folder opens File Explorer here.'
    : '<span class="pill st-pending">Not set up on this PC</span> Open folder copies the path instead.';
}
function setHelper(on) { localStorage.setItem('jm_helper', on ? '1' : '0'); showHelperState(); toast(on ? 'Open folder will open Explorer on this PC' : 'Open folder will copy the path on this PC'); }

/* ───────────────────────── roll sheet auto-print (per PC) ─────────────────────────
   A new job's roll tracking sheet prints by itself from a hidden frame. In the window opened by the
   Job Manager desktop shortcut (Settings, This PC) the browser runs with silent printing, so the
   sheet goes straight to this PC's default printer. In an ordinary browser window the print dialog
   opens instead. Sheets print one after another, never two at once. */
const lsGet = k => { try { return localStorage.getItem(k); } catch (_) { return null; } };
const lsSet = (k, v) => { try { localStorage.setItem(k, v); } catch (_) {} };
if (new URLSearchParams(location.search).get('silentprint') === '1') {
  lsSet('jm_silentprint', '1'); history.replaceState(null, '', location.pathname + location.hash);
}
const autoPrintOn = () => lsGet('jm_autoprint') !== '0';
const silentPrint = () => lsGet('jm_silentprint') === '1';
const PRINT_Q = []; let PRINT_BUSY = false;
function printRollSheets(jobs) {
  if (META && META.roll_print_host) return;          // the host PC prints it, silently
  if (!autoPrintOn() || !jobs.length) return;
  PRINT_Q.push(...jobs); pumpPrint();
}
function pumpPrint() {
  if (PRINT_BUSY || !PRINT_Q.length) return;
  PRINT_BUSY = true;
  const job = PRINT_Q.shift(), f = document.createElement('iframe');
  f.setAttribute('aria-hidden', 'true'); f.tabIndex = -1;
  f.style.cssText = 'position:fixed;left:-10000px;top:0;width:8.5in;height:11in;border:0';
  let done = false;
  const next = () => { if (done) return; done = true; setTimeout(() => { f.remove(); PRINT_BUSY = false; pumpPrint(); }, 1500); };
  f.onload = () => {
    try {
      const w = f.contentWindow; w.addEventListener('afterprint', next);
      if (silentPrint()) toast(`Roll sheet for ${job.number} sent to the printer`);
      w.focus(); w.print();
    } catch (e) { toast(`Roll sheet for ${job.number} didn't print: ${e.message}`, true); }
    next();
  };
  f.onerror = () => { toast(`Roll sheet for ${job.number} didn't load. Print it from the job.`, true); next(); };
  f.src = `/jobs/${job.id}/roll-sheet`;
  document.body.appendChild(f);
}
function showPrintState() {
  if (META && META.roll_print_host) { $('#s-autoprint').checked = false; $('#s-autoprint').disabled = true;
    $('#print-state').innerHTML = '<span class="pill st-complete">Host PC prints</span> New roll sheets and proofs print silently on the host PC. Nothing to set up on this PC.'; return; }
  $('#s-autoprint').checked = autoPrintOn();
  $('#print-state').innerHTML = !autoPrintOn()
    ? '<span class="pill st-cancelled">Off on this PC</span> Print roll sheets from the job when you need them.'
    : silentPrint()
      ? '<span class="pill st-complete">Straight to the printer</span> This window prints new roll sheets to this PC\'s default printer, no dialog.'
      : '<span class="pill st-pending">Print dialog opens</span> This window shows the print dialog for each new roll sheet. Use the shortcut below to skip it.';
}
function setAutoPrint(on) { lsSet('jm_autoprint', on ? '1' : '0'); showPrintState(); toast(on ? 'New roll sheets will print on this PC' : 'New roll sheets won\'t print by themselves on this PC'); }

/* ───────────────────────── serial records status (header) ───────────────────────── */
function showSerialStatus(h) {
  const el = $('#serial-status'); if (!el || !h) return;
  if (h.registry_gaps) { el.textContent = 'Serial registry incomplete: see Tools'; el.className = 'conn bad'; }
  else if (h.conflicts && h.conflicts.length) { el.textContent = `Serial conflict (${h.conflicts.length}): check`; el.className = 'conn bad'; }
  else if (!h.registry_ok) { el.textContent = 'Serial registry offline'; el.className = 'conn bad'; }
  else if (h.pending) { el.textContent = `Serials: ${h.pending} waiting to sync`; el.className = 'conn warn'; }
  else { el.textContent = 'Serial records OK'; el.className = 'conn'; }
  el.title = `Registry: ${h.registry_dir}${h.journal_path ? '\nJournal: ' + h.journal_path : '\nJournal: off (set a backup folder in Settings)'}`;
}

/* ───────────────────────── priority list (Jobs page card) ───────────────────────── */
let PRIORITY = [];
async function loadPriority() {
  try { PRIORITY = (await api('/api/priority')).jobs; } catch (_) { return; }
  renderPriority();
}
function renderPriority() {
  $('#pc-count').textContent = PRIORITY.length ? `${PRIORITY.length}` : '';
  const ids = new Set(PRIORITY.map(p => p.id));
  $('#dl-openjobs').innerHTML = JOBS.filter(j => !ids.has(j.id))
    .map(j => `<option value="${esc((j.job_ticket || j.job_number) + ' — ' + j.customer)}">`).join('');
  const L = $('#pc-list');
  if (!PRIORITY.length) { L.innerHTML = '<li class="pc-empty" style="cursor:default;display:block">Nothing prioritized. Add a ticket above, or use "Add to priority" on a job.</li>'; return; }
  L.innerHTML = PRIORITY.map((p, i) => `<li draggable="true" data-id="${p.id}" tabindex="0">
      <span class="rk">${i + 1}</span>
      <span class="t" onclick="openJob(${p.id})" style="cursor:pointer"><b>${esc(p.job_ticket || p.job_number)}</b> <span class="pill ${stc(p.status)}">${esc(p.status)}</span>
        <span class="l2">${esc(p.customer)}${p.roll_total ? ` · ${p.roll_done}/${p.roll_total} rolls` : ''}${p.due_date ? ` · due ${esc(p.due_date)}` : ''}</span></span>
      <span class="acts"><button title="Move up" aria-label="Move up" onclick="priorityMove(${p.id},-1)" ${i ? '' : 'disabled'}>↑</button>
        <button title="Move down" aria-label="Move down" onclick="priorityMove(${p.id},1)" ${i < PRIORITY.length - 1 ? '' : 'disabled'}>↓</button>
        <button title="Remove" aria-label="Remove from priority" onclick="priorityChange('remove',${p.id})">✕</button></span></li>`).join('');
  let dragId = null;
  L.querySelectorAll('li[draggable]').forEach(li => {
    li.addEventListener('dragstart', e => { dragId = +li.dataset.id; li.classList.add('drag'); e.dataTransfer.effectAllowed = 'move'; });
    li.addEventListener('dragend', () => { li.classList.remove('drag'); L.querySelectorAll('.over').forEach(x => x.classList.remove('over')); });
    li.addEventListener('dragover', e => { e.preventDefault(); L.querySelectorAll('.over').forEach(x => x.classList.remove('over')); li.classList.add('over'); });
    li.addEventListener('drop', e => {
      e.preventDefault(); const target = +li.dataset.id; if (!dragId || dragId === target) return;
      const order = PRIORITY.map(p => p.id).filter(id => id !== dragId);
      order.splice(order.indexOf(target), 0, dragId); prioritySave(order, dragId);
    });
    li.addEventListener('keydown', e => {
      if (e.altKey && e.key === 'ArrowUp') { e.preventDefault(); priorityMove(+li.dataset.id, -1); }
      if (e.altKey && e.key === 'ArrowDown') { e.preventDefault(); priorityMove(+li.dataset.id, 1); }
    });
  });
}
function priorityMove(id, d) {
  const order = PRIORITY.map(p => p.id), i = order.indexOf(id), k = i + d;
  if (k < 0 || k >= order.length) return;
  [order[i], order[k]] = [order[k], order[i]]; prioritySave(order, id);
}
async function prioritySave(order, moved) {
  try { PRIORITY = (await api('/api/priority', {method: 'POST', body: {action: 'order', ids: order, moved_id: moved}})).jobs; renderPriority(); loadJobs(); }
  catch (e) { toast(e.message, true); }
}
async function priorityChange(action, id) {
  try {
    PRIORITY = (await api('/api/priority', {method: 'POST', body: {action, job_id: id}})).jobs; renderPriority();
    toast(action === 'add' ? 'Added to priority' : 'Removed from priority');
    loadJobs(); if (CURRENT && CURRENT.job.id === id) openJob(id);
  } catch (e) { toast(e.message, true); }
}
function priorityAddFromInput() {
  const v = $('#pc-add').value.trim(); if (!v) return;
  const key = v.split(' — ')[0].trim().toLowerCase();
  const j = JOBS.find(x => (x.job_ticket || '').toLowerCase() === key || x.job_number.toLowerCase() === key);
  if (!j) return toast('No open job with that ticket', true);
  $('#pc-add').value = ''; priorityChange('add', j.id);
}

/* ───────────────────────── tools page ───────────────────────── */
const TF = ['customer', 'job_ticket', 'title', 'upc', 'start_serial', 'label_size', 'quantity', 'overage_pct', 'lpr', 'inlay_type', 'po_number', 'part_number'];
let DB_MODE = 'new';
async function loadTools() {
  csLoad();
  loadSuggestBox();
  try { const h = await api('/api/serials/health'); renderSerialHealth(h); } catch (_) {}
  const active = (await api('/api/jobs?view=active')).jobs;
  RFD_JOBS = active.filter(j => j.folder_path);
  $('#dl-rfdjobs').innerHTML = RFD_JOBS.map(j => `<option value="${esc(toolJobLabel(j))}">`).join('');
  const jobs = active.filter(j => j.upc && j.start_serial);
  $('#dl-upcjobs').innerHTML = jobs.map(j => `<option value="${esc(toolJobLabel(j))}">`).join('');
  TOOL_JOBS = jobs;
}
let TOOL_JOBS = [], RFD_JOBS = [];
const toolJobLabel = j => (j.job_ticket || j.job_number) + ' — ' + j.customer + ' — ' + j.job_number;

/* ───────────────────────── stock list: part # -> label size + inlay (stock_parts.py) ───────────────────────── */
let N_STOCK = null, N_STOCK_FILLED = {size: '', inlay: ''}, STK_EDIT = null, STK_FROM_FORM = false, STK_FILTER = '', STK_ROWS = [];
const stockRibbon = () => { if (typeof ribbonPreview === 'function') ribbonPreview('n'); };   // ribbon call-out, where that feature is in
const stockTags = s => [s.material, s.removable && 'Removable'].filter(Boolean);
const stockSay = s => [s.label_size, s.inlay, ...stockTags(s)].map(esc).join(', ');
// Clear Wet -> Clear Wet, White Wet -> Paper (Brett) go into the Material picker where the form has one (ribbon feature).
function stockMaterial(s) {
  const sel = $('#n-material');
  const m = s.ribbon_material;
  if (sel && m && !sel.value && [...sel.options].some(o => o.value === m)) { sel.value = m; sel.dispatchEvent(new Event('change')); }
}
async function checkStock() {
  const p = N('part').value.trim(), msg = $('#n-part-msg'); N_STOCK = null;
  msg.className = 'fieldmsg stockmsg';
  if (!p) { msg.textContent = ''; return; }
  let d;
  try { d = await api('/api/stock/lookup?part=' + encodeURIComponent(p)); } catch (_) { msg.textContent = ''; return; }
  if (N('part').value.trim() !== p) return;            // typed on since; a newer lookup is coming
  const s = d.part; N_STOCK = s;
  if (!s || s.status !== 'registered') {              // don't leave an earlier part's size and inlay behind
    ['size', 'inlay'].forEach(k => { if (N_STOCK_FILLED[k] && N(k).value.trim() === N_STOCK_FILLED[k]) N(k).value = ''; N_STOCK_FILLED[k] = ''; });
    updateSummary(); stockRibbon();
  }
  if (s && s.status === 'registered') {
    // Fill a field when it is blank or still holds what the stock list put there; never overwrite what someone typed.
    const fill = (k, v) => { const cur = N(k).value.trim();
      if (!cur || cur === N_STOCK_FILLED[k]) { N(k).value = v; N_STOCK_FILLED[k] = v; return true; }
      return cur.toLowerCase() === String(v).toLowerCase(); };
    const same = fill('size', s.label_size) & fill('inlay', s.inlay);
    msg.className = 'fieldmsg stockmsg ok';
    msg.innerHTML = `Stock list: <b class="data">${esc(s.part_number)}</b> is ${stockSay(s)}.`
      + (same ? ' Label size and inlay filled in.' : ` <span style="color:var(--red)">That differs from what's typed.</span> <a onclick="useStock()">Use the stock list's</a>`);
    stockMaterial(s); updateSummary(); stockRibbon(); runMatch();
  } else if (s) {
    msg.className = 'fieldmsg stockmsg';
    msg.innerHTML = `<b class="data">${esc(s.part_number)}</b> is saved on the stock list but its size and inlay aren't known yet. <a onclick="openStock(N_STOCK)">Fill them in</a>`;
  } else {
    msg.className = 'fieldmsg stockmsg bad';
    const sug = d.suggestions.length ? ` Did you mean ${d.suggestions.map(x => `<a data-p="${esc(x.part_number)}" onclick="pickStock(this.dataset.p)">${esc(x.part_number)}</a>`).join(', ')}?` : '';
    msg.innerHTML = `Not on the stock list.${sug} <a class="addstk" onclick="openStock(null, true)">+ Add to stock list</a>`;
  }
}
N('part').addEventListener('input', debounce(checkStock, 300));
function pickStock(p) { N('part').value = p; checkStock(); runMatch(); }
function useStock() {
  if (!N_STOCK) return;
  N('size').value = N_STOCK_FILLED.size = N_STOCK.label_size; N('inlay').value = N_STOCK_FILLED.inlay = N_STOCK.inlay;
  checkStock();
}
function openStock(row, fromForm) {
  STK_EDIT = row && row.id ? row : null; STK_FROM_FORM = !!fromForm || $('#ov-new').classList.contains('on');
  const src = STK_EDIT || (fromForm ? {part_number: N('part').value.trim(), label_size: N('size').value.trim(), inlay: N('inlay').value.trim()} : {});
  $('#stk-title').textContent = STK_EDIT ? 'Edit ' + STK_EDIT.part_number : 'Add a stock item code';
  $('#stk-part').value = src.part_number || ''; $('#stk-size').value = src.label_size || '';
  $('#stk-inlay').value = src.inlay || ''; $('#stk-notes').value = src.notes || ''; $('#stk-emsg').textContent = '';
  openOv('ov-stock');
  setTimeout(() => (src.part_number ? (src.label_size ? $('#stk-inlay') : $('#stk-size')) : $('#stk-part')).focus(), 30);
}
async function saveStock(btn) {
  const body = {part_number: $('#stk-part').value, label_size: $('#stk-size').value, inlay: $('#stk-inlay').value, notes: $('#stk-notes').value};
  if (!body.part_number.trim()) return $('#stk-emsg').textContent = 'Enter the item code';
  btn.disabled = true;
  try {
    const d = STK_EDIT ? await api('/api/stock/' + STK_EDIT.id, {method: 'PATCH', body}) : await api('/api/stock', {method: 'POST', body});
    closeOv('ov-stock');
    toast(d.part.status === 'registered' ? `${d.part.part_number} saved: ${d.part.label_size}, ${d.part.inlay}` : `${d.part.part_number} saved; it's waiting for its size and inlay`);
    await refreshStockMeta();
    if (STK_FROM_FORM && $('#ov-new').classList.contains('on')) { N('part').value = d.part.part_number; checkStock(); }
    if ($('#v-settings').classList.contains('on')) stockSearch();
  } catch (e) { $('#stk-emsg').textContent = e.message; } finally { btn.disabled = false; }
}
async function refreshStockMeta() {
  try { const m = await api('/api/meta'); META.stock = m.stock; META.parts = m.parts; META.inlays = m.inlays; META.label_sizes = m.label_sizes;
    fillPartList(m);
    $('#dl-inlays').innerHTML = m.inlays.map(c => `<option value="${esc(c)}">`).join('');
    $('#dl-sizes').innerHTML = m.label_sizes.map(c => `<option value="${esc(c)}">`).join(''); } catch (_) {}
}
const stockSearch = debounce(async () => {
  let d;
  try { d = await api('/api/stock?' + new URLSearchParams({q: $('#stk-q').value.trim(), status: STK_FILTER})); } catch (e) { $('#stk-out').textContent = e.message; return; }
  STK_ROWS = d.parts;
  $('#stk-count').textContent = `${d.counts.registered} item codes with size and inlay` + (d.counts.pending ? `, ${d.counts.pending} waiting for details` : '');
  $('#stk-out').innerHTML = d.parts.length ? `<table class="sertable"><thead><tr><th>Item code</th><th>Label size</th><th>Inlay</th><th>Material</th><th>Notes</th><th></th></tr></thead><tbody>
    ${d.parts.map((r, i) => `<tr class="${r.status === 'pending' ? 'stk-pending' : ''}"><td class="data nw">${esc(r.part_number)}</td>
      <td>${r.label_size ? esc(r.label_size) : '<i style="color:var(--muted)">not known yet</i>'}</td><td>${r.inlay ? esc(r.inlay) : '<i style="color:var(--muted)">not known yet</i>'}</td>
      <td>${esc(stockTags(r).join(', '))}</td><td>${esc(r.notes || '')}</td><td class="nw"><a class="lnk" style="cursor:pointer;color:var(--accent)" onclick="openStock(STK_ROWS[${i}])">${r.status === 'pending' ? 'Fill in' : 'Edit'}</a>
      · <a style="cursor:pointer;color:var(--muted)" onclick="removeStock(${i})">Remove</a></td></tr>`).join('')}</tbody></table>`
    : '<div class="none" style="color:var(--muted);font-size:13px;padding:8px 0">No item codes match.</div>';
}, 200);
document.querySelectorAll('#stk-filter button').forEach(b => b.onclick = () => {
  STK_FILTER = b.dataset.s; document.querySelectorAll('#stk-filter button').forEach(x => x.classList.toggle('on', x === b)); stockSearch();
});
async function removeStock(i) {
  const r = STK_ROWS[i];
  if (!await ask({title: `Remove ${r.part_number} from the stock list?`, text: 'Jobs that already used it keep their label size and inlay.', ok: 'Remove item code', danger: true})) return;
  try { await api('/api/stock/' + r.id, {method: 'DELETE'}); toast(r.part_number + ' removed'); stockSearch(); refreshStockMeta(); }
  catch (e) { toast(e.message, true); }
}
async function stockImport(inp) {
  const f = inp.files[0]; if (!f) return;
  const fd = new FormData(); fd.append('file', f); const msg = $('#stk-msg');
  msg.className = 'fieldmsg'; msg.textContent = 'Reading ' + f.name + '…';
  try {
    const d = await api('/api/stock/import', {method: 'POST', body: fd});
    msg.className = 'fieldmsg ok';
    msg.innerHTML = `${d.added.length} added, ${d.filled.length} filled in, ${d.unchanged} already on the list.`
      + (d.different.length ? ` <span style="color:var(--red)">${d.different.length} differ from the list and were left as they are: `
        + d.different.map(x => `${esc(x.part_number)} (list ${esc(x.list.join(', '))}; sheet ${esc(x.sheet.join(', '))})`).join('; ') + '.</span>' : '');
    stockSearch(); refreshStockMeta();
  } catch (e) { msg.className = 'fieldmsg bad'; msg.textContent = e.message; }
  inp.value = '';
}
document.querySelectorAll('#db-mode button').forEach(b => b.onclick = () => {
  DB_MODE = b.dataset.m; document.querySelectorAll('#db-mode button').forEach(x => x.classList.toggle('on', x === b));
  $('#db-new').hidden = DB_MODE !== 'new'; $('#db-job').hidden = DB_MODE !== 'job'; $('#db-msg').textContent = '';
});
/* Tools > Fill from ticket #: copies an existing job's details into the form (GET /api/tools/from-ticket, the same
   ticket match New job uses). Only the form changes; editing a filled box never touches the job.
   The encoding database switches to "For an existing job", so a job's UPC is never used to take a NEW range. */
let TOOL_FILL = null;
const TOOL_FILL_NAMES = {customer: 'customer', quantity: 'quantity', lpr: 'labels per roll', label_size: 'label size', start_serial: 'start serial'};
async function toolFill(p) {
  const box = $('#' + p + '-fill'), msg = $('#' + p + '-fill-msg'), ticket = box.value.trim();
  msg.className = 'fieldmsg';
  if (!ticket) { msg.className = 'fieldmsg bad'; msg.textContent = 'Enter a ticket number'; box.focus(); return; }
  let d;
  try { d = await api('/api/tools/from-ticket?ticket=' + encodeURIComponent(ticket)); }
  catch (e) {
    msg.className = 'fieldmsg bad';
    msg.textContent = e.status ? e.message : "Couldn't reach Job Manager. Check the connection and try again, or type the details yourself.";
    return;
  }
  const where = `${d.job_number} (${d.fields.customer || 'no customer'}, ${d.status}${d.archived ? ', archived' : ''})`
    + (d.others.length ? `, the newest job with this ticket (also on ${d.others.join(', ')})` : '');
  if (p === 't') {
    TF.forEach(k => { const el = $('#t-' + k), v = d.fields[k];
      el.value = v == null ? '' : String(v); el.classList.toggle('filled', v != null && v !== ''); });
    const miss = d.missing.map(k => TOOL_FILL_NAMES[k] || k);
    msg.className = 'fieldmsg ' + (miss.length ? 'bad' : 'ok');
    msg.textContent = `Filled from ${where}. Changes here are for this printout only; the job isn't changed.`
      + (miss.length ? ` Not on the job: ${miss.join(', ')}. Type ${miss.length > 1 ? 'them' : 'it'} before printing.` : '');
  } else {
    if (!d.has_serials) {
      msg.className = 'fieldmsg bad';
      msg.textContent = `${where} has no serial range, so it has no encoding database. Use New serial range only if it really needs new serials.`;
      return;
    }
    TOOL_FILL = {id: d.job_id, label: `${d.fields.job_ticket || d.job_number} — ${d.fields.customer} — ${d.job_number}`};
    document.querySelector('#db-mode button[data-m="job"]').click();
    $('#db-jobq').value = TOOL_FILL.label; $('#db-jobq').classList.add('filled');
    msg.className = 'fieldmsg ok';
    msg.textContent = `Picked ${where}. Download gives its recorded serials; no new serials are taken.`;
  }
}
function toolClear() {
  TF.forEach(k => { $('#t-' + k).value = ''; $('#t-' + k).classList.remove('filled'); });
  $('#t-fill').value = ''; $('#t-fill-msg').textContent = ''; $('#t-check').textContent = '';
}
TF.forEach(k => $('#t-' + k).addEventListener('input', e => e.target.classList.remove('filled')));
$('#db-jobq').addEventListener('input', () => { $('#db-jobq').classList.remove('filled'); TOOL_FILL = null; });
['t', 'db'].forEach(p => $('#' + p + '-fill').addEventListener('keydown', e => { if (e.key === 'Enter') { e.preventDefault(); toolFill(p); } }));
async function toolPrint(kind) {
  const q = new URLSearchParams({print: '1'});
  TF.forEach(k => { const v = $('#t-' + k).value.trim(); if (v) q.set(k, v.replace(/,/g, k === 'start_serial' ? '' : ',')); });
  const msg = $('#t-check'); msg.className = 'fieldmsg'; msg.textContent = '';
  const upc = $('#t-upc').value.trim(), start = +($('#t-start_serial').value.replace(/[^\d]/g, '')) || 0;
  if (upc && upcProblem(upc)) { msg.className = 'fieldmsg bad'; msg.textContent = 'UPC: ' + upcProblem(upc); return; }
  if (upc && start) {
    const total = prodQty($('#t-quantity').value, $('#t-overage_pct').value) || 1;
    try {
      const c = await api(`/api/serials/${upc}/check?start=${start}&end=${start + total - 1}`);
      msg.className = 'fieldmsg ' + (c.covered ? 'ok' : 'bad');
      msg.textContent = c.covered ? `These serials are recorded for this UPC (${c.jobs.join(', ')}).`
        : 'These serials are not recorded for this UPC. Fine for paper, but never encode from them.';
    } catch (_) {}
  }
  window.open(`/tools/${kind}?${q}`, '_blank');
}
async function toolDatabase(btn) {
  const msg = $('#db-msg'); msg.className = 'fieldmsg'; msg.textContent = '';
  let body;
  if (DB_MODE === 'job') {
    const v = $('#db-jobq').value.trim(), jn = v.split(' — ').pop().trim();
    const j = (TOOL_FILL && TOOL_FILL.label === v ? TOOL_FILL : null) || TOOL_JOBS.find(x => x.job_number === jn || x.job_ticket === v || x.job_number === v);
    if (!j) { msg.className = 'fieldmsg bad'; msg.textContent = 'Pick a job from the list'; return; }
    body = {mode: 'job', job_id: j.id};
  } else {
    const upc = $('#db-upc').value.trim();
    if (upcProblem(upc) || !upc) { msg.className = 'fieldmsg bad'; msg.textContent = 'UPC: ' + (upcProblem(upc) || 'required'); return; }
    if (!$('#db-qty').value) { msg.className = 'fieldmsg bad'; msg.textContent = 'Quantity is required'; return; }
    if (!$('#db-note').value.trim()) { msg.className = 'fieldmsg bad'; msg.textContent = "Say what it's for (it goes in the serial history)"; return; }
    const who = await askName('Who is taking these serials?', 'A new range is recorded in the serial registry under your name.'); if (!who) return;
    body = {mode: 'new', upc, quantity: $('#db-qty').value, overage_pct: $('#db-ov').value, qty_db: $('#db-qtydb').value, note: $('#db-note').value.trim(), operator: who};
  }
  btn.disabled = true; msg.textContent = 'Making the files…';
  try {
    const r = await fetch('/api/tools/database', {method: 'POST', headers: {'Content-Type': 'application/json', 'X-Operator': operator()}, body: JSON.stringify(body)})
      .catch(() => { throw new Error('No answer from the server.' + (DB_MODE === 'new' ? ' The serials may already be taken: look this UPC up under Serial numbers before you try again.' : ' Check that Job Manager is running, then try again.')); });
    if (!r.ok) { let d = {}; try { d = await r.json(); } catch (_) {} throw new Error(d.error || `Failed (${r.status})`); }
    const blob = await r.blob(), name = r.headers.get('X-File-Name') || 'database.xlsx', range = r.headers.get('X-Serial-Range');
    const a = document.createElement('a'); a.href = URL.createObjectURL(blob); a.download = name; document.body.appendChild(a); a.click(); a.remove();
    msg.className = 'fieldmsg ok';
    msg.textContent = `Downloaded ${name}` + (range ? `, serials ${range.split('-').map(Number).map(fmt).join(' – ')}` : '') + (DB_MODE === 'new' ? '. Recorded in the serial registry.' : '');
    if (DB_MODE === 'new') { $('#db-note').value = ''; }
  } catch (e) { msg.className = 'fieldmsg bad'; msg.textContent = e.message; }
  finally { btn.disabled = false; }
}
/* ───────────── customer data sheets (Tools) ───────────── */
let CS_KEY = null, CS_COLS = [], CS_EPC = '';
async function csLoad() {
  let d; try { d = await api('/api/custom-sheets'); } catch (e) { $('#cs-list').textContent = e.message; return; }
  const own = d.sheets.map(x => `<div class="row"><b>${esc(x.customer)}</b>
      <span class="grow sub">${esc((x.definition.columns || []).map(c => c.header).join(' | '))}${x.retired ? ' · <span class="bad">retired</span>' : ''}${x.broken ? ' · <span class="bad">can\u2019t be read</span>' : ''}<br>
      <small>${x.jobs} job(s)${x.next_serial != null ? ` · next serial ${fmt(x.next_serial)}` : ''}</small></span>
      <button class="btn sm" onclick="csOpen('${esc(x.sheet_key)}')">Edit</button>
      <button class="btn sm" onclick="csRetire('${esc(x.sheet_key)}', ${x.retired ? 'false' : 'true'})">${x.retired ? 'Turn back on' : 'Retire'}</button>
      ${x.jobs ? '' : `<button class="btn sm danger" onclick="csDelete('${esc(x.sheet_key)}')">Delete</button>`}</div>`).join('');
  const built = d.built_in.map(x => `<div class="row"><b>${esc(x.customer)}</b><span class="grow sub">${esc(x.label)}<br><small>Built in</small></span></div>`).join('');
  $('#cs-list').innerHTML = own + built;
  CS_LIST = d.sheets;
}
let CS_LIST = [];
function csOpen(key) {
  const x = key ? CS_LIST.find(s => s.sheet_key === key) : null, d = x ? x.definition : null;
  CS_KEY = key || null;
  $('#cs-title').textContent = x ? `Data sheet: ${x.customer}` : 'New data sheet';
  $('#cs-customer').value = d ? d.customer : ''; $('#cs-first').value = d ? d.first_serial : '1'; $('#cs-desc').value = d ? (d.description || '') : '';
  CS_COLS = d ? d.columns.map(c => ({...c})) : [{header: 'Serial', type: 'serial', digits: 8, base: 'dec'}, {header: 'EPC', type: 'serial', digits: 24, base: 'hex'}];
  CS_EPC = d ? d.epc_column : 'EPC';
  $('#cs-msg').textContent = ''; csRender(); openOv('ov-cs'); setTimeout(() => $('#cs-customer').focus(), 30);
}
function csRender() {
  const typeSel = (c, i) => `<select class="i" onchange="csSet(${i}, 'type', this.value)">${[['text', 'Fixed text'], ['serial', 'Serial (counts up)'], ['combine', 'Combine columns']]
    .map(([v, l]) => `<option value="${v}" ${c.type === v ? 'selected' : ''}>${l}</option>`).join('')}</select>`;
  const settings = (c, i) => c.type === 'text' ? `<input class="i data" value="${esc(c.value || '')}" placeholder="Same on every row" oninput="csSet(${i}, 'value', this.value)">`
    : c.type === 'serial' ? `<span style="display:flex;gap:6px;align-items:center"><input class="i data" style="width:70px" type="number" min="0" max="30" value="${c.digits || 0}" oninput="csSet(${i}, 'digits', this.value)" aria-label="Digits"><small>digits (0 = no padding)</small>
        <select class="i" style="width:auto" onchange="csSet(${i}, 'base', this.value)"><option value="dec" ${c.base !== 'hex' ? 'selected' : ''}>Decimal</option><option value="hex" ${c.base === 'hex' ? 'selected' : ''}>Hex</option></select></span>`
    : `<input class="i data" value="${esc(c.template || '')}" placeholder="{Prefix}{Serial}" oninput="csSet(${i}, 'template', this.value)">`;
  $('#cs-cols').innerHTML = CS_COLS.map((c, i) => `<tr>
    <td><input class="i" value="${esc(c.header || '')}" oninput="csSet(${i}, 'header', this.value)" aria-label="Column name"></td>
    <td>${typeSel(c, i)}</td><td>${settings(c, i)}</td>
    <td><input type="radio" name="cs-epc" ${c.header && c.header === CS_EPC ? 'checked' : ''} onchange="CS_EPC = CS_COLS[${i}].header; csPreview()" aria-label="This column is the EPC"></td>
    <td style="white-space:nowrap"><button class="btn quiet sm" onclick="csMove(${i}, -1)" ${i ? '' : 'disabled'} aria-label="Move up">↑</button><button class="btn quiet sm" onclick="csMove(${i}, 1)" ${i < CS_COLS.length - 1 ? '' : 'disabled'} aria-label="Move down">↓</button><button class="btn quiet sm" onclick="csDel(${i})" aria-label="Remove column">✕</button></td></tr>`).join('');
  csPreview();
}
function csSet(i, k, v) {
  const c = CS_COLS[i];
  if (k === 'header' && c.header === CS_EPC) CS_EPC = v;
  c[k] = k === 'digits' ? (+v || 0) : v;
  if (k === 'type') { if (v === 'serial') { c.digits = c.digits || 0; c.base = c.base || 'dec'; } csRender(); } else csPreview();
}
function csAddCol() { CS_COLS.push({header: `Column ${CS_COLS.length + 1}`, type: 'text', value: ''}); csRender(); }
function csDel(i) { CS_COLS.splice(i, 1); csRender(); }
function csMove(i, d) { const [c] = CS_COLS.splice(i, 1); CS_COLS.splice(i + d, 0, c); csRender(); }
const csBody = () => ({customer: $('#cs-customer').value.trim(), first_serial: $('#cs-first').value.replace(/[,\s]/g, ''), description: $('#cs-desc').value.trim(), columns: CS_COLS, epc_column: CS_EPC});
const csPreview = debounce(async () => {
  const box = $('#cs-prev');
  try {
    const p = await api('/api/custom-sheets/preview', {method: 'POST', body: {...csBody(), customer: csBody().customer || 'preview'}});
    box.innerHTML = `<table class="sertable"><thead><tr>${p.header.map(h => `<th>${esc(h)}${h === CS_EPC && h.toUpperCase() !== 'EPC' ? ' (EPC)' : ''}</th>`).join('')}</tr></thead>
      <tbody>${p.rows.map(r => `<tr>${r.map(v => `<td class="data">${esc(v)}</td>`).join('')}</tr>`).join('')}</tbody></table>
      <div class="sub" style="font-size:12px;margin-top:4px">EPC is ${p.epc_length} characters. Largest serial: ${BigInt(p.max_serial).toLocaleString()}.</div>
      ${p.warnings.map(w => `<div class="fieldmsg bad">${esc(w)}</div>`).join('')}`;
  } catch (e) { box.innerHTML = `<div class="fieldmsg bad">${esc(e.message)}</div>`; }
}, 250);
async function csSave(btn) {
  const msg = $('#cs-msg'); msg.textContent = '';
  const who = await askName(CS_KEY ? 'Who is changing this data sheet?' : 'Who is adding this data sheet?', 'Kept in the activity log.'); if (!who) return;
  btn.disabled = true;
  try {
    await api(CS_KEY ? `/api/custom-sheets/${CS_KEY}` : '/api/custom-sheets', {method: CS_KEY ? 'PUT' : 'POST', body: {...csBody(), operator: who}});
    closeOv('ov-cs'); toast('Data sheet saved'); csLoad(); META = await api('/api/meta');
  } catch (e) { msg.textContent = e.message; }
  finally { btn.disabled = false; }
}
async function csRetire(key, retired) {
  try { await api(`/api/custom-sheets/${key}/retire`, {method: 'POST', body: {retired}}); toast(retired ? 'Retired: hidden from New job' : 'Turned back on'); csLoad(); META = await api('/api/meta'); }
  catch (e) { toast(e.message, true); }
}
async function csDelete(key) {
  if (!await ask({title: 'Delete this data sheet?', text: 'No job has used it.', ok: 'Delete data sheet', danger: true})) return;
  try { await api(`/api/custom-sheets/${key}`, {method: 'DELETE'}); csLoad(); META = await api('/api/meta'); } catch (e) { toast(e.message, true); }
}

/* ───────────── roll tracker from the job's data file ───────────── */
let RFD = null, RFD_JOB = null;
async function toolRollsFromData() {
  const msg = $('#rfd-jobmsg'); msg.className = 'fieldmsg'; msg.textContent = '';
  const v = $('#rfd-jobq').value.trim();
  const hits = RFD_JOBS.filter(j => v === toolJobLabel(j) || v === j.job_number || v === j.job_ticket);
  if (hits.length !== 1) { msg.className = 'fieldmsg bad'; msg.textContent = hits.length ? 'More than one job has that ticket: pick it from the list' : 'Pick a job from the list'; return; }
  await rfdOpen(hits[0]);
}
/* The same window from a job's ⋯ menu and from Tools. */
function openRollsFromData() { const det = $('#jm-more'); if (det) det.open = false; return rfdOpen(CURRENT.job); }
async function rfdOpen(job) {
  RFD_JOB = job; RFD = null;
  $('#rfd-title').textContent = 'Build roll tracker: ' + toolJobLabel(RFD_JOB);
  $('#rfd-state').innerHTML = ''; $('#rfd-files').innerHTML = '';
  $('#rfd-msg').textContent = ''; $('#rfd-prev').innerHTML = ''; $('#rfd-ok').disabled = true; $('#rfd-up').value = '';
  openOv('ov-rfd'); await rfdLoad();
}
async function rfdLoad() {
  try { RFD = await api(`/api/jobs/${RFD_JOB.id}/data-files`); } catch (e) { $('#rfd-state').innerHTML = `<div class="warnbox">${esc(e.message)}</div>`; return; }
  $('#rfd-state').innerHTML = RFD.rolls_started ? `<div class="warnbox">${RFD.rolls_started} roll(s) have been started, so the roll tracker can't be replaced. You can still preview.</div>` : '';
  $('#rfd-files').innerHTML = RFD.files.length ? RFD.files.map((f, i) => `<label><input type="checkbox" value="${esc(f.name)}" ${f.error ? 'disabled' : 'checked'} onchange="rfdPreview()">
      <span class="data">${esc(f.name)}</span>${f.error ? ` <span class="bad">${esc(f.error)}</span>` : ''}</label>`).join('')
    : '<div class="sub">No data files in the Data folder yet. Upload one below.</div>';
  $('#rfd-lpr').value = RFD.lpr || '';
  rfdColumns();
}
// The column lists follow the first ticked file.
function rfdColumns() {
  const picked = [...document.querySelectorAll('#rfd-files input:checked')].map(x => x.value);
  const first = RFD.files.find(f => !f.error && picked.includes(f.name));
  const opts = first ? first.header.map((h, i) => `<option value="${i}">${esc(h || 'Column ' + (i + 1))}${first.sample[0] && first.sample[0][i] ? ' (e.g. ' + esc(String(first.sample[0][i]).slice(0, 28)) + ')' : ''}</option>`).join('') : '';
  $('#rfd-epc').innerHTML = opts; $('#rfd-ser').innerHTML = '<option value="">None</option>' + opts;
  if (first && first.epc != null) $('#rfd-epc').value = first.epc;
  $('#rfd-ser').value = first && first.serial != null ? first.serial : '';
  rfdPreview();
}
const rfdBody = () => ({files: [...document.querySelectorAll('#rfd-files input:checked')].map(x => x.value), epc_column: $('#rfd-epc').value,
                        serial_column: $('#rfd-ser').value, lpr: $('#rfd-lpr').value});
const rfdPreview = debounce(async () => {
  const box = $('#rfd-prev'), b = rfdBody(); $('#rfd-ok').disabled = true;
  if (!b.files.length || b.epc_column === '' || !b.lpr) { box.innerHTML = '<span class="sub">Choose file(s), the EPC column and labels per roll.</span>'; return; }
  try {
    const p = await api(`/api/jobs/${RFD_JOB.id}/rolls/from-data`, {method: 'POST', body: b});
    const r = p.rolls, gap = p.roll_count > r.length;
    box.innerHTML = `<b>${fmt(p.rows)} labels → ${p.roll_count} roll(s)</b> <span class="sub">(${p.files.map(f => esc(f.file) + ': ' + fmt(f.rows)).join(', ')})</span>
      <table class="sertable"><thead><tr><th>Roll</th><th class="num">Labels</th><th>First EPC</th><th>Last EPC</th>${p.serials ? '<th>Serials</th>' : ''}</tr></thead><tbody>
      ${r.map((x, i) => `${gap && i === 3 ? '<tr><td colspan="5" class="sub">…</td></tr>' : ''}<tr><td>${x.roll_number}</td><td class="num">${fmt(x.quantity)}</td><td class="data">${esc(x.epc_start)}</td><td class="data">${esc(x.epc_end)}</td>${p.serials ? `<td class="data">${fmt(x.serial_start)} – ${fmt(x.serial_end)}</td>` : ''}</tr>`).join('')}</tbody></table>
      ${p.warnings.map(w => `<div class="fieldmsg bad">${esc(w)}</div>`).join('')}`;
    $('#rfd-ok').disabled = !!RFD.rolls_started;
  } catch (e) { box.innerHTML = `<div class="fieldmsg bad">${esc(e.message)}</div>`; }
}, 250);
['rfd-epc', 'rfd-ser', 'rfd-lpr'].forEach(id => $('#' + id).addEventListener('input', rfdPreview));
async function rfdUpload(input) {
  if (!input.files.length) return;
  const fd = new FormData(); fd.append('folder', 'Data'); [...input.files].forEach(f => fd.append('files', f));
  try { await api(`/api/jobs/${RFD_JOB.id}/upload`, {method: 'POST', body: fd}); const added = [...fd.getAll('files')].map(f => f.name); input.value = ''; toast('Uploaded to Data'); await rfdLoad();
    // Tick only what was just uploaded, so it isn't mixed with the job's other data files.
    const boxes = [...document.querySelectorAll('#rfd-files input:not(:disabled)')];
    if (boxes.some(x => added.includes(x.value))) { boxes.forEach(x => x.checked = added.includes(x.value)); rfdColumns(); } }
  catch (e) { $('#rfd-msg').textContent = e.message; }
}
async function rfdApply(btn) {
  const b = rfdBody(), msg = $('#rfd-msg'); msg.textContent = '';
  const n = RFD.rolls;
  if (n && !await ask({title: `Replace the ${n === 1 ? 'roll' : n + ' rolls'} on this job?`, text: 'The roll tracker is rebuilt from the data file.', ok: 'Replace rolls', danger: true})) return;
  const who = await askName('Who is rebuilding the roll tracker?', 'Kept in the activity log.'); if (!who) return;
  btn.disabled = true;
  try {
    const r = await api(`/api/jobs/${RFD_JOB.id}/rolls/from-data`, {method: 'POST', body: {...b, apply: true, operator: who}});
    closeOv('ov-rfd'); toast(`Roll tracker rebuilt: ${r.roll_count} rolls` + (r.warnings.length ? ' (see warnings in the activity log)' : ''));
    if (CURRENT && CURRENT.job.id === RFD_JOB.id && $('#v-jobs').classList.contains('on')) openJob(RFD_JOB.id);
    refreshList();
  } catch (e) { msg.textContent = e.message; btn.disabled = false; }
}
function renderSerialHealth(h) {
  $('#ser-health').innerHTML = `
    <div>Registry: <span class="${h.registry_ok ? 'ok' : 'bad'}">${h.registry_ok ? 'reachable' : 'NOT reachable'}</span> <span class="data" style="color:var(--muted)">${esc(h.registry_dir)}</span>${h.registry_ok ? '' : ` — ${esc(h.registry_message)}`}</div>
    <div>Journal: ${h.journal_path ? `<span class="${h.journal_ok ? 'ok' : 'bad'}">${h.journal_ok ? 'on' : 'folder not reachable'}</span> <span class="data" style="color:var(--muted)">${esc(h.journal_path)}</span>` : '<span class="bad">off</span>: set a backup folder in Settings to keep a third copy on the share'}</div>
    ${h.registry_gaps ? `<div class="bad">${h.registry_gaps} UPC(s) have jobs that used serials past the end of their registry file. The old app's serial_registry folder was probably not copied: stop the app, copy it in, start again. Until then new jobs still start after the highest job in the database.</div>` : ''}
    <div>App database copy: <span class="ok">on</span>${h.pending ? `, <span class="bad">${h.pending} range(s) waiting for the registry</span>` : ''}</div>
    ${h.conflicts.length ? `<div class="bad" style="margin-top:4px">Conflicts: a range made while the registry was offline overlaps one made elsewhere. Check the jobs before encoding.</div>
      ${h.conflicts.map(c => `<div style="display:flex;gap:8px;align-items:center;flex-wrap:wrap">${esc(c.job_number)}, UPC <span class="data">${esc(c.upc)}</span>, ${fmt(c.start)}–${fmt(c.end)}
        <button class="btn sm" onclick="resolveConflict(${c.id}, '${esc(c.job_number)}')">I've checked this</button></div>`).join('')}` : ''}`;
}
async function resolveConflict(id, job) {
  const me = operator();
  await ask({title: `Conflict on ${job}: checked`, ok: 'Mark as reviewed', html: `
    <label class="f">What did you check?<textarea class="i" id="rc-note" rows="3" maxlength="500"></textarea></label>
    <label class="f">Your name<input class="i" id="rc-who" list="dl-names" maxlength="40" autocomplete="off" value="${esc(me)}"></label>
    <p class="hint">Saved in the serial history. The range stays recorded.</p>`,
  run: async () => {
    const note = $('#rc-note').value.trim(), who = $('#rc-who').value.trim();
    if (!note) throw new Error('Write what you checked'); if (!who) throw new Error('Enter your name');
    const r = await api(`/api/serials/conflicts/${id}/resolve`, {method: 'POST', body: {operator: who, note}});
    renderSerialHealth(r.health); showSerialStatus(r.health); toast('Conflict marked as reviewed. The range stays recorded.');
  }});
}
/* Suggestions box + hub. Name is optional: a pick list when Settings has operator names, else free typing. */
let SUGGEST = {open: [], completed: [], cleared: [], keep_days: 30}, SUGGEST_TAB = 'open', SUGGEST_DOING = null;
async function loadSuggestBox() {
  await loadEncoders();
  const box = $('#sg-name-box'), cur = ($('#sg-name') || {}).value || '';
  box.innerHTML = ENCODERS.length
    ? `<select class="i" id="sg-name"><option value="">Anonymous</option>${ENCODERS.map(n => `<option${n === cur ? ' selected' : ''}>${esc(n)}</option>`).join('')}</select>`
    : `<input class="i" id="sg-name" maxlength="40" autocomplete="off" placeholder="Leave blank to stay anonymous" value="${esc(cur)}">`;
  try { SUGGEST = await api('/api/suggestions'); } catch (_) {}
  $('#sg-count').textContent = SUGGEST.open.length;
}
async function suggestSubmit() {
  const msg = $('#sg-msg'), text = $('#sg-text').value.trim();
  msg.className = 'fieldmsg';
  if (!text) { msg.className = 'fieldmsg bad'; msg.textContent = 'Type a suggestion first.'; $('#sg-text').focus(); return; }
  $('#sg-go').disabled = true;
  try {
    const d = await api('/api/suggestions', {method: 'POST', body: {text, name: $('#sg-name').value}});
    $('#sg-text').value = ''; $('#sg-name').value = '';
    $('#sg-count').textContent = d.open_count;
    msg.className = 'fieldmsg ok'; msg.textContent = 'Thanks! Your suggestion was recorded.';
    setTimeout(() => { if (msg.textContent.startsWith('Thanks')) msg.textContent = ''; }, 6000);
  } catch (e) { msg.className = 'fieldmsg bad'; msg.textContent = e.message; }
  finally { $('#sg-go').disabled = false; }
}
async function openSuggestHub() {
  SUGGEST_TAB = 'open'; SUGGEST_DOING = null; $('#sgh-msg').textContent = ''; loadEncoders();
  try { SUGGEST = await api('/api/suggestions'); } catch (e) { return toast(e.message, true); }
  renderSuggestHub(); openOv('ov-suggest');
}
const localDay = (d = new Date()) => `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`;
const SUGGEST_EMPTY = {open: 'No open suggestions.', completed: 'Nothing completed yet.', cleared: 'Nothing cleared.'};
function renderSuggestHub() {
  document.querySelectorAll('#sgh-tabs button').forEach(b => b.classList.toggle('on', b.dataset.t === SUGGEST_TAB));
  ['open', 'completed', 'cleared'].forEach(t => { $('#sgh-n-' + t).textContent = (SUGGEST[t] || []).length; });
  $('#sg-count').textContent = SUGGEST.open.length;
  const tab = SUGGEST_TAB, rows = SUGGEST[tab] || [];
  $('#sgh-note').textContent = {
    open: 'Newest first. Press Complete once a suggestion has been taken care of, or Clear to drop it without doing it.',
    completed: 'The record of what was taken care of, who worked on it and when. Most recent first.',
    cleared: `Cleared suggestions stay here for ${SUGGEST.keep_days} days in case one was cleared by mistake, then they are removed.`}[tab];
  $('#sgh-all').hidden = tab === 'completed';
  $('#sgh-all').textContent = tab === 'cleared' ? 'Put all back' : 'Clear all';
  $('#sgh-all').disabled = !rows.length;
  const who = r => `<span>${esc(r.name || 'Anonymous')}</span><span>${esc(dayTime(r.created_at))}</span>`;
  const item = r => {
    if (tab === 'completed') return `<div class="sgh-item done"><p>${esc(r.text)}</p>
      <div class="sgh-meta">${who(r)}<span class="sgh-done">✓ Taken care of by <b>${esc(r.completed_by)}</b> on <b>${esc(r.completed_on)}</b></span>
        <button class="btn sm quiet" onclick="suggestReopen(${r.id})">Reopen</button></div></div>`;
    if (tab === 'cleared') return `<div class="sgh-item"><p>${esc(r.text)}</p>
      <div class="sgh-meta">${who(r)}<span>Cleared ${esc(dayTime(r.cleared_at))}${r.cleared_by ? ' by ' + esc(r.cleared_by) : ''}</span>
        <button class="btn sm" onclick="suggestClear([${r.id}], true)">Put back</button></div></div>`;
    const doing = SUGGEST_DOING === r.id;
    const nameField = ENCODERS.length
      ? `<select class="i" id="sgc-by"><option value="">Pick a name</option>${ENCODERS.map(n => `<option>${esc(n)}</option>`).join('')}</select>`
      : `<input class="i" id="sgc-by" maxlength="40" autocomplete="off" list="dl-names">`;
    return `<div class="sgh-item${doing ? ' doing' : ''}"><p>${esc(r.text)}</p>
      <div class="sgh-meta">${who(r)}${doing ? '' : `<span class="sgh-acts"><button class="btn sm quiet" onclick="suggestClear([${r.id}])">Clear</button>
        <button class="btn sm primary" onclick="suggestStartComplete(${r.id})">Complete</button></span>`}</div>
      ${doing ? `<div class="sgh-complete">
        <label class="f">Worked on by${nameField}</label>
        <label class="f">Date taken care of<input class="i" id="sgc-on" type="date" value="${localDay()}" max="${localDay()}"></label>
        <span class="sgh-acts"><button class="btn sm" onclick="suggestStartComplete(null)">Cancel</button>
          <button class="btn sm primary" onclick="suggestComplete(${r.id})">Mark complete</button></span></div>` : ''}</div>`;
  };
  $('#sgh-list').innerHTML = rows.length ? rows.map(item).join('')
    : `<div class="empty">${SUGGEST_EMPTY[tab]}</div>`;
}
async function suggestStartComplete(id) {
  if (id !== null) await loadEncoders();
  SUGGEST_DOING = id; $('#sgh-msg').textContent = ''; renderSuggestHub();
  if (id !== null) $('#sgc-by').focus();
}
async function suggestComplete(id) {
  const by = $('#sgc-by').value.trim(), on = $('#sgc-on').value;
  if (!by) { $('#sgh-msg').textContent = 'Pick who worked on it.'; $('#sgc-by').focus(); return; }
  if (!on) { $('#sgh-msg').textContent = 'Pick the date it was taken care of.'; $('#sgc-on').focus(); return; }
  try {
    SUGGEST = await api(`/api/suggestions/${id}/complete`, {method: 'POST', body: {by, on}});
    SUGGEST_DOING = null; renderSuggestHub();
    $('#sgh-msg').textContent = `Marked complete by ${by}. It is in the Completed list.`;
  } catch (e) { if (e.data && e.data.open) { SUGGEST = e.data; SUGGEST_DOING = null; renderSuggestHub(); } $('#sgh-msg').textContent = e.message; }
}
async function suggestReopen(id) {
  try { SUGGEST = await api(`/api/suggestions/${id}/complete`, {method: 'POST', body: {reopen: true}}); renderSuggestHub(); $('#sgh-msg').textContent = 'Moved back to Open.'; }
  catch (e) { toast(e.message, true); }
}
document.querySelectorAll('#sgh-tabs button').forEach(b => b.onclick = () => { SUGGEST_TAB = b.dataset.t; SUGGEST_DOING = null; $('#sgh-msg').textContent = ''; renderSuggestHub(); });
async function suggestClear(ids, restore = false, all = false) {
  try {
    const d = await api('/api/suggestions/clear', {method: 'POST', body: {ids, all, restore}});
    SUGGEST = d; renderSuggestHub();
    $('#sgh-msg').textContent = restore ? `${d.changed} put back.` : `${d.changed} cleared. You can put ${d.changed === 1 ? 'it' : 'them'} back from Cleared.`;
  } catch (e) { toast(e.message, true); }
}
async function suggestClearAll() {
  const cleared = SUGGEST_TAB === 'cleared', n = (cleared ? SUGGEST.cleared : SUGGEST.open).length;
  if (!n) return;
  if (!cleared && !await ask({title: `Clear ${n === 1 ? 'the open suggestion' : `all ${n} open suggestions`}?`, text: `They stay under Cleared for ${SUGGEST.keep_days} days.`, ok: 'Clear'})) return;
  suggestClear(cleared ? SUGGEST.cleared.map(r => r.id) : [], cleared, !cleared);
}
function openSerialTool() { showView('tools'); setToolsSection('serial'); setTimeout(() => { $('#serial-tool').scrollIntoView({behavior: 'smooth'}); $('#ser-upc').focus(); }, 50); }
async function serialLookup() {
  const upc = $('#ser-upc').value.trim(), out = $('#ser-out');
  if (upcProblem(upc) || !upc) { out.innerHTML = `<div class="fieldmsg bad">${esc(upcProblem(upc) || 'Enter a UPC')}</div>`; return; }
  let h; try { h = await api('/api/serials/' + upc); } catch (e) { out.innerHTML = `<div class="fieldmsg bad">${esc(e.message)}</div>`; return; }
  out.innerHTML = `
    <div style="font-size:14px"><b>Next free serial: <span class="data">${fmt(h.next_start)}</span></b>
      <span style="color:var(--muted);font-size:13px"> · ${h.jobs} job(s), ${fmt(h.used)} serials recorded${h.registry_ok ? '' : ' · registry offline: showing the app database copy'}</span></div>
    ${h.rows.length ? `<div style="overflow:auto;max-height:280px"><table class="sertable"><thead><tr><th>Job / record</th><th>Serials</th><th class="num">Qty</th><th>When / who</th><th>Note</th><th>State</th></tr></thead><tbody>
      ${h.rows.map(r => `<tr class="${r.state === 'CONFLICT' ? 'conflict' : r.state.startsWith('waiting') ? 'waiting' : ''}"><td class="data">${esc(r.job_number)}</td>
        <td class="data">${fmt(r.start)} – ${fmt(r.end)}</td><td class="num">${fmt(r.qty)}</td><td>${esc(dayTime(r.when))}${r.by ? '<br>' + esc(r.by) : ''}</td>
        <td>${esc(r.note)}</td><td>${esc(r.state)}${r.in_registry === false ? ' (database only)' : ''}</td></tr>`).join('')}</tbody></table></div>` : '<p style="color:var(--muted);font-size:13px">Nothing recorded for this UPC. The first job will start at 26,000,000,001.</p>'}
    <div class="seracts">
      <div class="box"><h3>Set a range aside</h3>
        <div class="grid2"><label class="f">Quantity<input class="i" id="sr-qty" type="number" min="1"></label>
          <label class="f">Start at (optional)<input class="i data" id="sr-start" placeholder="${fmt(h.next_start)}"></label></div>
        <label class="f">Why<input class="i" id="sr-note" maxlength="200" placeholder="e.g. held for Acme reorder"></label>
        <button class="btn" onclick="serialChange('reserve')">Reserve</button></div>
      <div class="box"><h3>Record serials used outside this app</h3>
        <label class="f">Last serial used<input class="i data" id="sh-last" placeholder="e.g. 26,004,500,000"></label>
        <label class="f">Where / why<input class="i" id="sh-note" maxlength="200" placeholder="e.g. 2025 runs before Job Manager"></label>
        <button class="btn" onclick="serialChange('history')">Record</button></div>
    </div>`;
}
async function serialChange(kind) {
  const upc = $('#ser-upc').value.trim(), num = id => +($(id).value.replace(/[^\d]/g, '')) || 0;
  const body = kind === 'reserve' ? {kind, qty: num('#sr-qty'), start: num('#sr-start') || '', note: $('#sr-note').value.trim()}
                                  : {kind, last_used: num('#sh-last'), note: $('#sh-note').value.trim()};
  if (kind === 'reserve' && !body.qty) return toast('Enter a quantity', true);
  if (kind === 'history' && !body.last_used) return toast('Enter the last serial used', true);
  if (!body.note) return toast('Add a note saying why', true);
  const who = await askName(kind === 'reserve' ? 'Who is reserving these serials?' : 'Who is recording this?'); if (!who) return;
  try {
    const r = await api('/api/serials/' + upc, {method: 'POST', body: {...body, operator: who}});
    toast(r.changed === false ? 'No change: the registry already starts after that serial' : kind === 'reserve' ? `Reserved ${fmt(r.start)} – ${fmt(r.end)}` : `Recorded. Next serial is ${fmt(r.next_start)}`);
    serialLookup();
  } catch (e) { toast(e.message, true); }
}


/* Rewind page link + QR code */
async function loadRewind() { $('#rw-base').value = (META.settings.rewind_base_url || ''); }
async function loadFloorLink() {
  try {
    const d = await api('/api/floor/link');
    $('#fl-url').textContent = d.url;
    $('#fl-qr').innerHTML = d.qr ? `<img alt="QR code for the floor page" src="/floor/qr.svg?t=${Date.now()}">` : 'QR needs one extra package. Run run.bat again.';
    const n = $('#fl-note'); n.className = 'fieldmsg ' + (d.shareable ? 'ok' : 'bad');
    n.textContent = d.shareable ? `Address taken from ${d.source}.` : 'This address only works on this PC. Open Settings from another PC, or type the host PC\'s address below.';
  } catch (e) { $('#fl-note').textContent = e.message; }
}
async function saveRewind(btn) {
  btn.disabled = true;
  try { await api('/api/settings', {method: 'POST', body: {rewind_base_url: $('#rw-base').value.trim()}}); await loadMeta(); toast('Address saved'); loadRewind(); loadFloorLink(); }
  catch (e) { toast(e.message, true); } finally { btn.disabled = false; }
}

/* ───────────────────────── help ───────────────────────── */
/* Help how-tos and fixes (help/ on the server). Pages are Markdown; the
   renderer below only knows what help/app/*.md writes. */

let HELP = null, HELP_PAGES = [], HELP_BY_ID = {}, HELP_CUR = '', HELP_LOADING = null;
function helpRef(kind, key) {
  if (kind === 'wi') { const p = HELP_PAGES.find(x => x.wi === key); return p ? p.id : ''; }
  return HELP_BY_ID[key] ? key : '';
}
async function loadHelp(open) {
  if (!HELP) {
    try { HELP = await (HELP_LOADING ||= api('/api/help')); }
    catch (e) { HELP_LOADING = null; $('#help-page').innerHTML = `<div class="empty">Help couldn't be loaded: ${esc(e.message)}. <button class="btn sm" onclick="loadHelp()">Retry</button></div>`; return; }
    helpIndex();
  }
  if ($('#q-help').value.trim()) helpSearchRender(); else helpOpen(open ?? HELP_CUR);
}
/* Team tips come from the app database; they form their own area and also show under the page they're tied to. */
const TEAM_INTRO = 'Tips and photos written by the team: printer quirks at a station, a customer\'s special handling, a photo of a loading path. Anyone can add one; every change is kept, and a removed tip can be put back.\n\nTips show up when you search Help.\n\nTo put a note or photo on a Help page, open that page and press **Add a team note or photo** at the bottom.';
let HELP_NOTES = {};
function helpIndex() {
  HELP.areas = HELP.areas.filter(a => a.id !== 'team');
  const tips = HELP.tips || [];
  const team = {id: 'team', num: '', title: 'Team tips', short: 'Team tips', kind: 'team',
    pages: [{id: 'team/overview', num: '', title: 'Team tips', wi: '', md: TEAM_INTRO},
      ...tips.map(t => ({id: 'team/' + t.id, num: '', title: t.title, wi: '', md: t.body, tip: t}))]};
  const at = HELP.areas.findIndex(a => a.kind === 'wi');
  HELP.areas.splice(at < 0 ? HELP.areas.length : at, 0, team);
  HELP_PAGES = []; HELP_BY_ID = {}; HELP_NOTES = {};
  HELP.areas.forEach(a => a.pages.forEach(p => { p.area = a; p.text = mdPlain(p.md); HELP_PAGES.push(p); HELP_BY_ID[p.id] = p; }));
  tips.forEach(t => { if (t.page_id) (HELP_NOTES[t.page_id] ||= []).push(t); });
}
/* Picks up tips written on other PCs without reloading the page. */
async function helpRefresh() {
  let d; try { d = await api('/api/help'); } catch (e) { return; }
  const same = HELP && JSON.stringify(d.tips) === JSON.stringify(HELP.tips);
  if (same) { if (!$('#q-help').value.trim()) helpOpen(HELP_CUR); return; }
  HELP = d; helpIndex();
  if ($('#q-help').value.trim()) helpSearchRender(); else helpOpen(HELP_CUR);
}
$('#q-help').addEventListener('focus', () => { if (HELP && !$('#q-help').value.trim()) helpRefresh(); });
async function helpReload(open) {
  HELP = null; HELP_LOADING = null;
  await loadHelp(open);
}
function helpPageLabel(p) { return p.title.replace(/^WI-ENC-\d{3}:\s*/, ''); }
function helpNav() {
  const cur = HELP_BY_ID[HELP_CUR], curArea = cur ? cur.area : null;
  let h = `<button type="button" class="hn-home${HELP_CUR ? '' : ' on'}" onclick="helpOpen('')">Start here</button>`;
  let wiStarted = false;
  for (const a of HELP.areas) {
    const open = a === curArea;
    if (a.kind === 'wi' && !wiStarted) { wiStarted = true; h += `<button type="button" class="hn-area hn-fb${HELP_CUR === 'feedback' ? ' open' : ''}" onclick="helpOpen('feedback')">Page feedback</button><div class="hn-sep">Work instructions</div>`; }
    else if (a.kind !== 'wi' && a === HELP.areas[0]) h += '<div class="hn-sep first">Job Manager</div>';
    h += `<button type="button" class="hn-area${open ? ' open' : ''}" aria-expanded="${open}" onclick="helpOpen('${esc(a.pages[0].id)}')">${esc(a.short)}</button>`;
    if (open && a.pages.length > 1) {
      const overview = p => a.kind === 'wi' ? p.num === a.num : /\/overview$/.test(p.id);
      h += '<div class="hn-pages">' + a.pages.map(p => `<a href="#help/${esc(p.id)}" class="${p.id === HELP_CUR ? 'on' : ''}"${p.id === HELP_CUR ? ' aria-current="page"' : ''}>`
        + (p.num && !overview(p) ? `<span class="hn-num">${esc(p.num)}</span>` : '') + `<span>${esc(overview(p) ? 'Overview' : helpPageLabel(p))}</span></a>`).join('') + '</div>';
    }
  }
  if (!wiStarted) h += `<button type="button" class="hn-area hn-fb${HELP_CUR === 'feedback' ? ' open' : ''}" onclick="helpOpen('feedback')">Page feedback</button>`;
  $('#help-nav').innerHTML = h;
}
function helpHome() {
  const first = a => a && a.pages[0] ? a.pages[0].id : '';
  const area = id => HELP.areas.find(a => a.id === id);
  const tile = (id, title, sub) => HELP_BY_ID[id] ? `<a class="hh-tile" href="#help/${esc(id)}"><b>${esc(title)}</b><span>${esc(sub)}</span></a>` : '';
  return `<h2 class="hp-title">Need Help?</h2>
    <p class="hp-lede">Search above, or start with one of these.</p>
    <div class="hh-tiles">
      ${tile(first(area('jm')), 'Something went wrong', 'Common problems and what to do')}
      ${tile(first(area('guide')), 'Use Job Manager', 'How each screen works')}
    </div>
    <div class="hp-acts"><button class="btn primary sm" onclick="tipOpen()">+ Add a tip</button><span class="sub">Anyone can add one. Tips show up in search.</span></div>`;
}
function helpOpen(id) {
  if (!HELP) { loadHelp(id); return; }
  const special = id === 'feedback' || id === 'team/removed';
  if (!special) id = id && HELP_BY_ID[id] ? id : (id && HELP.areas.find(a => a.id === id) ? HELP.areas.find(a => a.id === id).pages[0].id : '');
  HELP_CUR = id;
  if ($('#q-help').value) $('#q-help').value = '';
  helpNav();
  const el = $('#help-page');
  if (!id) el.innerHTML = helpHome();
  else if (id === 'feedback') helpFeedbackPage(el);
  else if (id === 'team/removed') helpRemovedPage(el);
  else {
    const p = HELP_BY_ID[id], a = p.area, i = HELP_PAGES.indexOf(p);
    const prev = HELP_PAGES[i - 1], next = HELP_PAGES[i + 1];
    const s = HELP.source || {};
    el.innerHTML = `<nav class="hp-crumb" aria-label="Breadcrumb"><a href="#help/">Help</a> › <a href="#help/${esc(a.pages[0].id)}">${a.num ? esc(a.num) + '. ' : ''}${esc(a.short)}</a></nav>
      <h2 class="hp-title">${p.num ? `<span class="hp-num">${esc(p.num)}</span>` : ''}${esc(p.title)}</h2>
      ${p.tip ? `<p class="hp-by">Written by ${esc(p.tip.created_by || '')}${p.tip.updated_at !== p.tip.created_at ? ` · changed by ${esc(p.tip.updated_by || '')} ${esc(day(p.tip.updated_at))}` : ''}${p.tip.page_id && HELP_BY_ID[p.tip.page_id] ? ` · shows on <a class="xref" href="#help/${esc(p.tip.page_id)}">${esc(helpPageLabel(HELP_BY_ID[p.tip.page_id]))}</a>` : ''}</p>` : ''}
      <div class="md">${mdToHtml(p.md, helpRef)}</div>
      ${p.id === 'team/overview' ? `<div class="hp-acts"><button class="btn primary sm" onclick="tipOpen()">+ New tip</button><a class="btn sm" href="#help/team/removed">Removed tips</a></div>` : ''}
      ${p.tip ? `<div class="hp-acts"><button class="btn sm" onclick="tipOpen(${+p.tip.id})">Edit</button><button class="btn sm quiet" onclick="tipHistory(${+p.tip.id})">Earlier versions</button><button class="btn sm quiet" onclick="tipRemove(${+p.tip.id})">Remove</button></div><div id="tip-hist"></div>` : ''}
      ${helpNotesHtml(p)}
      ${helpAskHtml(p)}
      <div class="hp-foot">
        <div class="hp-pn">${prev ? `<a class="btn sm" href="#help/${esc(prev.id)}">‹ ${esc(prev.num || '')} ${esc(helpPageLabel(prev))}</a>` : ''}
          ${next ? `<a class="btn sm" href="#help/${esc(next.id)}">${esc(next.num || '')} ${esc(helpPageLabel(next))} ›</a>` : ''}</div>
        <button type="button" class="btn sm quiet" onclick="helpPrint()">Print this page</button>
      </div>
      ${a.kind === 'wi' && s.revision ? `<p class="hp-src">Master Work Instructions, revision ${esc(s.revision)}${s.date ? ', ' + esc(s.date) : ''}${s.pdf ? ' · <a href="/help/work-instructions.pdf" target="_blank" rel="noopener">PDF</a>' : ''}. If a step can't be done as written, stop and call your Encoding Lead.</p>` : ''}`;
  }
  const want = '#help/' + id;
  if (location.hash !== want && $('#v-help').classList.contains('on')) history.replaceState(null, '', location.pathname + location.search + want);
  window.scrollTo(0, 0);
}
function helpSearchRender() {
  const q = $('#q-help').value.trim();
  if (!q) { helpOpen(HELP_CUR); return; }
  if (!HELP) return;
  const hits = helpSearch(HELP_PAGES, q);
  const words = q.toLowerCase().split(/\s+/).filter(w => w.length > 1).map(w => w.replace(/[.*+?^${}()|[\]\\]/g, '\\$&'));
  const mark = t => words.length ? esc(t).replace(new RegExp('(' + words.join('|') + ')', 'gi'), '<mark>$1</mark>') : esc(t);
  $('#help-page').innerHTML = `<h2 class="hp-title">${hits.length ? hits.length + (hits.length === 1 ? ' page' : ' pages') : 'Nothing found'} for “${esc(q)}”</h2>`
    + (hits.length ? '<div class="hs-list">' + hits.map((r, k) => `<a class="hs-hit${k ? '' : ' first'}" href="#help/${esc(r.page.id)}">
        <span class="hs-t">${r.page.num ? `<span class="hn-num">${esc(r.page.num)}</span>` : ''}${mark(helpPageLabel(r.page))}</span>
        <span class="hs-a">${esc(r.page.area.num ? r.page.area.num + '. ' + r.page.area.short : r.page.area.title)}</span>
        <span class="hs-s">${mark(r.snippet)}</span></a>`).join('') + '</div>'
      : `<p class="hp-lede">Try fewer or different words: the message on the screen, or the name of a screen. If you're stuck, call your Encoding Lead.</p><p class="hp-lede">Know the answer? <button class="btn sm" onclick="tipOpen()">+ Add a tip</button></p>`);
}
function helpPrint() {
  document.body.classList.add('print-help');
  const done = () => { document.body.classList.remove('print-help'); window.removeEventListener('afterprint', done); };
  window.addEventListener('afterprint', done);
  window.print();
  setTimeout(done, 1000);
}
$('#q-help').addEventListener('input', debounce(helpSearchRender, 150));
$('#q-help').addEventListener('keydown', e => {
  if (e.key === 'Escape') { e.target.value = ''; helpOpen(HELP_CUR); }
  if (e.key === 'Enter') { const f = $('#help-page .hs-hit.first'); if (f) { e.preventDefault(); helpOpen(f.getAttribute('href').slice(6)); } }
});
/* Links to Help pages anywhere in the app: <a href="#help/jm/backups">. */
function helpFromHash() {
  const m = location.hash.match(/^#help\/?(.*)$/);
  if (!m) return false;
  if (!$('#v-help').classList.contains('on')) showView('help');
  loadHelp(decodeURIComponent(m[1]));
  return true;
}
window.addEventListener('hashchange', helpFromHash);
document.addEventListener('click', e => {
  const a = e.target.closest && e.target.closest('a[href^="#help/"]');
  if (!a || e.ctrlKey || e.metaKey || e.shiftKey) return;
  e.preventDefault();
  const id = a.getAttribute('href').slice(6);
  closeAnyOverlay();
  if (!$('#v-help').classList.contains('on')) showView('help');
  loadHelp(id);
});
function closeAnyOverlay() { document.querySelectorAll('.ov.on').forEach(o => closeOv(o.id)); }
/* A small "What to do" link to a Help page, for messages elsewhere in the app. */
function helpLink(id, text = 'What to do') { return `<a class="help-link" href="#help/${id}">${text}</a>`; }

/* ── Team notes, "Did this help?" and the tip editor ── */
function helpNotesHtml(p) {
  if (p.area.kind === 'team') return '';
  const notes = HELP_NOTES[p.id] || [];
  const list = notes.map(t => `<div class="hp-note"><div class="hp-note-h"><b>${esc(t.title)}</b><span>${esc(t.updated_by || t.created_by || '')} · ${esc(day(t.updated_at))}</span>
      <button class="btn sm quiet" onclick="tipOpen(${+t.id})">Edit</button></div><div class="md">${mdToHtml(t.body, helpRef)}</div></div>`).join('');
  return `<section class="hp-notes" aria-label="Team notes">${notes.length ? '<h3>Team notes</h3>' + list : ''}
    <button type="button" class="btn sm quiet hp-addnote" onclick="tipOpen(null, '${esc(p.id)}')">+ Add a team note or photo</button></section>`;
}
const HELP_ASKED = {};
function helpAskHtml(p) {
  if (p.area.id === 'news' || p.id === 'team/overview') return '';
  const done = HELP_ASKED[p.id];
  return `<div class="hp-ask" id="hp-ask">${done ? `<span>Thanks. ${done === 'no' ? 'Your note went to the Encoding Leads.' : ''}</span>`
    : `<span>Did this page help?</span><button class="btn sm" onclick="helpAnswer(true)">Yes</button><button class="btn sm" onclick="helpAnswer(false)">No</button>`}</div>`;
}
async function helpAnswer(yes, note) {
  const id = HELP_CUR, box = $('#hp-ask');
  if (!yes && note === undefined) {
    box.innerHTML = `<label class="f hp-ask-note">What was missing or wrong? (optional)<textarea class="i" id="hp-ask-t" rows="3" maxlength="1000"></textarea></label>
      <button class="btn sm primary" onclick="helpAnswer(false, $('#hp-ask-t').value)">Send</button>`;
    $('#hp-ask-t').focus(); return;
  }
  try { await api('/api/help/feedback', {method: 'POST', body: {page_id: id, helpful: yes, note: note || '', name: operator()}}); }
  catch (e) { toast(e.message, true); return; }
  HELP_ASKED[id] = yes ? 'yes' : 'no';
  box.innerHTML = `<span>Thanks. ${yes ? '' : 'Your note went to the Encoding Leads.'}</span>`;
}
async function helpFeedbackPage(el) {
  el.innerHTML = '<h2 class="hp-title">Page feedback</h2><div class="empty">Loading…</div>';
  let d; try { d = await api('/api/help/feedback'); } catch (e) { el.innerHTML = `<div class="empty">${esc(e.message)}</div>`; return; }
  const title = id => HELP_BY_ID[id] ? `<a class="xref" href="#help/${esc(id)}">${esc((HELP_BY_ID[id].num ? HELP_BY_ID[id].num + ' ' : '') + helpPageLabel(HELP_BY_ID[id]))}</a>` : esc(id);
  el.innerHTML = `<h2 class="hp-title">Page feedback</h2>
    <p class="hp-lede">What operators answered to "Did this page help?". Pages with the most "No" answers come first. Fix the page or add a team note, then press <b>Mark read</b>.</p>
    ${d.pages.length ? `<div class="md-table"><table class="fb-table"><thead><tr><th>Page</th><th>Yes</th><th>No</th><th>Notes</th><th></th></tr></thead><tbody>
      ${d.pages.map(p => `<tr><td>${title(p.page_id)}</td><td class="num">${p.yes}</td><td class="num">${p.no}</td>
        <td>${p.notes.map(n => `<div class="fb-note">${esc(n.note)} <small>${esc(n.name || 'someone')}, ${esc(day(n.at))}</small></div>`).join('') || '<span class="sub">—</span>'}</td>
        <td><button class="btn sm" onclick="helpFeedbackDone('${esc(p.page_id)}')">Mark read</button></td></tr>`).join('')}
      </tbody></table></div>` : '<p class="hp-lede">Nothing new. Answers show here as operators use Help.</p>'}`;
}
async function helpFeedbackDone(pageId) {
  const who = operator() || await askName('Who read this feedback?'); if (!who) return;
  try { await api('/api/help/feedback/done', {method: 'POST', body: {page_id: pageId, name: who}}); } catch (e) { toast(e.message, true); return; }
  helpOpen('feedback');
}
async function helpRemovedPage(el) {
  el.innerHTML = '<h2 class="hp-title">Removed tips</h2><div class="empty">Loading…</div>';
  let d; try { d = await api('/api/help/tips/removed'); } catch (e) { el.innerHTML = `<div class="empty">${esc(e.message)}</div>`; return; }
  el.innerHTML = `<nav class="hp-crumb"><a href="#help/">Help</a> › <a href="#help/team/overview">Team tips</a></nav><h2 class="hp-title">Removed tips</h2>
    ${d.tips.length ? d.tips.map(t => `<div class="hp-note"><div class="hp-note-h"><b>${esc(t.title)}</b><span>removed by ${esc(t.removed_by || '')} ${esc(day(t.removed_at))}</span>
      <button class="btn sm" onclick="tipPutBack(${+t.id})">Put back</button></div></div>`).join('') : '<p class="hp-lede">No removed tips.</p>'}`;
}
async function tipWho(what) { return askName(what, 'Shown on the tip so others know who to ask.'); }
let TIP_EDIT = null;
function tipPageOptions(sel) {
  let h = `<option value="">Team tips only</option>`;
  for (const a of HELP.areas) {
    if (a.kind === 'team' || a.id === 'news') continue;
    h += `<optgroup label="${esc(a.num ? a.num + '. ' + a.short : a.title)}">` + a.pages.map(p =>
      `<option value="${esc(p.id)}" ${p.id === sel ? 'selected' : ''}>${esc((p.num && p.num !== a.num ? p.num + ' ' : '') + (p.num === a.num && a.kind === 'wi' ? 'Overview' : helpPageLabel(p)))}</option>`).join('') + '</optgroup>';
  }
  return h;
}
function tipOpen(id, pageId) {
  const t = id ? (HELP.tips || []).find(x => x.id === id) : null;
  TIP_EDIT = t ? t.id : null;
  $('#tip-title').textContent = t ? 'Change team tip' : pageId ? 'Add a team note or photo' : 'New team tip';
  $('#tip-t').value = t ? t.title : '';
  $('#tip-b').value = t ? t.body : '';
  $('#tip-page').innerHTML = tipPageOptions(t ? t.page_id : (pageId || ''));
  $('#tip-msg').textContent = 'Photos up to 5 MB. They go where the cursor is.';
  tipPreview(); openOv('ov-tip'); setTimeout(() => $('#tip-t').focus(), 30);
}
function tipPreview() { $('#tip-preview').innerHTML = mdToHtml($('#tip-b').value, helpRef) || '<p class="sub">Nothing yet.</p>'; }
$('#tip-b').addEventListener('input', debounce(tipPreview, 150));
$('#tip-photo').addEventListener('change', async e => {
  const f = e.target.files[0]; e.target.value = ''; if (!f) return;
  const who = operator() || await tipWho('Who is adding this photo?'); if (!who) return;
  const fd = new FormData(); fd.append('file', f); fd.append('name', who);
  $('#tip-msg').textContent = 'Uploading…';
  try {
    const r = await fetch('/api/help/photos', {method: 'POST', body: fd}), d = await r.json();
    if (!r.ok) throw new Error(d.error || 'Upload failed');
    const ta = $('#tip-b'), at = ta.selectionStart ?? ta.value.length, alt = f.name.replace(/\.[^.]+$/, '').replace(/[\[\]]/g, '');
    const ins = (at && ta.value[at - 1] !== '\n' ? '\n\n' : '') + `![${alt}](upload/${+d.id})` + '\n\n';
    ta.value = ta.value.slice(0, at) + ins + ta.value.slice(at); tipPreview();
    $('#tip-msg').textContent = 'Photo added.';
  } catch (err) { $('#tip-msg').textContent = err.message; }
});
async function tipSave(btn) {
  const body = {title: $('#tip-t').value, body: $('#tip-b').value, page_id: $('#tip-page').value};
  if (!body.title.trim()) { $('#tip-msg').textContent = 'Give the tip a title.'; return; }
  if (!body.body.trim()) { $('#tip-msg').textContent = 'Write something in the tip.'; return; }
  body.name = await tipWho('Who is writing this tip?'); if (!body.name) return;
  btn.disabled = true;
  try {
    const r = await api(TIP_EDIT ? `/api/help/tips/${TIP_EDIT}` : '/api/help/tips', {method: 'POST', body});
    closeOv('ov-tip'); toast('Tip saved');
    await helpReload(body.page_id && !TIP_EDIT ? body.page_id : 'team/' + (TIP_EDIT || r.id));
  } catch (e) { $('#tip-msg').textContent = e.message; } finally { btn.disabled = false; }
}
async function tipHistory(id) {
  const box = $('#tip-hist'); if (!box) return;
  let d; try { d = await api(`/api/help/tips/${id}/history`); } catch (e) { toast(e.message, true); return; }
  box.innerHTML = d.versions.length ? `<h3 class="hp-h3">Earlier versions</h3>` + d.versions.map(v => `<details class="hp-ver"><summary>${esc(v.action === 'remove' ? 'Before it was removed' : 'Before a change')} by ${esc(v.changed_by || '')}, ${esc(v.changed_at || '')}</summary>
      <div class="hp-note"><b>${esc(v.title)}</b><div class="md">${mdToHtml(v.body, helpRef)}</div><button class="btn sm" onclick="tipRestore(${+id}, ${+v.id})">Use this version</button></div></details>`).join('')
    : '<p class="sub">No earlier versions: this tip hasn\'t been changed.</p>';
}
async function tipRestore(id, hid) {
  const who = await tipWho('Who is putting this version back?'); if (!who) return;
  try { await api(`/api/help/tips/${id}/restore`, {method: 'POST', body: {history_id: hid, name: who}}); } catch (e) { toast(e.message, true); return; }
  toast('Earlier version is back'); helpReload('team/' + id);
}
async function tipRemove(id) {
  const who = await tipWho('Who is removing this tip?'); if (!who) return;
  try { await api(`/api/help/tips/${id}/remove`, {method: 'POST', body: {name: who}}); } catch (e) { toast(e.message, true); return; }
  toast('Tip removed. It can be put back from Removed tips.'); helpReload('team/overview');
}
async function tipPutBack(id) {
  const who = await tipWho('Who is putting this tip back?'); if (!who) return;
  try { await api(`/api/help/tips/${id}/put-back`, {method: 'POST', body: {name: who}}); } catch (e) { toast(e.message, true); return; }
  toast('Tip is back'); helpReload('team/' + id);
}

/* ───────────────────────── live refresh ───────────────────────── */
document.addEventListener('visibilitychange', () => { if (!document.hidden) poll(); });
async function poll() {
  if (document.hidden) return;                  // a tab in the background doesn't ask; it checks as soon as it is shown again
  try {
    const {stamp, serials, backup} = await api('/api/stamp');
    showSerialStatus(serials); showBackupStatus(backup);
    if (STAMP && stamp !== STAMP && !document.querySelector('.ov.on')) {
      refreshList();
      const a = document.activeElement, busy = (a && a.closest && a.closest('#job-pane') && a.matches('input,textarea,select')) || ($('#jm-more') && $('#jm-more').open);
      if (CURRENT && jobOpen() && !busy) openJob(CURRENT.job.id, true);
    }
    STAMP = stamp;
    if ($('#conn').textContent === 'Server not responding') loadMeta();
  } catch (_) { const c = $('#conn'); c.textContent = 'Server not responding'; c.className = 'conn bad'; }
}

(async function start() {
  helpFromHash();
  try { await loadMeta(); await loadJobs(); loadFeed(); loadPriority(); } catch (e) { toast('Could not reach the server: ' + e.message, true); }
  setInterval(poll, 15000); poll();
})();
