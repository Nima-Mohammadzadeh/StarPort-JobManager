// Find a proof: read-only search of reviewed proofs. Same rules as the classic QA search.
import { $, $$, el, app, go, put } from './core.js';

const state = { q: '', job: '', customer: '', size: '', classification: '', age: '', review: 'all', sort: 'customer', dir: 'asc', page: 1 };
let selected = '', loading = false, timer = 0;
export let typing = false;

function params() {
  const p = new URLSearchParams();
  for (const [k, v] of Object.entries(state)) if (v !== '') p.set(k, v);
  return p;
}

export function live(ok) {
  const c = $('#ws-live');
  c.className = 'chip ' + (ok ? 'ok' : 'bad');
  c.textContent = ok ? 'Live registry' : 'Registry unavailable';
}

export async function load(keepPage) {
  if (!keepPage) state.page = 1;
  loading = true;
  try {
    const r = await fetch('/api/search?' + params(), { cache: 'no-store' });
    if (!r.ok) throw Error();
    const d = await r.json();
    render(d); $('#notice').hidden = true; live(true);
    // One match (a scanned UPC or Proof ID): show its details straight away.
    if (!keepPage && (state.q || state.job) && d.total === 1 && d.results.length === 1) pick(d.results[0].id, true);
    else if (!keepPage && state.q && selected && !d.results.some(x => x.id === selected)) clearPick();
  } catch (err) {
    const n = $('#notice');
    n.textContent = 'Registry unavailable. Ask an administrator to check the host, then search again.';
    n.hidden = false; live(false);
  } finally { loading = false; }
}

// Called when the registry changes: refresh results unless someone is typing.
export async function refresh() {
  if (typing || loading) return;
  await load(true);
  if (selected) pick(selected);
}

function render(d) {
  $('#ws-total').textContent = d.total.toLocaleString() + (d.total === 1 ? ' result' : ' results');
  $('#ws-totals').textContent = d.reviewed === d.all ? d.all.toLocaleString() + ' proofs in the library'
    : d.reviewed.toLocaleString() + ' reviewed proofs • ' + d.all.toLocaleString() + ' total';
  const n = document.querySelector('[data-count=reviewed]'); if (n) n.textContent = d.reviewed.toLocaleString();
  // A job number: say which job the results are for, or that it is not linked to a proof yet.
  const jn = $('#ws-job');
  if (d.job) {
    jn.hidden = false;
    jn.className = 'ws-job' + (d.job.linked && d.total ? '' : ' warn');
    jn.textContent = d.job.linked ? (d.total ? `Job ${d.job.number}: ${d.total === 1 ? 'its proof' : d.total + ' proofs'} below.` : `Job ${d.job.number} is linked, but its proof is not in the library. Ask your lead before encoding.`)
      : `Job ${d.job.number} is not linked to a proof yet. Search by UPC or customer instead, or ask your lead.`;
  } else jn.hidden = true;
  const rows = $('#ws-rows'); put(rows);
  for (const p of d.results) {
    rows.append(el('tr', { 'data-id': p.id, tabindex: '0', class: p.id === selected ? 'selected' : null },
      el('td', {}, el('b', { text: p.customer })),
      el('td', {}, el('span', { class: 'mono', text: p.item }), el('small', { text: p.classification }), el('span', { class: 'tag ' + p.tone, text: p.status })),
      el('td', { text: p.size }),
      el('td', { class: 'proof-id', text: p.id }),
      el('td', { class: 'action' }, p.open
        ? el('a', { class: 'btn primary', href: '/pdf/' + encodeURIComponent(p.id), target: '_blank', rel: 'noopener', text: 'Open PDF' })
        : el('small', { text: 'Review required' }))));
  }
  if (!d.results.length && !d.job) rows.append(el('tr', {}, el('td', { colspan: '5', class: 'empty' },
    el('b', { text: state.q ? `No proof found for “${state.q}”.` : 'No matching proofs.' }),
    el('span', { text: filtered() ? ' A filter is on: press Clear to search everything.' : ' Check the UPC or item number and scan again. If it still is not found, ask your lead before encoding.' }))));
  const first = d.total ? (d.page - 1) * 50 + 1 : 0;
  $('#ws-range').textContent = `Page ${d.page} of ${d.pages} · ${first}–${Math.min(d.page * 50, d.total)} of ${d.total.toLocaleString()}`;
  const nav = $('.ws-pager'); put(nav);
  if (d.page > 1) nav.append(el('button', { type: 'button', 'data-page': d.page - 1, text: 'Previous' }));
  if (d.page < d.pages) nav.append(el('button', { type: 'button', 'data-page': d.page + 1, text: 'Next' }));
  $$('th[data-sort]').forEach(th => {
    const k = th.dataset.sort;
    th.setAttribute('aria-sort', d.sort === k ? (d.dir === 'desc' ? 'descending' : 'ascending') : 'none');
    th.dataset.arrow = d.sort === k ? (d.dir === 'desc' ? ' ↓' : ' ↑') : '';
  });
  const quick = $('#ws-quick'); put(quick);
  // Shortcut chips; a chip with nothing in it is left out unless it is the one switched on.
  for (const [k, label, n] of [['all', 'All', null], ['renewal', 'Renewal due', d.counts.renewal], ['approval', 'Approval not documented', d.counts.approval], ['upcoming', 'Due within 90 days', d.counts.upcoming]]) {
    const on = d.review === k && !d.age;
    if (n === 0 && !on) continue;
    quick.append(el('button', { type: 'button', 'aria-pressed': String(on), 'data-review': k, text: n === null ? label : label + ' · ' + n }));
  }
  if (d.counts.due || d.age === 'due') quick.append(el('button', { type: 'button', 'aria-pressed': String(d.age === 'due'), 'data-age': 'due', text: '2+ years old · ' + d.counts.due }));
  fill('#customer-options', d.customers); fill('#size-options', d.sizes);
  options('#age', d.ages, d.age); options('#review', d.filters, d.review);
}

function fill(sel, values) {
  const dl = $(sel); if (dl.childElementCount === values.length) return;
  put(dl, ...values.map(v => el('option', { value: v })));
}
function options(sel, map, value) {
  const s = $(sel);
  if (!s.childElementCount) put(s, ...Object.entries(map).map(([k, v]) => el('option', { value: k, text: v })));
  s.value = value;
}

const filtered = () => ['customer', 'size', 'classification', 'age'].some(k => state[k]) || state.review !== 'all';

// What an operator should do with a proof, in plain words. Only guidance: a badge never authorizes an order.
function nextStep(p) {
  if (p.tone === 'success') return ['ok', 'Customer approval is on file.', 'Check that the PDF matches the job (customer, UPC, size) before encoding.'];
  if (p.tone === 'danger') return ['bad', 'Do not encode from this proof yet.', 'Renewal is required. Ask your lead to get an updated, customer-approved proof first.'];
  if (/^Due within/i.test(p.status)) return ['warn', 'Customer approval is on file, but renewal is due soon' + (/^\d{4}-/.test(p.review) ? ' (' + p.review + ').' : '.'), 'You can use it. Let your lead know so a new approval can be requested.'];
  if (p.status === 'Approval not documented') return ['warn', 'No customer approval is on file for this proof.', 'Ask your lead to confirm approval, or to request a customer-approved proof, before encoding.'];
  return ['warn', p.status + '.', 'Ask your lead before encoding from this proof.'];
}

function clearPick() {
  selected = '';
  $$('#ws-rows tr').forEach(tr => tr.classList.remove('selected'));
  put($('#ws-drawer'), el('h2', { class: 'ws-h', text: 'Proof details' }), el('p', { class: 'hint', text: 'Select a proof to see its approval date, renewal date and actions.' }));
}

async function pick(id, auto) {
  selected = id;
  $$('#ws-rows tr').forEach(tr => tr.classList.toggle('selected', tr.dataset.id === id));
  const d = $('#ws-drawer');
  try {
    const r = await fetch('/api/proof/' + encodeURIComponent(id), { cache: 'no-store' });
    if (!r.ok) throw Error();
    const p = await r.json();
    const dl = el('dl');
    for (const [l, v, m] of [['UPC / Item', p.item, 1], ['Label size', p.size], ['Type', p.classification], ['Proof ID', p.id, 1], ['Description', p.description], ['PDF modified', p.modified], ['Customer approval', p.approved], ['Next review', p.review],
      // RFID tag lock from the proof PDF: Locked / Unlocked, Permanent / Non-permanent, plus the kill and access passwords
      ['Tag lock', p.lock || (p.kill || p.access ? '' : 'Not on the proof')], ['Kill password', p.kill, 1], ['Access password', p.access, 1]])
      if (v) dl.append(el('dt', { text: l }), el('dd', { class: m ? 'mono' : null, text: v }));
    const [kind, head, todo] = nextStep(p);
    put(d,
      el('h2', { class: 'ws-h', text: auto ? 'Proof details · only match' : 'Proof details' }), el('h3', { text: p.customer }),
      el('div', { class: 'ws-step ' + kind, role: 'note' }, el('b', { text: head }), el('span', { text: todo })), dl,
      el('a', { class: 'btn primary', href: p.pdf, target: '_blank', rel: 'noopener', text: 'Open verified PDF' }),
      el('button', { type: 'button', class: 'btn', text: 'Build a new proof from this one', onclick: () => go('build', { builder: p.builder }) }),
      app.signedIn ? el('button', { type: 'button', class: 'btn', text: 'Customer follow-up', onclick: () => go('customers', { q: p.id }) }) : null,
      el('p', { class: 'hint', text: 'The PDF modified date is not customer approval.' }));
    if (auto && matchMedia('(max-width: 980px)').matches) d.scrollIntoView({ block: 'nearest' });
  } catch (err) {
    put(d, el('h2', { class: 'ws-h', text: 'Proof details' }), el('p', { class: 'ws-note', text: 'This proof is unavailable or pending review.' }));
  }
}

export function focus() { setTimeout(() => $('#q').focus(), 0); }

export function init() {
  $('#ws-search').addEventListener('submit', e => {
    e.preventDefault();
    for (const k of ['q', 'customer', 'size', 'classification', 'age', 'review']) state[k] = $('#' + k).value.trim();
    state.job = '';
    clearTimeout(timer); typing = false; load().then(() => $('#q').select());
  });
  $('#ws-search').addEventListener('input', () => typing = true);
  // Results follow the search box as you type (a scanner's Enter still searches at once).
  $('#q').addEventListener('input', () => {
    clearTimeout(timer);
    timer = setTimeout(() => { const v = $('#q').value.trim(); if (v === state.q || (v && v.length < 2)) return; state.q = v; state.job = ''; typing = false; load(); }, 400);
  });
  $('#q').addEventListener('keydown', e => { if (e.key === 'Escape' && $('#q').value) { e.preventDefault(); $('#ws-clear').click(); } });
  for (const k of ['classification', 'age', 'review']) $('#' + k).addEventListener('change', () => { state[k] = $('#' + k).value; typing = false; load(); });
  $('#ws-clear').addEventListener('click', () => {
    for (const k of ['q', 'customer', 'size', 'classification', 'age']) $('#' + k).value = '';
    Object.assign(state, { q: '', job: '', customer: '', size: '', classification: '', age: '', review: 'all' });
    clearTimeout(timer); typing = false; clearPick(); load(); $('#q').focus();
  });
  $('#ws-quick').addEventListener('click', e => {
    const b = e.target.closest('button'); if (!b) return;
    if (b.dataset.age) { state.age = state.age === 'due' ? '' : 'due'; state.review = 'all'; }
    else { state.review = b.dataset.review; state.age = ''; }
    load();
  });
  $('.ws-pager').addEventListener('click', e => { const b = e.target.closest('button'); if (b) { state.page = +b.dataset.page; load(true); } });
  $$('th[data-sort]').forEach(th => th.addEventListener('click', () => {
    const k = th.dataset.sort; state.dir = state.sort === k && state.dir === 'asc' ? 'desc' : 'asc'; state.sort = k; load();
  }));
  $('#ws-rows').addEventListener('click', e => { if (e.target.closest('a')) return; const tr = e.target.closest('tr[data-id]'); if (tr) pick(tr.dataset.id); });
  $('#ws-rows').addEventListener('keydown', e => { if (e.key === 'Enter' && !e.target.closest('a')) { const tr = e.target.closest('tr[data-id]'); if (tr) pick(tr.dataset.id); } });
  // Job Manager (later) opens the app at /?job=12345: search for that job straight away.
  const job = new URLSearchParams(location.search).get('job');
  if (job) { state.job = job.slice(0, 80); $('#q').value = /^\s*job/i.test(state.job) ? state.job : 'Job ' + state.job; }
  load();
}
