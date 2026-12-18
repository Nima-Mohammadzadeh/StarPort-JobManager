// Proofs on hold: proofs sent from the Label Spec Builder that wait for customer approval.
// Publishing needs the approval date and a tick that the customer approved this exact proof.
import { $, el, api, msg, field, today, nextId, put } from './core.js';

const panel = () => $('#panel-hold');
let notice = null;

export async function show() {
  const p = panel();
  let d;
  try { d = await api('/manage/api/holds'); }
  catch (err) { if (err.status !== 401) put(p, msg('err', err.message)); return; }
  const head = el('div', { class: 'panel' },
    el('h2', { class: 'title', text: 'Proofs on hold' }),
    el('p', { class: 'lead', text: 'Made in the Label Spec Builder and waiting for customer approval. QA cannot see them until you approve and publish. Publishing replaces the proof named in Replaces and archives its PDF.' }),
    notice);
  notice = null;
  const cards = d.held.map(card);
  if (!cards.length) cards.push(el('div', { class: 'panel' }, el('p', {}, el('b', { text: 'No proofs on hold. ' }), el('span', { class: 'hint', text: 'Proofs sent from the Label Spec Builder wait here until the customer approves them.' }))));
  const history = d.done.length ? el('details', { class: 'panel' }, el('summary', { text: `Recently published or cancelled (${d.done.length})` }),
    el('table', { class: 'ws-table' },
      el('thead', {}, el('tr', {}, ...['Customer / item', 'Proof ID', 'Status', 'Replaced', 'Updated'].map(t => el('th', { text: t })))),
      el('tbody', {}, d.done.map(j => el('tr', {}, el('td', {}, el('b', { text: j.customer }), el('small', { text: j.item })), el('td', { class: 'proof-id', text: j.id }), el('td', { text: j.status }), el('td', { text: j.replaced }), el('td', { text: j.updated })))))) : null;
  put(p, head, el('div', { class: 'card-list' }, cards), history);
}

function card(j) {
  const out = el('div');
  const date = el('input', { id: nextId('d'), type: 'date', max: today(), value: j.approval_date || '', required: true });
  const by = el('input', { id: nextId('b'), maxlength: '120', value: j.approved_by || '' });
  const ok = el('input', { type: 'checkbox', required: true });
  const approve = el('form', {},
    el('div', { class: 'form-grid' }, field('Customer approval date', date), field('Approved by (optional)', by)),
    el('label', { class: 'check' }, ok, el('span', { text: `The customer approved this exact proof (${j.id}). Publish it` + (j.replaces ? ` and replace ${j.replaces} (the old PDF is archived).` : ' as a new item.') })),
    el('button', { class: 'primary', text: 'Approve and publish' }));
  approve.addEventListener('submit', async e => {
    e.preventDefault(); put(out);
    try {
      const r = await api('/manage/api/holds/release', { id: j.id, approval_date: date.value, approved_by: by.value, confirmed: ok.checked });
      notice = msg('ok', r.message); show();
    } catch (err) { put(out, msg('err', err.message)); }
  });
  const reason = el('input', { id: nextId('c'), maxlength: '300', placeholder: 'e.g. customer asked for a different layout' });
  const cancel = el('form', {}, field('Reason (optional)', reason), el('p', {}, el('button', { text: 'Take off hold' })));
  cancel.addEventListener('submit', async e => {
    e.preventDefault(); put(out);
    try { const r = await api('/manage/api/holds/cancel', { id: j.id, reason: reason.value }); notice = msg('ok', r.message); show(); }
    catch (err) { put(out, msg('err', err.message)); }
  });
  const facts = el('dl', { class: 'meta' });
  for (const [k, v] of [['Proof ID', j.id], ['Customer', j.customer], ['UPC / Item', j.item], ['Type', j.type], ['Label size', j.size], ['Description', j.description || '-'],
    ['Replaces', !j.replaces ? 'Nothing (new item)' : j.replaces_other_item ? j.replaces + ' (a different item, confirmed when sent: ' + j.replaces_other_item + ')' : j.replaces], ['Sent', `${j.updated} (version ${j.version})`], ['Missing on the proof', j.missing.join(', ') || 'Nothing']])
    facts.append(el('dt', { text: k }), el('dd', { text: v }));
  const spec = j.spec_name ? el('a', { class: 'btn', href: '/label-spec#' + new URLSearchParams({ pl: '1', open: j.spec_name }), target: '_blank', rel: 'noopener', text: 'Open spec in builder' }) : null;
  return el('section', { class: 'panel', id: 'hold-' + j.id },
    el('div', { class: 'toolbar' }, el('b', { text: `${j.customer} · ${j.item}` }),
      el('div', { class: 'row-actions' }, el('a', { class: 'btn', href: j.pdf, target: '_blank', rel: 'noopener', text: 'Open proof PDF' }), spec)),
    el('div', { class: 'split' }, facts, el('div', {}, out, approve, el('details', {}, el('summary', { text: 'Take this proof off hold' }), cancel))));
}
