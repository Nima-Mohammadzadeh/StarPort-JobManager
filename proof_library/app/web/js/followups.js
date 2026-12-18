// Customer follow-ups (Customer Control Center): renewals, missing items and approvals.
import { $, el, api, msg, field, nextId, pager, today, put } from './core.js';

const panel = () => $('#panel-customers');
const view = { q: '', scope: 'actions', page: 1, selected: '', notice: null };

// Another tab can open this one on a proof: go('customers', {q: 'P123'})
export function open(opts) {
  if (opts && opts.q !== undefined) Object.assign(view, { q: opts.q, scope: 'all', page: 1, selected: '' });
}

export async function show() {
  const p = panel();
  let d;
  try { d = await api('/manage/api/followups?' + new URLSearchParams({ q: view.q, scope: view.scope, page: view.page, selected: view.selected })); }
  catch (err) { if (err.status !== 401) put(p, msg('err', err.message)); return; }
  const stat = (t, n) => el('div', { class: 'stat' }, el('span', { text: t }), el('strong', { text: n.toLocaleString() }));
  const q = el('input', { id: nextId('fq'), value: view.q, maxlength: '200', placeholder: 'Customer, item or Proof ID' });
  const scope = el('select', { id: nextId('scope') }, Object.entries(d.scopes).map(([k, v]) => el('option', { value: k, selected: k === d.scope || null, text: v })));
  const filters = el('form', { class: 'toolbar' }, el('div', { class: 'grow' }, field('Customer / item / Proof ID', q)), el('div', {}, field('Show', scope)),
    el('div', { class: 'row-actions' }, el('button', { text: 'Filter' }),
      el('a', { class: 'btn', href: '/manage/customer-control.csv?' + new URLSearchParams({ q: view.q, scope: d.scope }), text: 'Export filtered' })));
  filters.addEventListener('submit', e => { e.preventDefault(); Object.assign(view, { q: q.value.trim(), scope: scope.value, page: 1, selected: '' }); show(); });
  scope.addEventListener('change', () => filters.requestSubmit());
  const rows = d.rows.map(r => el('tr', { class: r.key === view.selected ? 'selected' : null },
    el('td', {}, el('b', { text: r.customer }), el('small', { text: r.source })),
    el('td', {}, el('span', { class: 'mono', text: r.item }), el('small', { text: r.size })),
    el('td', {}, el('span', { text: r.policy }), el('small', { text: (r.due || 'No date') + (r.days !== null ? ` · ${r.days} days` : '') })),
    el('td', {}, el('span', { text: r.status }), el('small', { text: [r.next_date, r.owner].filter(Boolean).join(' · ') })),
    el('td', { class: 'action' }, el('button', { type: 'button', text: 'Manage', onclick: () => { view.selected = r.key; show(); } }))));
  if (!rows.length) rows.push(el('tr', {}, el('td', { colspan: '5', class: 'empty', text: 'No matching records.' })));
  put(p, 
    el('div', { class: 'panel' }, el('h2', { class: 'title', text: 'Customer follow-ups' }),
      el('p', { class: 'lead', text: 'Track renewals, new customers, missing items and customer approvals. A recent file is not proof of approval.' }),
      view.notice,
      el('div', { class: 'stats' }, stat('Renewal required', d.counts.renewal), stat('Approval not recorded', d.counts.approval), stat('Active items tracked', d.counts.items)),
      filters),
    d.selected ? detail(d.selected, d) : null,
    el('div', { class: 'panel' },
      el('table', { class: 'ws-table' }, el('thead', {}, el('tr', {}, ...['Customer', 'Item / size', 'Review requirement', 'Follow-up', ''].map(t => el('th', { text: t })))), el('tbody', {}, rows)),
      el('div', { class: 'ws-head ws-pagerow' }, el('span', { class: 'hint', text: `${d.total.toLocaleString()} records · Page ${d.page} of ${d.pages}` }), pager(d.page, d.pages, n => { view.page = n; show(); }))),
    addItem(d));
  view.notice = null;
}

async function send(path, body, out) {
  try { const r = await api(path, body); view.notice = msg('ok', r.message); show(); }
  catch (err) { put(out, msg('err', err.message)); }
}

function detail(r, d) {
  const out = el('div');
  const status = el('select', { id: nextId('st') }, d.states.map(s => el('option', { selected: s === r.status || null, text: s })));
  const owner = el('input', { id: nextId('ow'), maxlength: '100', value: r.owner });
  const next = el('input', { id: nextId('nd'), type: 'date', value: r.next_date });
  const note = el('input', { id: nextId('nt'), maxlength: '500', value: r.note });
  const save = el('form', {}, el('h2', { class: 'ws-h', text: 'Follow-up' }),
    el('div', { class: 'form-grid' }, field('Status', status), field('Assigned to', owner), field('Next follow-up', next), field('Contact / action notes', note, 'wide')),
    el('button', { class: 'primary', text: 'Save follow-up' }));
  save.addEventListener('submit', e => { e.preventDefault(); put(out); send('/manage/api/followups/save', { revision: d.revision, key: r.key, status: status.value, owner: owner.value, next_date: next.value, note: note.value }, out); });
  const parts = [save];
  if (r.can_record_approval) {
    const date = el('input', { id: nextId('ap'), type: 'date', max: today(), required: true });
    const ok = el('input', { type: 'checkbox', required: true });
    const f = el('form', {}, el('h2', { class: 'ws-h', text: 'Document existing approval' }),
      el('p', { class: 'hint', text: 'Only if the exact existing PDF has documented approval and is under two years old. This does not renew old artwork.' }),
      field('Actual approval date', date), el('label', { class: 'check' }, ok, el('span', { text: 'I verified the exact artwork and supporting approval evidence.' })),
      el('button', { text: 'Record approval' }));
    f.addEventListener('submit', e => { e.preventDefault(); put(out); send('/manage/api/followups/approval', { pid: r.pid, sha: r.sha, approval_date: date.value, confirmed: ok.checked }, out); });
    parts.push(el('hr'), f);
  }
  if (r.tracked) {
    const ok = el('input', { type: 'checkbox', required: true });
    const f = el('form', {}, el('label', { class: 'check' }, ok, el('span', { text: 'Remove from active tracking only; do not change the proof registry.' })), el('button', { text: 'Stop tracking item' }));
    f.addEventListener('submit', e => { e.preventDefault(); put(out); send('/manage/api/followups/remove', { revision: d.revision, key: r.key, confirmed: ok.checked }, out).then(() => { view.selected = ''; }); });
    parts.push(el('hr'), f);
  }
  return el('section', { class: 'panel' },
    el('div', { class: 'toolbar' }, el('div', {}, el('h2', { class: 'title', text: `${r.customer} · ${r.item}` }), el('p', { class: 'lead', text: `${r.size} · ${r.pid || 'No proof'}` })),
      el('div', { class: 'row-actions' }, r.pid ? el('a', { class: 'btn', href: '/pdf/' + encodeURIComponent(r.pid), target: '_blank', rel: 'noopener', text: 'Open registered PDF' }) : null,
        el('button', { type: 'button', text: 'Close', onclick: () => { view.selected = ''; show(); } }))),
    el('p', {}, el('b', { text: r.policy }), el('span', { text: ` · Review by ${r.due || 'Unknown'} · Recorded approval: ${r.approval || 'Not documented'}` })),
    out, ...parts);
}

function addItem(d) {
  const out = el('div');
  const c = el('input', { id: nextId('ac'), maxlength: '350', required: true }), i = el('input', { id: nextId('ai'), maxlength: '350', required: true }), s = el('input', { id: nextId('as'), maxlength: '350', required: true });
  const f = el('form', {}, out, el('div', { class: 'form-grid' }, field('Customer', c), field('UPC / Item number', i), field('Label size', s)),
    el('button', { text: 'Add active item' }), el('p', { class: 'hint', text: 'Adding an item does not publish a proof. For a bulk CSV of active items, use Customer control on the host desktop.' }));
  f.addEventListener('submit', e => { e.preventDefault(); put(out); send('/manage/api/followups/item', { revision: d.revision, customer: c.value, item: i.value, size: s.value }, out); });
  return el('details', { class: 'panel' }, el('summary', { text: 'Add a customer / active item' }), f);
}
