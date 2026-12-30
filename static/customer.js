/* One page per customer: open and past jobs, proofs, templates and data sheet. Uses the helpers of templates/index.html. */
/* customer-logic:start (tests/customer_page_test.js runs this block) */
/* What needs doing about a proof comes first; within each, the order stays (last changed first). */
function custProofOrder(proofs) {
  const rank = p => p.renewal && p.renewal.status === 'required' ? 0 : p.pending_n ? 1 : p.renewal && p.renewal.status !== 'current' ? 2 : 3;
  return proofs.map((p, i) => [rank(p), i, p]).sort((a, b) => a[0] - b[0] || a[1] - b[1]).map(x => x[2]);
}
/* The small line under each number at the top: [text, bad]. */
function custTiles(d, late) {
  const n = (list, test) => list.filter(test).length, renew = n(d.proofs, p => p.renewal && ['required', 'soon'].includes(p.renewal.status)),
    waiting = n(d.proofs, p => p.pending_n), older = n(d.templates, t => t.older), held = n(d.open, j => j.status === 'On Hold');
  return {
    open: [[late && `${late} late`, held && `${held} on hold`].filter(Boolean).join(', '), late > 0],
    past: [d.last ? 'last one ' + d.last.slice(0, 10) : '', false],
    proofs: [[renew && `${renew} to renew`, waiting && `${waiting} not approved yet`].filter(Boolean).join(', '), renew > 0],
    templates: [older ? `${older} older version${older === 1 ? '' : 's'}` : '', false]};
}
/* customer-logic:end */
const CP = {name: '', from: 'jobs', past: 10, all: {}, data: null, drawn: '', req: 0}, CP_FEW = 8;
VIEW_TITLES.customer = 'Customer';

/* A customer's name that opens their page. Inside a row it must not also open the row. */
function openCustomer(name) {
  if (!name) return;
  const on = document.querySelector('.view.on'), from = on ? on.id.slice(2) : 'jobs';
  if (from !== 'customer') CP.from = from;
  Object.assign(CP, {name, past: 10, all: {}, data: null, drawn: ''}); CP.req++;
  loadErr('cp-err'); $('#cp-also').textContent = '';
  $('#cp-name').textContent = name; $('#cp-back').textContent = '‹ ' + (VIEW_TITLES[CP.from] || 'Back');
  $('#cp-body').innerHTML = '<div class="empty">Loading…</div>';
  showView('customer'); window.scrollTo(0, 0);
  $('#cp-back').focus({preventScroll: true});
}
function customerBack() { showView(CP.from); }

async function loadCustomer() {
  if (!CP.name) return;
  const req = ++CP.req;
  let d; try { d = await api('/api/customer?' + new URLSearchParams({name: CP.name, past: CP.past})); }
  catch (e) {
    if (req !== CP.req) return;
    loadErr('cp-err', 'this customer', e, loadCustomer);
    if (!CP.data) $('#cp-body').innerHTML = '<div class="empty">This customer could not be loaded.</div>';
    return;
  }
  if (req !== CP.req) return;                      // another customer was opened, or a newer refresh is on its way
  loadErr('cp-err'); CP.data = d; drawCustomer();
}

const cpSec = (title, n, body, more = '') => `<section class="cp-sec"><h2>${title}${n === null ? '' : ` <span class="n">${fmt(n)}</span>`}</h2><div class="tablewrap">${body}</div>${more}</section>`;
const cpMore = (label, go) => `<button type="button" class="btn sm cp-more" onclick="${go}">${label}</button>`;
function cpPart(key, list) {                       // the first few, with a button for the rest
  const shown = CP.all[key] ? list : list.slice(0, CP_FEW);
  return [shown, shown.length < list.length ? cpMore(`Show all ${fmt(list.length)}`, `customerAll('${key}')`) : ''];
}
function customerAll(key) { CP.all[key] = true; drawCustomer(); }
function customerPast() { CP.past += 50; loadCustomer(); }

function cpJobs(jobs, past) {
  const today = localIso();
  return `<table class="jobs d-compact"><thead><tr><th>Ticket</th><th>Item</th><th class="num">Qty</th>${past ? '<th>Finished</th>' : '<th>Due</th><th>Rolls</th>'}<th>Status</th></tr></thead><tbody>${jobs.map(j => `
    <tr data-id="${j.id}" class="${CURRENT && CURRENT.job.id === j.id ? 'sel' : ''}" tabindex="0" onclick="openJob(${j.id})" onkeydown="if(event.key==='Enter')openJob(${j.id})">
      <td><div class="tk nw">${esc(j.job_ticket || j.job_number)}</div></td>
      <td><div class="item">${esc(j.title)}</div><div class="sub">${esc([j.label_size, j.upc].filter(Boolean).join(' · '))}</div></td>
      <td class="num data">${fmt(j.quantity)}</td>
      ${past ? `<td class="nw">${day(j.completed_at || j.archived_at || j.updated_at)}</td>` : `<td class="nw">${dueHtml(j, today)}</td><td class="nw">${j.roll_total ? `${fmt(j.roll_done)} of ${fmt(j.roll_total)}` : '—'}</td>`}
      <td><span class="pill ${stc(j.status)}">${esc(j.status)}</span>${j.hold && !past ? `<div class="hold-why">${esc(holdText(j.hold))}</div>` : ''}</td></tr>`).join('')}</tbody></table>`;
}
function cpProofs(proofs) {
  const today = localIso();
  return `<table class="jobs d-compact"><thead><tr><th>Item</th><th>Size</th><th>State</th></tr></thead><tbody>${proofs.map(p => { const renew = renewalText(p.renewal, today); return `
    <tr tabindex="0" onclick="openProof(${p.id})" onkeydown="if(event.key==='Enter')openProof(${p.id})">
      <td><div class="item">${esc(p.description || p.item || '')}</div><div class="sub">${esc([p.description && p.description !== p.item && p.item, p.filed_under && 'Filed under ' + p.filed_under].filter(Boolean).join(' · '))}</div></td>
      <td class="nw">${esc(p.label_size || '')}</td>
      <td><span class="pill ${PR_PILL[proofStateClass(p)]}">${esc(proofStateText(p))}</span>${renew ? `<span class="renew ${renewalTone(p.renewal)}">${esc(renew)}</span>` : ''}</td></tr>`; }).join('')}</tbody></table>`;
}
function cpTemplates(list) {
  return list.map(t => `<button type="button" class="cp-tpl" data-name="${esc(t.name)}" onclick="customerTemplate(${t.id}, this.dataset.name)">
    <span class="thumb">${t.has_thumb ? `<img src="${thumbUrl(t.id)}" alt="" loading="lazy">` : 'none'}</span>
    <span><b>${esc(t.name)}${t.older ? ' <span class="tl-old">Older version</span>' : ''}</b><span class="sub">${[t.modified ? 'Changed ' + esc(day(t.modified)) : '',
      t.their_jobs ? `used on ${fmt(t.their_jobs)} job${t.their_jobs === 1 ? '' : 's'}` : ''].filter(Boolean).join(' · ')}</span></span></button>`).join('');
}
function cpSheets(sheets) {
  return sheets.map(s => s.broken ? `<div class="cp-sheet"><p>The data sheet for ${esc(s.label)} can't be read, so New job doesn't offer it.</p></div>` : `<div class="cp-sheet">
    <p><b>${esc(s.label)}</b>${s.retired ? ' <span class="sub">Retired</span>' : ''}</p>
    ${s.columns.length ? `<table class="sertable"><thead><tr><th>Column</th><th>Next label</th><th></th></tr></thead><tbody>${s.columns.map(c => `<tr><td>${esc(c.header)}</td><td class="data">${esc(c.value)}</td><td class="sub">${c.kind === 'fixed' ? 'Same on every label' : 'Counts up'}</td></tr>`).join('')}</tbody></table>`
      : s.retired ? '<p class="sub">It gives out no more numbers.</p>' : '<p class="sub">The EPCs are random, so there is no next number.</p>'}
    ${s.custom ? '<button type="button" class="btn sm cp-more" onclick="customerSheet()">Open in Tools</button>' : ''}</div>`).join('');
}
function drawCustomer() {
  const d = CP.data, today = localIso(), late = d.open.filter(j => jsIsLate(j, today)).length, tiles = custTiles(d, late);
  const tile = (label, n, k) => `<div class="tile"><dt>${label}</dt><dd>${fmt(n)}<small class="${tiles[k][1] ? 'bad' : ''}">${esc(tiles[k][0])}</small></dd></div>`;
  const none = text => `<div class="cp-none">${text}</div>`;
  const [proofs, moreProofs] = cpPart('proofs', custProofOrder(d.proofs)), [tpls, moreTpls] = cpPart('templates', d.templates), left = d.past_total - d.past.length;
  $('#cp-name').textContent = d.name;
  $('#cp-also').textContent = d.also.length ? 'Also typed as ' + d.also.join(', ') : '';
  const html = `<dl class="cp-tiles">${tile('Open jobs', d.open.length, 'open')}${tile('Past jobs', d.past_total, 'past')}${tile('Proofs', d.proofs.length, 'proofs')}${tile('Templates', d.templates.length, 'templates')}</dl>
    <div class="cp-grid"><div>
      ${cpSec('Open jobs', d.open.length, d.open.length ? cpJobs([...d.open].sort(custJobOrder), false) : none('No open jobs.'))}
      ${cpSec('Past jobs', d.past_total, d.past.length ? cpJobs(d.past, true) : none('No finished or archived jobs yet.'), left > 0 ? cpMore(`Show ${fmt(Math.min(50, left))} more`, 'customerPast()') : '')}
    </div><div>
      ${cpSec('Proofs', d.proofs.length, d.proofs.length ? cpProofs(proofs) : none('No proofs for this customer.'), moreProofs)}
      ${cpSec('Templates', d.templates.length, d.templates.length ? cpTemplates(tpls) : none("No templates start with this customer's name, and none were used on their jobs."), moreTpls)}
      ${cpSec('Data sheet', null, d.sheets.length ? cpSheets(d.sheets) : none('None. Only customers whose labels carry their own numbers need one.'))}
    </div></div>`;
  if (html === CP.drawn) return;                   // nothing changed: keep the focus and the open row
  CP.drawn = html; $('#cp-body').innerHTML = html;
}
/* Soonest due first, then the ones with no date. */
const custJobOrder = (a, b) => (dueIso(a.due_date || '') || '9').localeCompare(dueIso(b.due_date || '') || '9') || a.id - b.id;

async function customerTemplate(id, name) {
  TL.customer = TL.folder = null; TL.page = 1; $('#q-templates').value = name;
  showView('templates'); await tlSelect(id);
}
function customerSheet() { showView('tools'); setToolsSection('sheets'); }
