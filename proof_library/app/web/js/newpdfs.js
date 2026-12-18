// New PDFs: the host watches the customer folders; an administrator reviews each new PDF
// (step 1: check the details) and confirms publication (step 2: approval date + tick).
import { $, el, api, msg, field, nextId, pager, put } from './core.js';

const panel = () => $('#panel-new');
const view = { q: '', page: 1, notice: null, revision: null, mode: 'queue' };

export async function show() {
  view.mode = 'queue';
  const p = panel();
  let d;
  try { d = await api('/manage/api/queue?' + new URLSearchParams({ q: view.q, page: view.page })); }
  catch (err) { if (err.status !== 401) put(p, msg('err', err.message)); return; }
  view.revision = d.revision;
  const stat = (t, n) => el('div', { class: 'stat' }, el('span', { text: t }), el('strong', { text: n.toLocaleString() }));
  const search = el('input', { id: nextId('qs'), value: view.q, maxlength: '200', placeholder: 'Customer, file name or Proof ID' });
  const filter = el('form', { class: 'toolbar' }, el('div', { class: 'grow' }, field('Filter pending proofs', search)),
    el('div', { class: 'row-actions' }, el('button', { text: 'Filter' }), el('button', { type: 'button', text: 'Clear', onclick: () => { view.q = ''; view.page = 1; show(); } })));
  filter.addEventListener('submit', e => { e.preventDefault(); view.q = search.value.trim(); view.page = 1; show(); });
  const scan = el('button', { type: 'button', text: 'Check for new files now', onclick: async () => {
    try { const r = await api('/manage/api/scan', {}); view.notice = msg('ok', r.message); } catch (err) { view.notice = msg('err', err.message); }
    show();
  } });
  const rows = d.pending.map(c => el('tr', {},
    el('td', {}, el('b', { text: c.customer }), c.historical ? el('small', { text: 'Historical inventory: confirm current artwork' }) : null),
    el('td', { text: c.file }), el('td', { class: 'proof-id', text: c.id }),
    el('td', { class: 'action' }, el('button', { type: 'button', class: 'primary', text: 'Review', onclick: () => review(c.token) }))));
  if (!rows.length) rows.push(el('tr', {}, el('td', { colspan: '4', class: 'empty' }, el('b', { text: 'No new proofs ready for review. ' }), el('span', { text: 'New PDFs appear here after the next check.' }))));
  const aging = d.aging ? msg('warn', `${d.aging.due.toLocaleString()} reviewed proofs are at least two years old and ${d.aging.unknown.toLocaleString()} dates need verification. Request new approval for aging artwork, including reorders. File age is a screening date, not an approval date.`) : null;
  put(p, 
    el('div', { class: 'panel' },
      el('div', { class: 'toolbar' }, el('div', {}, el('h2', { class: 'title', text: 'New PDFs' }), el('p', { class: 'lead', text: 'Review and approve new documents before QA can use them.' })), scan),
      view.notice, d.error ? msg('err', d.error) : null,
      el('div', { class: 'stats' }, stat('Awaiting review', d.waiting), stat('Files needing attention', d.issue_count), stat('Known files', d.known)),
      el('p', { class: 'hint', text: `Checks every ${d.interval} seconds · Last check: ${d.last} · ${d.checked.toLocaleString()} files checked.` }), aging),
    el('div', { class: 'panel' }, filter,
      el('table', { class: 'ws-table' }, el('thead', {}, el('tr', {}, el('th', { text: 'Customer' }), el('th', { text: 'PDF' }), el('th', { class: 'proof-id', text: 'Proof ID' }), el('th', { class: 'action', text: '' }))), el('tbody', {}, rows)),
      el('div', { class: 'ws-head ws-pagerow' }, el('span', { class: 'hint', text: `${d.matching.toLocaleString()} matching · Page ${d.page} of ${d.pages}` }), pager(d.page, d.pages, n => { view.page = n; show(); }))),
    d.issues.length ? el('details', { class: 'panel' }, el('summary', { text: `${d.issue_count} files needing separate attention` }),
      el('ul', {}, d.issues.map(i => el('li', { text: `${i.status}: ${i.file} — ${i.issue}` })))) : null);
  view.notice = null;
}

// Re-draw the list when the host finds new files, but never while a review form is open.
export async function poll() {
  if (view.mode !== 'queue' || panel().hidden) return;
  try { const r = await fetch('/manage/status', { cache: 'no-store' }); if (r.ok) { const x = await r.json(); if (view.revision !== null && x.revision !== view.revision) show(); } } catch (e) { /* offline: keep the list */ }
}

const back = (text, fn) => el('button', { type: 'button', class: 'back', text: '← ' + text, onclick: fn });

async function review(token, error) {
  view.mode = 'review';
  const p = panel();
  let c;
  try { c = await api('/manage/api/candidate?t=' + encodeURIComponent(token)); }
  catch (err) { view.notice = msg('err', err.message); return show(); }
  const input = (k, required) => el('input', { id: nextId(k), maxlength: '500', value: c.fields[k] || '', required: required || null });
  const f = { customer: input('customer', true), item: input('item', true), size: input('size', true), description: input('description') };
  f.classification = el('select', { id: nextId('type') }, ['Review', 'UPC', 'Non-UPC'].map(x => el('option', { selected: c.fields.classification === x || null, text: x })));
  const out = el('div', {}, error ? msg('err', error) : null);
  const form = el('form', { class: 'panel' }, el('h2', { class: 'ws-h', text: 'Proof information' }), out,
    el('div', { class: 'form-grid' }, field('Customer name', f.customer, 'wide'), field('UPC / Item number', f.item, 'wide'), field('Label size', f.size), field('Type', f.classification), field('Item description (optional)', f.description, 'wide')),
    el('button', { class: 'primary', text: 'Continue to confirmation' }));
  form.addEventListener('submit', async e => {
    e.preventDefault(); put(out);
    const values = { token }; for (const [k, v] of Object.entries(f)) values[k] = v.value.trim();
    try { confirm(token, await api('/manage/api/preview', values)); }
    catch (err) { put(out, msg('err', err.message)); }
  });
  const facts = el('dl', { class: 'meta' }, el('dt', { text: 'Proof ID' }), el('dd', { text: c.id }), el('dt', { text: 'Detected customer' }), el('dd', { text: c.detected_customer }), el('dt', { text: 'Modified' }), el('dd', { text: c.modified || 'Unknown' }));
  put(p, el('div', { class: 'panel' }, back('Back to new PDFs', show),
    el('h2', { class: 'title', text: 'Review new proof · step 1 of 2' }), el('p', { class: 'lead', text: 'Open the PDF and check its information before continuing.' }),
    c.historical ? msg('warn', 'Historical inventory only: confirm that this is current customer-approved artwork before registering.') : null),
    el('div', { class: 'split' }, el('section', { class: 'panel' }, el('h2', { class: 'ws-h', text: 'Source document' }), el('h3', { text: c.file }), facts,
      el('a', { class: 'btn', href: c.pdf, target: '_blank', rel: 'noopener', text: 'Open pending PDF' }),
      el('p', { class: 'hint', text: 'Opens in a new tab. The file stays unchanged until it is published.' })), form));
  f.customer.focus();
}

function confirm(token, plan, error, values) {
  view.mode = 'confirm';
  const p = panel(); values = values || {};
  const summary = el('dl', { class: 'meta' });
  for (const [k, v] of [['Customer', plan.proof.customer], ['UPC / Item', plan.proof.item], ['Label size', plan.proof.size], ['Type', plan.proof.classification], ['Proof ID', plan.proof.id], ['Modified date', plan.proof.modified]])
    summary.append(el('dt', { text: k }), el('dd', { text: v }));
  const choice = el('select', { id: nextId('choice'), required: true },
    el('option', { value: '', text: 'Choose action' }),
    el('option', { value: 'keep', text: 'Register separately (keep existing proofs)' }),
    plan.matches.map(m => el('option', { value: m.choice, text: `Replace ${m.id} — ${m.customer} / ${m.item} / ${m.size}` })));
  choice.value = values.choice ?? plan.default_choice;
  const date = el('input', { id: nextId('ad'), type: 'date', value: values.approval_date ?? plan.approval_date, required: true });
  const ok = el('input', { type: 'checkbox', required: true });
  const out = el('div', {}, error ? msg('err', error + ' Confirm the artwork again before retrying.') : null);
  const form = el('form', { class: 'panel' }, el('h2', { class: 'ws-h', text: 'Publication action' }), out,
    el('p', { text: `${plan.matches.length} existing matching item(s). For renewals, replace the old Proof ID. Keep both only when both versions are independently required and customer-approved. Replacing archives the previous PDF and keeps its history.` }),
    field('Select action', choice), el('br'), field('Actual customer approval date', date),
    el('p', { class: 'hint', text: 'Record the actual customer approval date. Do not change timestamps to get around renewal.' }),
    el('label', { class: 'check' }, ok, el('span', { text: 'I verified this exact proof and its specifications, and obtained customer approval for current use.' })),
    el('button', { class: 'primary', text: 'Confirm and publish' }));
  form.addEventListener('submit', async e => {
    e.preventDefault();
    const entered = { choice: choice.value, approval_date: date.value };
    try {
      const r = await api('/manage/api/publish', { plan: plan.plan, ...entered, approval_reference: plan.approval_reference, artwork_confirmed: ok.checked });
      view.notice = msg('ok', r.message); show();
    } catch (err) {
      if (err.data.plan) { plan.plan = err.data.plan; return confirm(token, plan, err.message, entered); }
      review(token, err.message);
    }
  });
  put(p, el('div', { class: 'panel' }, back('Back to review', () => review(token)),
    el('h2', { class: 'title', text: 'Confirm publication · step 2 of 2' }), el('p', { class: 'lead', text: 'Confirm the record before releasing it to QA.' })),
    el('div', { class: 'split' }, el('section', { class: 'panel' }, el('h2', { class: 'ws-h', text: 'New proof' }), summary), form));
}
