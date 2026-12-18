// Shared helpers for every screen of the Proof Library app.

export const $ = (s, root = document) => root.querySelector(s);
export const $$ = (s, root = document) => [...root.querySelectorAll(s)];

// App-wide state. `csrf` is set after sign-in and sent with every change.
export const app = { info: null, signedIn: false, csrf: '' };

// Build an element: el('a', {href: '/x', text: 'Open'}, child1, child2)
// `text` sets textContent (never HTML), `on<event>` adds a listener, null/undefined values are skipped.
export function el(tag, attrs, ...kids) {
  const e = document.createElement(tag);
  for (const [k, v] of Object.entries(attrs || {})) {
    if (v === null || v === undefined || v === false) continue;
    if (k === 'text') e.textContent = v;
    else if (k.startsWith('on') && typeof v === 'function') e.addEventListener(k.slice(2), v);
    else e.setAttribute(k, v === true ? '' : v);
  }
  for (const k of kids.flat()) if (k !== null && k !== undefined && k !== false) e.append(k);
  return e;
}

export class ApiError extends Error {
  constructor(message, status, data) { super(message); this.status = status; this.data = data || {}; }
}

// Call the host. GET for reads; pass `body` to POST JSON (signed-in actions only).
export async function api(path, body) {
  const opts = { cache: 'no-store', credentials: 'same-origin' };
  if (body !== undefined) {
    opts.method = 'POST';
    opts.headers = { 'Content-Type': 'application/json', 'X-CSRF-Token': app.csrf };
    opts.body = JSON.stringify(body);
  }
  let r;
  try { r = await fetch(path, opts); } catch (e) { throw new ApiError('The host is not reachable. Check the network and try again.', 0); }
  const type = r.headers.get('Content-Type') || '';
  const data = type.includes('json') ? await r.json() : { error: await r.text() };
  if (r.status === 401 && path.startsWith('/manage/api/') && !path.endsWith('/login')) {
    app.signedIn = false; app.csrf = '';
    document.dispatchEvent(new CustomEvent('pl:signedout'));
  }
  if (!r.ok) throw new ApiError(data.error || ('Request failed (' + r.status + ')'), r.status, data);
  return data;
}

// A status line: msg('ok', 'Saved.'), msg('err', 'Failed')
export function msg(kind, text) {
  return el('p', { class: 'msg ' + kind, role: kind === 'err' ? 'alert' : 'status', text });
}

export function field(label, input, cls) {
  return el('div', { class: cls || null }, el('label', { for: input.id, text: label }), input);
}

export function today() {
  const d = new Date(); d.setMinutes(d.getMinutes() - d.getTimezoneOffset());
  return d.toISOString().slice(0, 10);
}

let uid = 0;
export const nextId = (p) => p + '-' + (++uid);

// Switch tabs from any screen: go('customers', {q: 'P123'})
export function go(tab, detail) {
  document.dispatchEvent(new CustomEvent('pl:go', { detail: { tab, ...(detail || {}) } }));
}

// Signed-out admin tabs show this card.
export function signInCard(onDone) {
  const id = nextId('pw'), uid = nextId('user');
  const user = el('input', { id: uid, autocomplete: 'username', maxlength: '80', required: true, value: 'Admin' });
  const input = el('input', { id, type: 'password', autocomplete: 'current-password', maxlength: '256', required: true });
  const out = el('div');
  const form = el('form', { class: 'panel signin' },
    el('h2', { class: 'title', text: 'Admin sign-in' }),
    el('p', { class: 'lead', text: 'For administrators: proofs on hold, new PDFs, follow-ups, reports and the review filters. Operators do not need to sign in to find or build proofs.' }),
    out, el('label', { for: uid, text: 'User' }), user, el('label', { for: id, text: 'Password' }), input,
    el('button', { class: 'primary', text: 'Sign in' }));
  form.addEventListener('submit', async (e) => {
    e.preventDefault(); out.replaceChildren();
    try {
      const r = await api('/manage/api/login', { user: user.value, password: input.value });
      app.signedIn = true; app.csrf = r.csrf; input.value = '';
      document.dispatchEvent(new CustomEvent('pl:signedin'));
      if (onDone) onDone();
    } catch (err) { out.replaceChildren(msg('err', err.message)); input.select(); }
  });
  setTimeout(() => input.focus(), 0);
  return form;
}

export function pager(page, pages, onPage) {
  const nav = el('nav', { class: 'ws-pager', 'aria-label': 'Pages' });
  if (page > 1) nav.append(el('button', { type: 'button', text: 'Previous', onclick: () => onPage(page - 1) }));
  if (page < pages) nav.append(el('button', { type: 'button', text: 'Next', onclick: () => onPage(page + 1) }));
  return nav;
}

// Replace an element's contents, skipping empty (null/false) parts.
export function put(node, ...kids) {
  node.replaceChildren(...kids.flat().filter(k => k !== null && k !== undefined && k !== false));
  return node;
}
