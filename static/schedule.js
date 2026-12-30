/* Match schedule: a schedule saved from Radius next to the jobs here. The server reads the table and compares
   (jobmanager/schedule_match.py); this draws it. Nothing here makes a job: New job and Add data open filled in, and a
   person presses the button in them. The file is only kept while the page is open. */

/* schedule-logic:start (tests/schedule_test.js runs this block) */
const SCHED_FIELDS = [['ticket', 'Job ticket'], ['quantity', 'Quantity'], ['due_date', 'Due date'], ['customer', 'Customer'], ['title', 'Item / description'],
  ['po_number', 'PO #'], ['part_number', 'Item code'], ['label_size', 'Label size'], ['upc', 'UPC']];
/* The lines under the headings: the ones to compare as {field: text}, and the tickets on lines left out by "Only lines where". */
function schedLines(table, header, columns, only) {
  const rows = [], others = [], want = only && only.column >= 0 && only.column !== null ? String(only.text || '').trim().toLowerCase() : '';
  table.slice(header + 1).forEach(cells => {
    if (want && !String(cells[only.column] || '').toLowerCase().includes(want)) { const t = cells[columns.ticket]; if (t) others.push(t); return; }
    const r = {}; Object.entries(columns).forEach(([f, i]) => { if (cells[i]) r[f] = cells[i]; });
    rows.push(r);
  });
  return {rows, others};
}
/* A column's name in the lists: its heading, or its letter when the heading is blank. */
function schedHeading(table, header, i) { return table[header][i] || 'Column ' + (i > 25 ? String.fromCharCode(64 + Math.floor(i / 26)) : '') + String.fromCharCode(65 + i % 26); }
/* Two fields read from one column is always a slip. */
function schedProblem(columns, only) {
  if (columns.ticket === undefined) return 'Pick the column with the job ticket';
  const used = {};
  for (const [f, name] of SCHED_FIELDS) {
    const c = columns[f]; if (c === undefined) continue;
    if (used[c]) return `${used[c]} and ${name} use the same column`;
    used[c] = name;
  }
  if (only && only.column !== null && !String(only.text || '').trim()) return 'Type what the lines to keep say, or pick "All lines"';
  return '';
}
const SCHED_TABS = [['fix', 'To look at', t => t.kinds.length > 0], ['missing', 'No job yet'], ['quantity', 'Quantity'], ['due', 'Due date'], ['check', 'Check by hand'],
  ['match', 'Match', t => !t.kinds.length]];
function schedIn(t, tab) { const f = SCHED_TABS.find(x => x[0] === tab)[2]; return f ? f(t) : t.kinds.includes(tab); }
/* What New job is filled in with. A customer already known here keeps the spelling it has here; Excel drops a UPC's first 0. */
function schedNewJob(t, customers, upcBad) {
  const known = customers.find(c => c.trim().toLowerCase() === t.customer.toLowerCase());
  const upc = /^\d{11}$/.test(t.upc) && !upcBad('0' + t.upc) ? '0' + t.upc : t.upc;
  return {ticket: t.ticket, due: t.due_date || '', customer: known || t.customer, title: t.title, po: t.po_number, part: t.part_number, size: t.label_size,
    upc, qty: t.quantity ? String(t.quantity) : ''};
}
/* How many labels are missing from the job, or 0 when it has as many or more. */
function schedShort(t) { return t.job && t.quantity ? Math.max(0, t.quantity - (t.job.quantity || 0) - t.job.added) : 0; }
/* schedule-logic:end */

let SCHED = null, SCHED_STEP = 'file', SCHED_REQ = 0;   // SCHED: {name, at, table, header, columns, only, result, tab}
const scDate = iso => { const [y, m, d] = iso.split('-'); return `${+m}/${+d}/${y}`; };

function schedStep(step) { SCHED_STEP = step; schedDraw(); }
function schedShow() { schedDraw(); if (SCHED_STEP === 'result') schedCompare(); }
function schedDraw() {
  if (!SCHED) SCHED_STEP = 'file';
  $('#sc-err').hidden = true;
  $('#sc-name').textContent = SCHED ? `${SCHED.name}, opened ${SCHED.at}` : '';
  $('#sc-cols').hidden = SCHED_STEP !== 'result'; $('#sc-new').hidden = SCHED_STEP === 'file';
  $('#sc-body').innerHTML = {file: schedFileHtml, columns: schedColumnsHtml, result: schedResultHtml}[SCHED_STEP]();
}

/* ── the file ── */
function schedFileHtml() {
  return `<div class="panel"><h2>Compare the Radius schedule with the jobs here</h2>
    <p>See which tickets have no job yet, which quantities differ and which due dates moved. Nothing changes until you press a button.</p>
    <div class="sc-drop" id="sc-drop"><b>Drop the schedule from Radius here</b><span class="sub">.xlsx or .csv</span>
      <button class="btn primary" onclick="$('#sc-file').click()">Choose a file…</button></div>
    <label class="f sc-paste">Or copy the rows, with their headings, and paste them here<textarea class="i" id="sc-text" rows="3" spellcheck="false"></textarea></label>
    ${SCHED ? `<div class="sc-go" style="margin-top:12px"><button class="btn" onclick="schedStep('${SCHED.result ? 'result' : 'columns'}')">Back to ${esc(SCHED.name)}</button></div>` : ''}</div>`;
}
function schedError(msg) { const e = $('#sc-err'); e.textContent = msg; e.hidden = false; }
async function schedRead(name, opts) {
  const req = ++SCHED_REQ; $('#sc-err').hidden = true; $('#sc-body').setAttribute('aria-busy', 'true');
  try {
    const d = await api('/api/schedule/read', {method: 'POST', ...opts});
    if (req !== SCHED_REQ) return;
    SCHED = {name, at: new Date().toLocaleTimeString([], {hour: 'numeric', minute: '2-digit'}), table: d.table, header: d.header, columns: d.columns, only: d.only, result: null, tab: 'fix'};
    if (d.known) await schedCompare(); else schedStep('columns');
  } catch (e) { if (req === SCHED_REQ) schedError(e.message); }
  finally { $('#sc-body').removeAttribute('aria-busy'); }
}
function schedFile(f) { if (!f) return; const fd = new FormData(); fd.append('file', f); schedRead(f.name, {body: fd}); }
$('#sc-file').addEventListener('change', e => { schedFile(e.target.files[0]); e.target.value = ''; });
/* The whole screen takes the file, so one that misses the box doesn't replace the page. */
['dragover', 'drop', 'dragleave'].forEach(ev => $('#v-schedule').addEventListener(ev, e => {
  const box = $('#sc-drop'); if (box) box.classList.toggle('over', ev === 'dragover');
  if (ev === 'dragleave') return;
  e.preventDefault(); if (ev === 'drop') schedFile(e.dataTransfer.files[0]);
}));
$('#v-schedule').addEventListener('paste', e => {
  if (SCHED_STEP !== 'file') return;
  const f = e.clipboardData.files[0], text = e.clipboardData.getData('text/plain');
  if (text.trim()) { e.preventDefault(); schedRead('Pasted rows', {body: {text}}); } else if (f) { e.preventDefault(); schedFile(f); }
});

/* ── which column is which ── */
function schedColumnsHtml() {
  const s = SCHED, cols = s.table[s.header].map((_, i) => i), name = i => esc(schedHeading(s.table, s.header, i));
  const opts = (at, none) => `<option value="">${none}</option>` + cols.map(i => `<option value="${i}" ${i === at ? 'selected' : ''}>${name(i)}</option>`).join('');
  const heads = s.table.slice(0, 30).map((r, i) => `<option value="${i}" ${i === s.header ? 'selected' : ''}>Row ${i + 1}: ${esc(r.filter(Boolean).slice(0, 4).join(', ').slice(0, 60))}</option>`).join('');
  const used = Object.values(s.columns), only = s.only || {column: null, text: ''}, cls = i => used.includes(i) ? ' class="used"' : '';
  return `<div class="panel"><h2>Which column is which?</h2>
    <p>The app guessed from the headings, so check each one. It remembers your answer for everyone, for the next file with these headings.</p>
    <div class="sc-fields"><label class="f">Headings are in<select class="i" onchange="schedHeader(+this.value)">${heads}</select></label>
      ${SCHED_FIELDS.map(([f, label]) => `<label class="f">${label}${f === 'ticket' ? ' (required)' : ''}<select class="i" data-f="${f}" onchange="schedPick('${f}', this.value)">${opts(s.columns[f], 'Not in the file')}</select></label>`).join('')}</div>
    <div class="sc-only"><label>Only lines where <select class="i" id="sc-only-col" onchange="schedOnly()">${opts(only.column, 'All lines')}</select></label>
      <label ${only.column === null ? 'hidden' : ''}>contains <input class="i" id="sc-only-text" list="sc-only-list" value="${esc(only.text)}" oninput="schedOnly(true)" autocomplete="off"></label>
      <datalist id="sc-only-list">${only.column === null ? '' : [...new Set(s.table.slice(s.header + 1).map(r => r[only.column]).filter(Boolean))].slice(0, 50).map(v => `<option value="${esc(v)}">`).join('')}</datalist>
      <span class="sub">For a schedule that lists other departments too</span></div>
    <div class="sc-prev" tabindex="0" role="region" aria-label="First lines of the file"><table><thead><tr>${cols.map(i => `<th${cls(i)}>${name(i)}</th>`).join('')}</tr></thead>
      <tbody>${s.table.slice(s.header + 1, s.header + 7).map(r => `<tr>${cols.map(i => `<td${cls(i)}>${esc(r[i])}</td>`).join('')}</tr>`).join('')}</tbody></table></div>
    <div class="sc-go"><button class="btn primary" onclick="schedGo()">Compare</button><span class="msg" id="sc-msg" role="status"></span></div></div>`;
}
/* Redraw and put the focus back on the list that was just used. */
function schedRedraw(sel) { schedDraw(); const el = $(sel); if (el) el.focus(); }
function schedHeader(i) { SCHED.header = i; schedRedraw('.sc-fields select'); }
function schedPick(f, v) { if (v === '') delete SCHED.columns[f]; else SCHED.columns[f] = +v; schedRedraw(`.sc-fields [data-f=${f}]`); }
function schedOnly(typing) {
  const c = $('#sc-only-col').value, was = SCHED.only && SCHED.only.column;
  SCHED.only = c === '' ? null : {column: +c, text: was === +c ? $('#sc-only-text').value : ''};
  if (!typing) schedRedraw(c === '' ? '#sc-only-col' : '#sc-only-text');
}
function schedGo() {
  const p = schedProblem(SCHED.columns, SCHED.only); if (p) return $('#sc-msg').textContent = p;
  const head = i => SCHED.table[SCHED.header][i];
  schedCompare({names: Object.fromEntries(Object.entries(SCHED.columns).map(([f, i]) => [f, head(i)])), only: SCHED.only && {heading: head(SCHED.only.column), text: SCHED.only.text}});
}

/* ── the result ── */
async function schedCompare(remember) {
  const s = SCHED; if (!s || (SCHED_STEP === 'columns' && !remember) || (SCHED_STEP === 'file' && s.result)) return;
  const req = ++SCHED_REQ, {rows, others} = schedLines(s.table, s.header, s.columns, s.only);
  try {
    const d = await api('/api/schedule/compare', {method: 'POST', body: {rows, others, given: Object.keys(s.columns), remember}});
    if (req !== SCHED_REQ || s !== SCHED) return;
    s.result = d; s.left = others.length;
    const at = document.activeElement, row = at && at.closest('#sc-body tr[data-ticket]'), box = $('#sc-body');
    schedStep('result');
    const again = row && [...box.querySelectorAll('tr[data-ticket]')].find(r => r.dataset.ticket === row.dataset.ticket);
    if (again) again.querySelector('.btn')?.focus({preventScroll: true});       // a refresh keeps the place in the list
  } catch (e) { if (req === SCHED_REQ) schedError(e.message); }
}
function schedTab(tab) { SCHED.tab = tab; schedRedraw(`.sc-tabs [data-t=${tab}]`); }
function schedResultHtml() {
  const s = SCHED, all = s.result.tickets, n = tab => tab === 'absent' ? s.result.absent.length : all.filter(t => schedIn(t, tab)).length;
  const tabs = [...SCHED_TABS.map(t => [t[0], t[1]]), ['absent', 'Not in the file']].filter(([k]) => ['fix', 'match'].includes(k) || n(k) || k === s.tab);
  const list = all.map((t, i) => [t, i]).filter(([t]) => s.tab !== 'absent' && schedIn(t, s.tab));
  const notes = [s.left ? `${fmt(s.left)} ${s.left === 1 ? 'line' : 'lines'} left out by "Only lines where".` : '',
    s.result.skipped ? `${fmt(s.result.skipped)} ${s.result.skipped === 1 ? 'line has' : 'lines have'} no ticket number and ${s.result.skipped === 1 ? 'was' : 'were'} skipped.` : ''].filter(Boolean).join(' ');
  const none = !all.length ? 'No tickets were found. Press Change columns and check the ticket column.' : s.tab === 'fix' ? `Everything agrees: ${fmt(all.length)} ${all.length === 1 ? 'ticket' : 'tickets'} checked.` : 'Nothing here.';
  const body = s.tab === 'absent' ? s.result.absent.map(schedAbsentRow).join('') : list.map(([t, i]) => schedRow(t, i)).join('');
  return `<div class="seg sm sc-tabs" role="group" aria-label="Show">${tabs.map(([k, name]) => `<button data-t="${k}" class="${k === s.tab ? 'on' : ''}" aria-pressed="${k === s.tab}" onclick="schedTab('${k}')">${name} ${fmt(n(k))}</button>`).join('')}</div>
    ${s.tab === 'absent' ? '<p class="sc-foot">Open jobs here whose ticket is not in this file. They may be finished in Radius, cancelled, or outside the dates of the file.</p>' : ''}
    <div class="tablewrap">${body ? `<table class="sc-list"><thead><tr><th>Ticket</th><th>Customer and item</th><th>What the file says</th><th></th></tr></thead><tbody>${body}</tbody></table>` : `<div class="empty">${none}</div>`}</div>
    ${notes ? `<p class="sc-foot">${notes}</p>` : ''}`;
}
const scTag = (k, text) => `<span class="sc-tag sc-${k}">${text}</span>`;
function schedRow(t, i) {
  const j = t.job, what = [], acts = [], due = t.due_date ? scDate(t.due_date) : '';
  if (t.kinds.includes('missing')) {
    what.push(scTag('missing', 'No job yet') + esc([t.quantity && fmt(t.quantity) + ' labels', due && 'due ' + due].filter(Boolean).join(', ')));
    acts.push(`<button class="btn sm primary" onclick="schedMake(${i})">New job</button>`);
  }
  if (t.kinds.includes('quantity')) {
    const short = schedShort(t);
    what.push(scTag('quantity', 'Quantity') + `<b>${fmt(t.quantity)}</b> in the file, ${j.quantity ? fmt(j.quantity) : 'none'} here${j.added ? ` plus ${fmt(j.added)} added` : ''}`);
    if (short && j.quantity && j.can_add) acts.push(`<button class="btn sm" onclick="schedAdd(${i})">Add ${fmt(short)} labels</button>`);
  }
  if (t.kinds.includes('due')) {
    what.push(scTag('due', 'Due date') + `<b>${due}</b> in the file, ${j.due_iso ? scDate(j.due_iso) : esc(j.due_date) || 'none'} here`);
    acts.push(`<button class="btn sm" onclick="schedDue(${i}, this)">Use ${due}</button>`);
  }
  if (t.kinds.includes('check')) what.push(scTag('check', 'Check by hand'));
  if (!t.kinds.length) what.push(scTag('ok', 'Match'));
  if (j) acts.push(`<button class="btn sm" onclick="openJob(${j.id})">Open job</button>`);
  return `<tr data-ticket="${esc(t.ticket)}"><td>${esc(t.ticket)}</td><td>${esc(j ? j.customer : t.customer) || '—'}<small>${esc(j ? j.title : t.title)}${j ? ` · ${esc(j.job_number)}, ${esc(j.archived ? 'archived' : j.status.toLowerCase())}` : ''}</small></td>
    <td>${what.map(w => `<div class="sc-w">${w}</div>`).join('')}${t.notes.map(n => `<small>${esc(n)}</small>`).join('')}</td><td class="sc-acts">${acts.join('')}</td></tr>`;
}
function schedAbsentRow(j) {
  return `<tr><td>${esc(j.job_ticket)}</td><td>${esc(j.customer)}<small>${esc(j.title)} · ${esc(j.job_number)}, ${esc(j.status.toLowerCase())}</small></td>
    <td>${j.quantity ? fmt(j.quantity) + ' labels' : ''}${j.due_date ? `${j.quantity ? ', ' : ''}due ${esc(j.due_date)}` : ''}</td><td class="sc-acts"><button class="btn sm" onclick="openJob(${j.id})">Open job</button></td></tr>`;
}
/* New job, filled in as if it was typed, so its own checks run. A person still has to choose the serials and press Create job. */
function schedMake(i) {
  const v = schedNewJob(SCHED.result.tickets[i], META.customers, upcProblem);
  openNewJob();
  Object.entries(v).forEach(([k, val]) => { if (val) { N(k).value = val; ['input', 'change'].forEach(ev => N(k).dispatchEvent(new Event(ev, {bubbles: true}))); } });
}
/* Add data on the job, with the missing number filled in. It shows the serials first and takes them only when confirmed there. */
async function schedAdd(i) {
  const t = SCHED.result.tickets[i];
  await openJob(t.job.id);
  if (!CURRENT || CURRENT.job.id !== t.job.id) return;
  openAddData(); $('#ad-qty').value = fmt(schedShort(t)); $('#ad-reason').value = 'Radius schedule says ' + fmt(t.quantity);
  $('#ad-qty').dispatchEvent(new Event('input'));
}
async function schedDue(i, btn) {
  const t = SCHED.result.tickets[i]; btn.disabled = true;
  try { await api('/api/jobs/' + t.job.id, {method: 'PATCH', body: {due_date: t.due_date}}); toast(`Ticket ${t.ticket} is now due ${scDate(t.due_date)}`); schedCompare(); }
  catch (e) { toast(e.message, true); btn.disabled = false; }
}
