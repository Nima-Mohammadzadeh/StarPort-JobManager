/* Customers' item lists: Tools > Customer items (import, look through, change) and New job, which fills itself in from the
   item picked. The server reads and compares the lists (jobmanager/customer_items.py). */

/* items-logic:start (tests/items_test.js runs this block) */
const CI_FIELDS = [['upc', 'UPC'], ['description', 'Description'], ['label_size', 'Label size'], ['inlay', 'Inlay'], ['part_number', 'Item code'],
  ['template', 'Template'], ['proof', 'Proof']];
/* New job's fields and the item's detail that goes in each. */
const CI_FILL = {title: 'description', size: 'label_size', inlay: 'inlay', part: 'part_number'};
/* A UPC as its digits without leading zeros, as the server compares them. '' when it isn't one. */
function ciKey(upc) { const d = String(upc || '').replace(/[\s-]/g, ''); return /^\d{11,14}$/.test(d) ? d.replace(/^0+/, '') : ''; }
/* {item, case}: the item with this UPC, or whether a 14-digit case number is a case of one on the list. */
function ciFind(items, upc) {
  const k = ciKey(upc), item = k ? items.find(i => ciKey(i.upc) === k) || null : null;
  const inner = u => u.padStart(14, '0').slice(1, 13);          // a case number and its item share these 12 digits
  return {item, inCase: !item && /^[1-9]\d{13}$/.test(upc) ? items.find(i => inner(i.upc) === inner(upc)) || null : null};
}
/* Is what is in a field the same as what the list says? 2" x 1" is 2 x 1. */
function ciSame(a, b) {
  const plain = v => String(v || '').toLowerCase().replace(/["\s]/g, '').replace(/×/g, 'x').replace(/\d*\.?\d+/g, n => String(+n));
  return plain(a) === plain(b);
}
/* What to put in New job's fields. cur: {field: what is in it}, ours: {field: [what the app filled in itself]}.
   picked: the person chose the item, so it replaces what is there. Otherwise only blank fields and the app's own are filled.
   {set: {field: value}, differs: [fields a person typed something else in]} */
function ciFill(item, cur, ours, picked) {
  const set = {}, differs = [];
  Object.entries(CI_FILL).forEach(([k, f]) => {
    const want = (item && item[f]) || '', now = String(cur[k] || '').trim(), mine = !now || (ours[k] || []).includes(now);
    if (!want) { if (now && mine) set[k] = ''; return; }        // left behind by another item
    if (ciSame(now, want)) return;
    if (picked || mine) set[k] = want; else differs.push(k);
  });
  return {set, differs};
}
/* An item in New job's list. The UPC makes it one of a kind. */
function ciOption(i) { return `${i.description || 'No description'} · ${i.upc}`; }
/* The lines under the headings as {field: text}. */
function ciLines(table, header, columns) {
  return table.slice(header + 1).map(cells => Object.fromEntries(Object.entries(columns).filter(([, i]) => cells[i]).map(([f, i]) => [f, cells[i]])))
    .filter(r => Object.keys(r).length);
}
function ciHeading(table, header, i) { return table[header][i] || 'Column ' + (i > 25 ? String.fromCharCode(64 + Math.floor(i / 26)) : '') + String.fromCharCode(65 + i % 26); }
/* Two details read from one column is always a slip. */
function ciProblem(columns) {
  if (columns.upc === undefined) return 'Pick the column with the UPC';
  const used = {};
  for (const [f, name] of CI_FIELDS) {
    const c = columns[f]; if (c === undefined) continue;
    if (used[c]) return `${used[c]} and ${name} use the same column`;
    used[c] = name;
  }
  return Object.keys(columns).length < 2 ? 'Pick at least one column besides the UPC' : '';
}
/* items-logic:end */
const ciCount = (n, one, many = one + 's') => `${fmt(n)} ${n === 1 ? one : many}`;

/* ───────────── Tools > Customer items ───────────── */
let CI_LISTS = [], CI_OPEN = null, CI_IMP = null, CI_EDIT = null, CI_REQ = 0;   // CI_IMP: {name, table, header, columns, check, drop}
async function ciLoad() {
  try { CI_LISTS = (await api('/api/customer-items')).lists; } catch (e) { $('#ci-lists').innerHTML = `<div class="fieldmsg bad">${esc(e.message)}</div>`; return; }
  $('#ci-lists').innerHTML = CI_LISTS.map((l, i) => `<div class="cs-row"><span class="grow"><b>${esc(l.customer)}</b> ${ciCount(l.items, 'item')}<br>
      <small>${l.imported_at ? `Imported ${esc(day(l.imported_at))}${l.imported_by ? ' by ' + esc(l.imported_by) : ''}${l.file_name ? ' from ' + esc(l.file_name) : ''}` : ''}</small></span>
      <button class="btn sm" onclick="ciOpen(CI_LISTS[${i}].customer)">Open</button>
      <button class="btn sm" onclick="ciImport(CI_LISTS[${i}].customer)">Import again</button>
      <button class="btn sm danger" onclick="ciRemoveList(${i})">Remove</button></div>`).join('')
    || '<p class="ci-note">No lists yet.</p>';
}
async function ciSend(url, method, body, title, done) {
  const who = await askName(title, 'Kept in the activity log.'); if (!who) return null;
  const d = await api(url, {method, body: {...body, operator: who}});
  toast(typeof done === 'function' ? done(d) : done);
  ciLoad(); if ($('#ov-new').classList.contains('on')) njItemsLoad();
  return d;
}
async function ciRemoveList(i) {
  const l = CI_LISTS[i];
  if (!await ask({title: `Remove ${l.customer}'s item list?`, text: `All ${ciCount(l.items, 'item')} go. Jobs, proofs and templates don't change. New job stops checking this customer's UPCs.`, ok: 'Remove list', danger: true})) return;
  try { await ciSend('/api/customer-items', 'DELETE', {customer: l.customer}, 'Who is removing this list?', 'List removed'); } catch (e) { toast(e.message, true); }
}

/* the import window: the file, which column is which, then what will change */
function ciImport(customer) {
  CI_IMP = null; $('#ci-msg').textContent = ''; $('#ci-customer').value = customer || ''; $('#ci-text').value = '';
  ciStep('file'); openOv('ov-ci'); setTimeout(() => (customer ? $('#ci-pick') : $('#ci-customer')).focus(), 30);
}
function ciStep(step) {
  $('#ci-s-file').hidden = step !== 'file'; $('#ci-s-rest').hidden = step === 'file'; $('#ci-msg').textContent = '';
  $('#ci-back').hidden = step === 'file';
  $('#ci-back').onclick = () => ciStep(step === 'check' ? 'columns' : 'file');
  const go = $('#ci-go'); go.hidden = step === 'file'; go.disabled = false;
  if (step === 'columns') { go.textContent = 'Check the list'; go.onclick = ciCheck; ciColumnsDraw(); }
  if (step === 'check') { go.onclick = ciSave; ciCheckDraw(); }
}
async function ciRead(name, file, text) {
  const customer = $('#ci-customer').value.trim(), req = ++CI_REQ, msg = $('#ci-msg');
  if (!customer) { msg.textContent = 'Enter the customer first'; $('#ci-customer').focus(); return; }
  let body = {text, customer}; if (file) { body = new FormData(); body.append('file', file); body.append('customer', customer); }
  msg.textContent = `Reading ${name}…`;
  try {
    const d = await api('/api/customer-items/read', {method: 'POST', body}); if (req !== CI_REQ) return;
    CI_IMP = {name: file ? name : '', customer, table: d.table, header: d.header, columns: d.columns, known: d.known, check: null, drop: false};
    ciStep('columns');
  } catch (e) { if (req === CI_REQ) msg.textContent = e.message; }
}
function ciColumnsDraw() {
  const s = CI_IMP, cols = s.table[s.header].map((_, i) => i), name = i => esc(ciHeading(s.table, s.header, i)), used = Object.values(s.columns);
  const cls = i => used.includes(i) ? ' class="used"' : '';
  $('#ci-s-rest').innerHTML = `<p class="ci-note">${s.known ? `These are the columns picked for ${esc(s.customer)} last time.` : 'The app guessed from the headings, so check each one. It remembers your answer for this customer.'}</p>
    <div class="ci-fields"><label class="f">Headings are in<select class="i" onchange="CI_IMP.header = +this.value; ciColumnsDraw()">${s.table.slice(0, 30).map((r, i) =>
      `<option value="${i}" ${i === s.header ? 'selected' : ''}>Row ${i + 1}: ${esc(r.filter(Boolean).slice(0, 4).join(', ').slice(0, 60))}</option>`).join('')}</select></label>
      ${CI_FIELDS.map(([f, label]) => `<label class="f">${label}${f === 'upc' ? ' (required)' : ''}<select class="i" data-f="${f}" onchange="ciPick('${f}', this.value)"><option value="">Not in the file</option>${cols.map(i =>
        `<option value="${i}" ${i === s.columns[f] ? 'selected' : ''}>${name(i)}</option>`).join('')}</select></label>`).join('')}</div>
    <div class="ci-prev" tabindex="0" role="region" aria-label="First lines of the file"><table><thead><tr>${cols.map(i => `<th${cls(i)}>${name(i)}</th>`).join('')}</tr></thead>
      <tbody>${s.table.slice(s.header + 1, s.header + 7).map(r => `<tr>${cols.map(i => `<td${cls(i)}>${esc(r[i])}</td>`).join('')}</tr>`).join('')}</tbody></table></div>`;
}
function ciPick(f, v) {
  if (v === '') delete CI_IMP.columns[f]; else CI_IMP.columns[f] = +v;
  $('#ci-msg').textContent = ''; ciColumnsDraw(); $(`#ci-s-rest [data-f=${f}]`).focus();
}
async function ciCheck() {
  const s = CI_IMP, p = ciProblem(s.columns), go = $('#ci-go'); if (p) return $('#ci-msg').textContent = p;
  go.disabled = true; $('#ci-msg').textContent = '';
  try { s.rows = ciLines(s.table, s.header, s.columns); s.check = await api('/api/customer-items/check', {method: 'POST', body: {customer: s.customer, rows: s.rows}}); if (s === CI_IMP) ciStep('check'); }
  catch (e) { $('#ci-msg').textContent = e.message; go.disabled = false; }
}
function ciCheckDraw() {
  const s = CI_IMP, c = s.check, was = (w, i) => Object.entries(w).map(([f, v]) => `${CI_FIELDS.find(x => x[0] === f)[1]}: ${esc(v || 'blank')} → <b>${esc(i[f])}</b>`).join(', ');
  const sec = (title, rows, open, bad) => rows.length ? `<details class="ci-sec${bad ? ' bad' : ''}" ${open ? 'open' : ''}><summary>${title}</summary><div class="in"><table class="sertable"><tbody>${rows.slice(0, 200).join('')}</tbody></table>${
    rows.length > 200 ? `<p class="ci-note" style="margin:6px 0 0">And ${fmt(rows.length - 200)} more.</p>` : ''}</div></details>` : '';
  const line = i => `<tr><td class="data nw">${esc(i.upc)}</td><td>${esc(i.description)}</td><td>${esc([i.label_size, i.inlay, i.part_number].filter(Boolean).join(', '))}</td><td>${esc([i.template, i.proof].filter(Boolean).join(', '))}</td></tr>`;
  const total = c.add.length + c.change.length + c.same;
  $('#ci-s-rest').innerHTML = `<div class="ci-sum"><b>${esc(c.customer)}</b><span>${fmt(c.add.length)} new</span><span>${fmt(c.change.length)} changed</span><span>${fmt(c.same)} the same</span></div>`
    + sec(`${ciCount(c.problems.length, 'line')} can't be used and will be left out`, c.problems.map(p => `<tr><td class="data nw">${esc(p.upc || '')}</td><td>${esc(p.description)}</td><td>${esc(p.why)}</td></tr>`), true, true)
    + sec(ciCount(c.change.length, 'changed item'), c.change.map(x => `<tr><td class="data nw">${esc(x.item.upc)}</td><td>${esc(x.item.description)}</td><td>${was(x.was, x.item)}</td></tr>`), true)
    + sec(ciCount(c.add.length, 'new item'), c.add.map(line), !c.change.length)
    + (c.zeros ? `<p class="ci-note">${ciCount(c.zeros, 'UPC')} had 11 digits. The 0 that Excel drops from the front was put back.</p>` : '')
    + (c.unknown_codes.length ? `<p class="ci-note">Not on the stock list: ${c.unknown_codes.slice(0, 12).map(esc).join(', ')}${c.unknown_codes.length > 12 ? ` and ${fmt(c.unknown_codes.length - 12)} more` : ''}. They are saved anyway. If these are the customer's own numbers, go back and set Item code to Not in the file.</p>` : '')
    + (c.absent.length ? `<label class="ck" style="display:flex;gap:8px;font-size:13.5px;margin-bottom:8px"><input type="checkbox" ${s.drop ? 'checked' : ''} onchange="CI_IMP.drop = this.checked"> Also remove the ${ciCount(c.absent.length, 'item')} on the list now that ${c.absent.length === 1 ? "isn't" : "aren't"} in this file</label>`
      + sec(`${ciCount(c.absent.length, 'item')} not in this file`, c.absent.map(i => `<tr><td class="data nw">${esc(i.upc)}</td><td>${esc(i.description)}</td></tr>`)) : '');
  $('#ci-go').textContent = `Save ${ciCount(total, 'item')}`; $('#ci-go').disabled = !total;
  if (!total) $('#ci-msg').textContent = 'No line can be used. Go back and check the UPC column.';
}
async function ciSave() {
  const s = CI_IMP, go = $('#ci-go'), head = i => s.table[s.header][i]; go.disabled = true; $('#ci-msg').textContent = '';
  try {
    const d = await ciSend('/api/customer-items/import', 'POST', {customer: s.customer, rows: s.rows, file_name: s.name, remove_absent: s.drop,
      columns: Object.fromEntries(Object.entries(s.columns).map(([f, i]) => [f, head(i)]))}, 'Who is importing this list?',
      r => `${r.customer}: ${fmt(r.added)} added, ${fmt(r.changed)} changed${r.removed ? `, ${fmt(r.removed)} removed` : ''}`);
    if (d) { closeOv('ov-ci'); if (!$('#ov-new').classList.contains('on')) ciOpen(d.customer); }
  } catch (e) { $('#ci-msg').textContent = e.message; } finally { go.disabled = false; }
}
$('#ci-file').addEventListener('change', e => { const f = e.target.files[0]; e.target.value = ''; if (f) ciRead(f.name, f); });
$('#ci-text').addEventListener('paste', e => { const t = e.clipboardData.getData('text/plain'); if (t.trim()) { e.preventDefault(); ciRead('the pasted rows', null, t); } });
/* The whole window takes the file, so one that misses the box doesn't replace the page. */
['dragover', 'drop', 'dragleave'].forEach(ev => $('#ov-ci').addEventListener(ev, e => {
  $('#ci-drop').classList.toggle('over', ev === 'dragover'); if (ev === 'dragleave') return;
  e.preventDefault(); const f = ev === 'drop' && !$('#ci-s-file').hidden && e.dataTransfer.files[0]; if (f) ciRead(f.name, f);
}));

/* one customer's list */
async function ciOpen(customer) {
  let d; try { d = (await api('/api/customer-items?customer=' + encodeURIComponent(customer))).list; } catch (e) { return toast(e.message, true); }
  if (!d) { closeOv('ov-cl'); return ciLoad(); }
  if (!CI_OPEN || CI_OPEN.customer !== d.customer || !$('#ov-cl').classList.contains('on')) $('#cl-q').value = '';
  CI_OPEN = d; $('#cl-title').textContent = `${d.customer}, ${ciCount(d.items.length, 'item')}`; ciListDraw(); openOv('ov-cl');
}
function ciListDraw() {
  const q = $('#cl-q').value.trim().toLowerCase(), lack = $('#cl-lack').checked;
  const hit = CI_OPEN.items.map((i, n) => [i, n]).filter(([i]) => (!lack || i.missing.length) && (!q || [i.upc, i.description, i.label_size, i.inlay, i.part_number, i.template, i.proof].join(' ').toLowerCase().includes(q)));
  $('#cl-out').innerHTML = hit.length ? `<table class="sertable"><thead><tr><th>Item</th><th>Size and inlay</th><th>Template and proof</th><th></th><th></th></tr></thead><tbody>${hit.slice(0, 300).map(([i, n]) =>
    `<tr><td>${esc(i.description || 'No description')}<small class="data">${esc(i.upc)}</small></td><td>${esc([i.label_size, i.inlay].filter(Boolean).join(', '))}<small>${esc(i.part_number)}</small></td>
     <td>${esc(i.template)}<small>${esc(i.proof)}</small></td><td>${i.missing.length ? i.missing.map(m => `<span class="ci-tag">${esc(m)}</span>`).join(' ') : '<span class="ci-tag ok">Has proof and template</span>'}</td>
     <td class="nw"><button class="btn sm" onclick="ciEdit(CI_OPEN.items[${n}])" aria-label="Edit ${esc(i.upc)}">Edit</button> <button class="btn sm quiet" onclick="ciRemove(CI_OPEN.items[${n}])" aria-label="Remove ${esc(i.upc)}">Remove</button></td></tr>`).join('')}</tbody></table>${
    hit.length > 300 ? `<p class="ci-note" style="margin-top:8px">Showing 300 of ${fmt(hit.length)}. Search to find the rest.</p>` : ''}` : '<div class="empty">No item matches.</div>';
}
/* item: one of the list, or {customer, ...} without an id to add it. */
function ciEdit(item) {
  CI_EDIT = item; $('#ce-title').textContent = item.id ? 'Edit item' : `Add an item to ${item.customer}'s list`; $('#ce-msg').textContent = '';
  CI_FIELDS.forEach(([f]) => { $('#ce-' + f).value = item[f] || ''; });
  openOv('ov-ce'); setTimeout(() => $(item.upc ? '#ce-description' : '#ce-upc').focus(), 30);
}
async function ciEditSave(btn) {
  const body = Object.fromEntries(CI_FIELDS.map(([f]) => [f, $('#ce-' + f).value])), id = CI_EDIT.id; btn.disabled = true; $('#ce-msg').textContent = '';
  try {
    if (await ciSend('/api/customer-items' + (id ? '/' + id : ''), id ? 'PATCH' : 'POST', {...body, customer: CI_EDIT.customer}, id ? 'Who is changing this item?' : 'Who is adding this item?', 'Item saved')) {
      closeOv('ov-ce'); if ($('#ov-cl').classList.contains('on')) ciOpen(CI_OPEN.customer);
    }
  } catch (e) { $('#ce-msg').textContent = e.message; } finally { btn.disabled = false; }
}
async function ciRemove(item) {
  if (!await ask({title: `Remove ${item.upc} from the list?`, text: "Jobs, proofs and templates don't change.", ok: 'Remove item', danger: true})) return;
  try { if (await ciSend('/api/customer-items/' + item.id, 'DELETE', {}, 'Who is removing this item?', 'Item removed')) ciOpen(CI_OPEN.customer); } catch (e) { toast(e.message, true); }
}

/* ───────────── New job ───────────── */
let N_ITEMS = null, N_ITEM = null, N_ITEM_FILLED = {}, N_ITEMS_REQ = 0;   // the customer's list, the item of the UPC typed, what the list filled in
function njItemsReset() { N_ITEMS_REQ++; N_ITEMS = N_ITEM = null; N_ITEM_FILLED = {}; $('#n-item').value = ''; njItemsDraw(); njItemSay(); }
function njItemsDraw() {
  $('#n-item-wrap').hidden = !N_ITEMS; if (!N_ITEMS) return;
  $('#n-item-hint').textContent = `${ciCount(N_ITEMS.items.length, 'item')}. Pick one to fill in the job.`;
  $('#dl-items').innerHTML = N_ITEMS.items.map(i => `<option value="${esc(ciOption(i))}"${i.label_size ? ` label="${esc(i.label_size)}"` : ''}>`).join('');
}
async function njItemsLoad() {
  const req = ++N_ITEMS_REQ, customer = N('customer').value.trim(); let list = null, bad = '';
  if (customer) try { list = (await api('/api/customer-items?customer=' + encodeURIComponent(customer))).list; } catch (e) { bad = e.message; }
  if (req !== N_ITEMS_REQ) return;
  if (!list || !N_ITEMS || list.customer !== N_ITEMS.customer) $('#n-item').value = '';
  N_ITEMS = list; njItemsDraw(); njItemCheck();
  if (bad) $('#n-list-msg').textContent = `This customer's item list couldn't be checked: ${bad}`;
}
/* What the app put in a field itself, from this list or from the stock list, may be replaced. What a person typed may not. */
const njOurs = () => Object.fromEntries(Object.keys(CI_FILL).map(k => [k, [N_ITEM_FILLED[k], N_STOCK_FILLED[k]].filter(Boolean)]));
function njItemFill(item, picked) {
  const cur = Object.fromEntries(Object.keys(CI_FILL).map(k => [k, N(k).value])), ours = njOurs();
  if (!item) Object.keys(ours).forEach(k => { ours[k] = N_ITEM_FILLED[k] ? [N_ITEM_FILLED[k]] : []; if (!ours[k].length) delete cur[k]; });
  const {set} = ciFill(item, cur, ours, picked);
  Object.entries(set).forEach(([k, v]) => { N(k).value = v; N_ITEM_FILLED[k] = v; if (NJ_LABELS[k]) njClear(k); });
  if (Object.keys(set).length) { updateSummary(); ribbonPreview('n'); runMatch(); njProofLoad(); if ('part' in set || N('part').value) checkStock(); }
}
/* The UPC or the list changed: fill in from the UPC's item, or take out what another item left behind. */
function njItemCheck() {
  const upc = N('upc').value.trim(), typing = upc && upcProblem(upc);
  if (typing) { njItemSay(); return; }
  const was = N_ITEM; N_ITEM = N_ITEMS && upc ? ciFind(N_ITEMS.items, upc).item : null;
  if (N_ITEM || was) njItemFill(N_ITEM, false);
  $('#n-item').value = N_ITEM ? ciOption(N_ITEM) : '';
  njItemSay();
}
function njItemPick() {
  const i = N_ITEMS && N_ITEMS.items.find(x => ciOption(x) === $('#n-item').value); if (!i) return;
  if (N_TYPE !== 'standard') { N_AUTO_SPECIAL = false; setJobType('standard'); }
  N('upc').value = i.upc; njClear('upc'); N_ITEM = i; N_JPICK = null; N_JNONE = false;
  njItemFill(i, true); checkNewUpc(); runMatch(); njProofLoad();
}
function njItemSay() {
  const box = $('#n-list-msg'), upc = N('upc').value.trim(); box.innerHTML = '';
  if (!N_ITEMS || !upc || upcProblem(upc)) return;
  const who = esc(N_ITEMS.customer), i = N_ITEM;
  if (!i) {
    const c = ciFind(N_ITEMS.items, upc).inCase;
    box.innerHTML = c ? `A case of ${esc(c.description || c.upc)}, which is on ${who}'s item list.`
      : `<span class="off">This UPC is not on ${who}'s item list (${ciCount(N_ITEMS.items.length, 'item')}).</span> Check the number. <a onclick="njItemAdd()">Add it to the list</a>`;
    return;
  }
  const names = {title: 'description', size: 'label size', inlay: 'inlay', part: 'item code'}, {differs} = ciFill(i, Object.fromEntries(Object.keys(CI_FILL).map(k => [k, N(k).value])), {}, false);
  const l = N_UPC_INFO && N_UPC_INFO.last_job, then = l ? [[l.label_size, i.label_size], [l.inlay_type, i.inlay]].filter(([a, b]) => a && b && !ciSame(a, b)).map(([a]) => a) : [];
  box.innerHTML = `On ${who}'s item list.` + (differs.length ? ` <span class="off">The list has ${differs.map(k => `${names[k]} ${esc(i[CI_FILL[k]])}`).join(', ')}.</span> <a onclick="njItemFill(N_ITEM, true);njItemSay()">Use the list's</a>` : '')
    + (then.length ? ` <span class="off">The last job for this UPC ran ${esc(then.join(', '))}. Check which is right.</span>` : '');
}
function njItemAdd() {
  ciEdit({customer: N_ITEMS.customer, upc: N('upc').value.trim(), description: N('title').value.trim(), label_size: N('size').value.trim(), inlay: N('inlay').value.trim(), part_number: N('part').value.trim()});
}
N('customer').addEventListener('input', debounce(njItemsLoad, 300));
$('#n-item').addEventListener('change', njItemPick);
Object.keys(CI_FILL).forEach(k => ['input', 'change'].forEach(ev => N(k).addEventListener(ev, njItemSay)));

/* ───────────── Batch add ───────────── */
/* The UPCs of the customers typed in Batch add, looked up once each: {customer in lower case: {customer, items} or null}. */
const BT_ITEMS = {};
async function batchAskItems(rows) {
  const todo = [...new Set(rows.filter(r => r.o && r.o.customer && r.o.upc).map(r => r.o.customer.toLowerCase()))].filter(c => !(c in BT_ITEMS));
  if (!todo.length) return;
  todo.forEach(c => { BT_ITEMS[c] = null; });
  await Promise.all(todo.map(c => api('/api/customer-items?customer=' + encodeURIComponent(c)).then(d => { BT_ITEMS[c] = d.list; }, () => { delete BT_ITEMS[c]; })));
  if (todo.some(c => BT_ITEMS[c]) && $('#ov-batch').classList.contains('on')) validateBatch();
}
/* The warning for a row, or ''. */
function batchItemWarn(o) {
  const l = BT_ITEMS[(o.customer || '').toLowerCase()]; if (!l || !o.upc || upcProblem(o.upc)) return '';
  const {item, inCase} = ciFind(l.items, o.upc);
  return item || inCase ? '' : `This UPC is not on ${l.customer}'s item list`;
}
