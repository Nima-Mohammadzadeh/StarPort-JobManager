/* Proof Library integration for the Label Spec Builder (V2.23).
 *
 * Loaded after the builder's own scripts. It adds three things and changes nothing else:
 *  1. Start a spec from a proof: label_spec_builder.html#pl=1&customer=..&item=..&size=4 x 2 in&type=UPC
 *  2. "Proof template data" on the proof sheet: an .xfdf file whose field names match the
 *     fillable Proof Template, so Acrobat can fill the proof in one step (Prepare Form > Import Data).
 *  3. When the page is served by the Proof Library host, Save spec writes to the host's shared
 *     _Label_Specs folder, so every encoding-room PC sees the same specs without picking a folder.
 *  4. (V2.24) A "Proof Library" section on the proof sheet: the extra proof details (printer settings,
 *     Replaces Proof ID, production notes), a check of what the proof is still missing, and
 *     "Send to Proof Library", which puts the finished proof on hold in the library until the
 *     customer approves it. The builder then shows what the library did with it.
 */
(() => {
  "use strict";
  const $ = id => document.getElementById(id);
  const APP = "Label Spec Builder";
  const API = "/label-spec/api/specs";
  const onHost = /^https?:$/.test(location.protocol);

  /* ---------- 1. start a spec from a proof record ---------- */
  const SIZE_RE = /(\d+(?:\.\d+)?)\s*(?:["″]|in(?:ch(?:es)?)?|mm|cm)?\s*[x×]\s*(\d+(?:\.\d+)?)\s*(mm|cm|in(?:ch(?:es)?)?|["″])?/i;
  function parseSize(text) {
    const m = SIZE_RE.exec(String(text || ""));
    if (!m) return null;
    let w = +m[1], h = +m[2];
    const u = (m[3] || "in").toLowerCase();
    const f = u === "mm" ? 1 / 25.4 : u === "cm" ? 1 / 2.54 : 1;
    w *= f; h *= f;
    return w > 0 && h > 0 && w < 20 && h < 20 ? { w: +w.toFixed(3), h: +h.toFixed(3) } : null;
  }
  function sizeLetter(sz) {
    const near = (a, b) => Math.abs(a - b) <= 0.03;
    const hit = SIZES.find(s => !s.custom && near(s.w, sz.w) && near(s.h, sz.h));
    return hit ? hit.k : null;
  }
  function prefillFromHash() {
    const raw = location.hash.replace(/^#/, "");
    if (!raw) return;
    const p = new URLSearchParams(raw);
    if (p.get("pl") !== "1") return;
    try { history.replaceState(null, "", location.pathname + location.search); } catch (e) {}
    /* Proof Library links to the spec a held proof was made from */
    if (p.get("open")) { pendingOpen = p.get("open"); if (hostReady) openPending(); return; }
    /* keep anything unsaved on this computer before starting the new spec */
    let kept = false;
    try { if (isDirty()) kept = saveJob(true); } catch (e) {}
    newJob();
    const s = getState();
    const v = k => (p.get(k) || "").trim().slice(0, 200);
    if (v("customer")) s.fields.customer = v("customer");
    if (v("desc")) s.fields.desc = v("desc");
    const item = v("item"), digits = item.replace(/\D/g, "");
    if (item) {
      if ((v("type").toUpperCase() === "UPC" || /^\d{11,14}$/.test(item)) && digits.length >= 11 && digits.length <= 14) s.fields.upc = digits;
      else s.fields.item = item;
    }
    if (v("ref")) s.fields.ref = v("ref");
    /* started from a proof in the library: the new proof replaces it */
    s.pl = { replaces: /^PF-[0-9A-F]{16}$/i.test(v("proof")) ? v("proof").toUpperCase() : "" };
    const sz = parseSize(v("size"));
    let note = "";
    if (sz) {
      const k = sizeLetter(sz);
      if (k) { s.size = k; s.fields.cw = ""; s.fields.ch = ""; }
      else { s.size = "C"; s.fields.cw = String(sz.w); s.fields.ch = String(sz.h); note = ` ${sz.w} x ${sz.h} in is not a standard size, so it is set up as a custom size.`; }
    } else if (v("size")) note = ` Label size "${v("size")}" was not understood, so pick the size.`;
    setState(s);
    /* setState restores the blank job's inlay, so set the inlay, EPC mark and layout for the new size */
    try { applySizeDefaults(); if (st.v) setShow(PRESETS(st.size, st.v)); } catch (e) {}
    render();
    savedSnap = null;
    refreshSaveState();
    flash(`Started a new spec from proof ${v("proof") || "details"}.${note}${kept ? " Your previous unsaved spec was saved on this computer." : ""}`);
    if (s.pl.replaces) loadReplaced(s.pl.replaces, true);
  }

  /* ---------- 2. proof template data (XFDF for the fillable Proof Template) ---------- */
  const xml = t => String(t == null ? "" : t).replace(/[&<>"']/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&apos;" })[c]);
  const fmtIn = n => String(+(+n).toFixed(3));
  function usDate(iso) { const m = /^(\d{4})-(\d{2})-(\d{2})$/.exec(iso || ""); return m ? `${m[2]}/${m[3]}/${m[1]}` : ""; }
  /* Field names are the exact AcroForm names in templates/Proof_Template.pdf. */
  function templateFields(L) {
    L = L || lastSpec || {};
    const printed = L.printed || {};
    const shows = [printed.description && "Description", printed.itemNumber && "Item number", printed.upcNumber && "UPC number", printed.barcode && "Barcode"].filter(Boolean);
    return {
      "Customer": L.customer || "",
      "Part Description": L.description || "",
      "UPC or Item Number": L.upc || L.itemNumber || "",
      "Label Size": L.sizeIn ? `${fmtIn(L.sizeIn[0])} x ${fmtIn(L.sizeIn[1])} in` : "",
      "PO": L.reference || "",
      "Inlay": L.inlay || "",
      "Barcode Type": L.barcode ? L.barcode.type : "None",
      "Encoding Scheme": L.scheme || "",
      "Human Readable": shows.join(", "),
      "Starting Serial": L.startingSerial || "",
      "Item Type": L.upc && L.productNumberType ? "UPC" : (L.itemNumber || L.upc ? "Non-UPC" : ""),
      "Approved By": ($("apname") && $("apname").value.trim()) || "",
      "Approval Date": usDate($("apdate") && $("apdate").value),
      ...plFields(L)
    };
  }
  /* V2.24: the proof details that the label layout itself does not hold */
  function plFields(L) {
    const val = id => ($(id) && $(id).value.trim()) || "";
    const out = {};
    for (const [name, id] of PL_INPUTS) if (val(id)) out[name] = val(id);
    if (val("pl-type")) out["Item Type"] = val("pl-type");
    if (L && L.notes) out["Production Notes"] = L.notes;
    return out;
  }
  function xfdf(fields) {
    const body = Object.entries(fields).filter(([, v]) => v !== "").map(([k, v]) => `    <field name="${xml(k)}"><value>${xml(v)}</value></field>`).join("\n");
    return `<?xml version="1.0" encoding="UTF-8"?>\n<xfdf xmlns="http://ns.adobe.com/xfdf/" xml:space="preserve">\n  <f href="Proof_Template.pdf"/>\n  <fields>\n${body}\n  </fields>\n</xfdf>\n`;
  }
  async function downloadTemplateData() {
    render();
    const L = lastSpec;
    const name = safeName(["proof_data", L.customer, L.reference, `${L.layout}-${L.revision}`].filter(Boolean).join("_")) + ".xfdf";
    const r = await download(name, xfdf(templateFields(L)), "application/vnd.adobe.xfdf");
    flash(dlMsg(r, name, " In Acrobat open the Proof Template, then Prepare Form > More > Import Data and pick this file."));
  }
  function addTemplateButton() {
    const bar = document.querySelector("#proofpanel .actions");
    if (!bar || $("pl-xfdf")) return;
    const b = document.createElement("button");
    b.type = "button"; b.className = "btn"; b.id = "pl-xfdf";
    b.textContent = "Proof template data";
    b.title = "Download the field values for the fillable Proof Template (Acrobat: Prepare Form > Import Data)";
    b.addEventListener("click", downloadTemplateData);
    bar.insertBefore(b, $("printproof"));
  }

  /* On the host the template can be filled directly: one click gives a PDF ready to finish in Acrobat. */
  async function downloadFilledTemplate() {
    render();
    const L = lastSpec;
    const name = safeName(["proof", L.customer, L.reference, `${L.layout}-${L.revision}`].filter(Boolean).join("_")) + ".pdf";
    try {
      const body = { fields: templateFields(L), epc_hex: L.encoding ? L.encoding.firstHex : "", label_png: await labelPng() };
      const r = await fetch("/label-spec/proof-template.pdf", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });
      if (!r.ok) throw new Error(await r.text());
      const blob = await r.blob(), href = URL.createObjectURL(blob), a = document.createElement("a");
      a.href = href; a.download = name; document.body.appendChild(a); a.click(); a.remove();
      setTimeout(() => URL.revokeObjectURL(href), 4000);
      flash(`Saved ${name}. Open it in Acrobat to add photos, printer settings and the signature.`);
    } catch (e) { flash("Couldn't fill the Proof Template on the host. Use Proof template data instead."); }
  }
  /* V3.3: bundled fonts (app/web/fonts) as data: URLs, so the label image below draws them too. */
  const fontData = {};
  async function fontFaces(svg) {
    if (!/Bogle/.test(svg)) return "";
    const faces = [["Bogle", "Regular", "400", "normal"], ["Bogle", "RegularItalic", "400", "italic"], ["Bogle", "Bold", "700", "normal"],
      ["Bogle", "BoldItalic", "700", "italic"], ["Bogle", "Black", "900", "normal"], ["Bogle", "BlackItalic", "900", "italic"],
      ["Bogle Black", "Black", "100 1000", "normal"], ["Bogle Black", "BlackItalic", "100 1000", "italic"]];
    let css = "";
    for (const [fam, file, weight, style] of faces) {
      if (fam === "Bogle Black" ? !/Bogle Black/.test(svg) : !/(^|[^-])Bogle(?! Black)/.test(svg)) continue;
      if (!(file in fontData)) {
        try {
          const r = await fetch("/web/fonts/Bogle-" + file + ".otf"); if (!r.ok) throw new Error();
          const bytes = new Uint8Array(await r.arrayBuffer()); let bin = "";
          for (let i = 0; i < bytes.length; i += 32768) bin += String.fromCharCode.apply(null, bytes.subarray(i, i + 32768));
          fontData[file] = btoa(bin);
        } catch (e) { fontData[file] = ""; }
      }
      if (fontData[file]) css += `@font-face{font-family:'${fam}';src:url(data:font/otf;base64,${fontData[file]}) format('opentype');font-weight:${weight};font-style:${style}}`;
    }
    return css ? `<defs><style>${css}</style></defs>` : "";
  }
  /* The true-size label preview at 300 dpi, for the template's Label Snippet box. */
  async function labelPng() {
    const faces = lastSVG ? await fontFaces(lastSVG) : "";
    return new Promise(res => {
      try {
        if (!lastSVG || !lastSpec || !lastSpec.sizeIn) return res("");
        const dpi = 300, w = Math.round(lastSpec.sizeIn[0] * dpi), h = Math.round(lastSpec.sizeIn[1] * dpi);
        let svg = lastSVG.replace(/width="[^"]*in" height="[^"]*in"/, `width="${w}" height="${h}"`);
        if (faces) svg = svg.replace(/(<svg\b[^>]*>)/, "$1" + faces);
        const img = new Image();
        img.onload = () => { try { const c = document.createElement("canvas"); c.width = w; c.height = h; const g = c.getContext("2d"); g.fillStyle = "#fff"; g.fillRect(0, 0, w, h); g.drawImage(img, 0, 0, w, h); res(c.toDataURL("image/png")); } catch (e) { res(""); } };
        img.onerror = () => res("");
        img.src = "data:image/svg+xml;charset=utf-8," + encodeURIComponent(svg);
      } catch (e) { res(""); }
    });
  }
  async function addFilledTemplateButton() {
    try {
      const r = await fetch("/label-spec/proof-template.json", { cache: "no-store" });
      if (!r.ok || !(await r.json()).available) return;
    } catch (e) { return; }
    const bar = document.querySelector("#proofpanel .actions");
    if (!bar || $("pl-pdf")) return;
    const b = document.createElement("button");
    b.type = "button"; b.className = "btn"; b.id = "pl-pdf";
    b.textContent = "Filled proof template (PDF)";
    b.title = "Download the fillable Proof Template with this spec filled in";
    b.addEventListener("click", downloadFilledTemplate);
    bar.insertBefore(b, $("pl-xfdf") || $("printproof"));
  }

  /* ---------- 3. shared specs on the Proof Library host ---------- */
  const notAllowed = msg => { try { return new DOMException(msg, "NotAllowedError"); } catch (e) { const x = new Error(msg); x.name = "NotAllowedError"; return x; } };
  const notFound = msg => { try { return new DOMException(msg, "NotFoundError"); } catch (e) { const x = new Error(msg); x.name = "NotFoundError"; return x; } };
  const url = name => API + "/" + encodeURIComponent(name);
  let listed = new Map();
  const fileOf = (name, c) => ({ name, lastModified: c.mod, size: c.text.length, text: async () => c.text });
  function handle(name, fromList) {
    return {
      kind: "file", name,
      async getFile() {
        if (fromList && listed.has(name)) return fileOf(name, listed.get(name));
        const r = await fetch(url(name), { cache: "no-store" });
        if (r.status === 404) throw notFound(name);
        if (!r.ok) throw notAllowed(await r.text());
        const c = { mod: +r.headers.get("X-Modified-Ms") || Date.now(), text: await r.text() };
        listed.set(name, c);
        return fileOf(name, c);
      },
      async createWritable() {
        let buf = "";
        return {
          async write(s) { buf += String(s); },
          async close() {
            const r = await fetch(url(name), { method: "PUT", headers: { "Content-Type": "application/json" }, body: buf });
            if (!r.ok) throw notAllowed(await r.text());
            const j = await r.json();
            listed.set(name, { mod: j.mod, text: buf });
          }
        };
      }
    };
  }
  const HOST_DIR = {
    kind: "directory", name: "Proof Library shared Label Specs", proofLibraryHost: true,
    async *entries() {
      const r = await fetch(API, { cache: "no-store" });
      if (!r.ok) throw notAllowed(await r.text());
      const j = await r.json();
      listed = new Map(j.specs.map(s => [s.name, { mod: s.mod, text: s.text }]));
      for (const n of listed.keys()) yield [n, handle(n, true)];
    },
    async getFileHandle(name) { return handle(name, false); },
    async removeEntry(name) {
      const r = await fetch(url(name), { method: "DELETE" });
      if (!r.ok && r.status !== 404) throw notAllowed(await r.text());
      listed.delete(name);
    },
    async queryPermission() { return "granted"; },
    async requestPermission() { return "granted"; }
  };
  function installHost(folderLabel) {
    HOST_DIR.name = folderLabel || HOST_DIR.name;
    const origLoad = window.loadFolder;
    /* a folder this browser remembered from elsewhere never replaces the host folder */
    window.loadFolder = async function () { DIR = HOST_DIR; return origLoad.apply(this, arguments); };
    window.pickFolder = async function () { $("jobmsg").textContent = "Specs are saved on the Proof Library host, so there is no folder to pick here."; };
    window.forgetFolder = async function () {};
    window.renderFolderBar = function () {
      const fb = $("folderbar");
      fb.className = "folderbar" + (dirOK ? "" : " warn");
      fb.innerHTML = dirOK
        ? `<div class="fbtext">Saving to the Proof Library host &middot; <b>${esc(HOST_DIR.name)}</b> &middot; ${FJOBS.length} spec${FJOBS.length === 1 ? "" : "s"}<small>Everyone using the Proof Library host sees these specs. Deleted specs are kept in a _Deleted folder on the host.</small></div><button type="button" class="btn" data-fb="refresh">Refresh</button>`
        : `<div class="fbtext">Can't reach the Proof Library host's Label Specs folder.<small>Specs save on this computer until it is back.</small></div><button type="button" class="btn primary" data-fb="reconnect">Try again</button>`;
    };
    DIR = HOST_DIR; dirOK = true; VIEW = "folder";
    return loadFolder().then(() => { if (!$("jobsview").hidden) renderJobs(); });
  }
  function addHomeLink() {
    const bar = document.querySelector("header .hbtns");
    if (!bar || $("pl-home") || window.top !== window.self) return;  // inside the V2.25 workspace the tabs do this
    const a = document.createElement("a");
    a.id = "pl-home"; a.className = "btn"; a.href = "/proofs/"; a.textContent = "Proofs";
    a.title = "Back to Proof Search";
    a.style.textDecoration = "none"; a.style.color = "var(--ink)";
    bar.insertBefore(a, bar.firstChild);
  }
  let pendingOpen = "", hostReady = false;
  function openPending() {
    const name = pendingOpen; pendingOpen = "";
    if (!name) return;
    const j = FJOBS.find(x => x.file === name);
    if (j) openFolderSpec(j); else flash(`Couldn't find the spec ${name} in the shared Label Specs.`);
  }
  async function hostSetup() {
    if (!onHost) { enableHandoff(false); return; }
    addHomeLink();
    addFilledTemplateButton();
    try {
      const r = await fetch("/label-spec/proof-template.json", { cache: "no-store" });
      enableHandoff(r.ok && !!(await r.json()).handoff);
    } catch (e) { enableHandoff(false); }
    try {
      const r = await fetch(API + "?probe=1", { cache: "no-store" });
      if (r.ok) {
        const j = await r.json();
        if (j && j.app === APP) await installHost(j.folder);
      }
    } catch (e) {}
    hostReady = true;
    openPending();
  }

  /* ---------- 4. Proof Library: extra proof details, completeness and sending ---------- */
  const JOBS_API = "/label-spec/api/jobs", LIB_API = "/label-spec/api/library";
  /* [template field, input id, label, hint, pick list, text for the blank choice] */
  const PL_INPUTS = [
    ["Replaces Proof ID", "pl-replaces", "Replaces Proof ID", "PF-... of the proof this one updates. Blank for a new item."],
    ["Font Type and Size", "pl-font", "Font type and size", "e.g. Arial 8 pt"],
    ["Print", "pl-print", "Print", "e.g. Thermal transfer, 1 color"],
    ["Print Color", "pl-color", "Print color (colored ribbon)", "", ["", "Blue", "Silver", "Gold", "Red", "White"]],
    ["Printer Speed", "pl-speed", "Printer speed", "e.g. 4 ips"],
    ["Printer Darkness", "pl-dark", "Printer darkness", "e.g. 18"],
    ["Rewind Orientation", "pl-rewind", "Rewind orientation", "e.g. Out, top first"],
    /* RFID tag lock: same choices as app/label_specs.py LOCK_STATES; passwords are 8 hex digits */
    ["Tag Lock", "pl-lock", "Tag lock", "", ["", "Locked - Permanent", "Locked - Non-permanent", "Unlocked - Permanent", "Unlocked - Non-permanent"], "Not set"],
    ["Kill Password", "pl-kill", "Kill password (8 hex)", "e.g. 00000000"],
    ["Access Password", "pl-access", "Access password (8 hex)", "e.g. 1A2B3C4D"]
  ];
  const HEX_PASSWORDS = ["pl-kill", "pl-access"];
  /* Same lists as app/proof_handoff.py: CORE blocks sending, COMPLETE is what a finished proof shows. */
  const CORE = ["Customer", "UPC or Item Number", "Label Size", "Item Type"];
  const COMPLETE = ["Customer", "Part Description", "UPC or Item Number", "Label Size", "Item Type", "Inlay", "Encoding Scheme",
    "Barcode Type", "Human Readable", "Font Type and Size", "Print", "Printer Speed", "Printer Darkness", "Starting Serial", "Rewind Orientation"];
  const CARRY = { "Font Type and Size": "pl-font", "Print": "pl-print", "Print Color": "pl-color", "Printer Speed": "pl-speed", "Printer Darkness": "pl-dark", "Rewind Orientation": "pl-rewind",
    "Tag Lock": "pl-lock", "Kill Password": "pl-kill", "Access Password": "pl-access" };
  let plJob = "", plSending = false, plLast = null;

  function readPL() {
    const o = { job: plJob };
    for (const [, id] of PL_INPUTS) o[id.slice(3)] = $(id) ? $(id).value.trim() : "";
    o.type = $("pl-type") ? $("pl-type").value : "";
    return o;
  }
  function writePL(o) {
    o = o && typeof o === "object" ? o : {};
    plJob = /^PF-[0-9A-F]{16}$/.test(o.job || "") ? o.job : "";
    for (const [, id] of PL_INPUTS) if ($(id)) $(id).value = String(o[id.slice(3)] || "");
    if ($("pl-type")) $("pl-type").value = ["UPC", "Non-UPC"].includes(o.type) ? o.type : "";
    plLast = null;
    showStatus(null);
    checkLibrary();
    if (plJob) refreshStatus();
  }
  /* The spec file keeps these details next to the label, so a saved spec reopens with them. */
  function wrapState() {
    const get = window.getState, set = window.setState;
    window.getState = function () { const s = get.apply(this, arguments); s.pl = readPL(); return s; };
    window.setState = function (s) { const r = set.apply(this, arguments); writePL(s && s.pl); return r; };
  }
  function restoreDraftPL() {
    try { const d = JSON.parse(localStorage.getItem("lsb.draft.v1") || "null"); if (d && d.state && d.state.pl) writePL(d.state.pl); } catch (e) {}
  }

  function addLibrarySection() {
    const panel = $("proofpanel");
    if (!panel || $("pl-lib")) return;
    const sec = document.createElement("div");
    sec.className = "psec"; sec.id = "pl-lib";
    const inputs = PL_INPUTS.map(([, id, label, hint, opts, blank]) => opts
      ? `<div><label for="${id}">${esc(label)}</label><select id="${id}">${opts.map(o => `<option value="${esc(o)}">${esc(o || blank || "None (standard black ribbon)")}</option>`).join("")}</select></div>`
      : `<div><label for="${id}">${esc(label)}</label><input id="${id}" type="text" autocomplete="off" spellcheck="false" maxlength="${HEX_PASSWORDS.includes(id) ? 11 : 200}" placeholder="${esc(hint)}"></div>`).join("");
    sec.innerHTML = `<h3>Proof Library</h3>
      <div class="hint">Everything here is printed on the proof. Printer settings are copied from the proof being replaced when you leave them blank. Notes from step 2 print as Production Notes.</div>
      <div id="pl-fields" style="display:grid;grid-template-columns:repeat(auto-fill,minmax(210px,1fr));gap:10px 16px;margin-top:10px">
        ${inputs}<div><label for="pl-type">Item type</label><select id="pl-type"><option value="">Work it out from the item</option><option>UPC</option><option>Non-UPC</option></select></div>
      </div>
      <div style="margin-top:8px"><button type="button" class="btn" id="pl-find">Find the current proof for this item</button> <span id="pl-matches"></span></div>
      <div class="hint" id="pl-missing" style="margin-top:10px"></div>
      <div style="margin-top:10px;display:flex;gap:10px;align-items:center;flex-wrap:wrap">
        <button type="button" class="btn primary" id="pl-send" disabled>Send to Proof Library</button>
        <span class="hint" id="pl-status" role="status" style="margin:0"></span></div>`;
    const before = $("msg");
    panel.insertBefore(sec, before || null);
    for (const [, id] of PL_INPUTS) $(id).addEventListener("change", () => { if (id === "pl-replaces") onReplacesChanged(); if (HEX_PASSWORDS.includes(id)) tidyPassword(id); render(); });
    $("pl-type").addEventListener("change", () => render());
    $("pl-send").addEventListener("click", () => sendToLibrary(false));
    $("pl-find").addEventListener("click", findCurrent);
    $("pl-find").disabled = true;
    wrapState();
    restoreDraftPL();
    /* keep the missing-information list current as the label changes */
    const origAfter = window.afterRender;
    if (typeof origAfter === "function") window.afterRender = function () { const r = origAfter.apply(this, arguments); checkLibrary(); return r; };
    checkLibrary();
  }

  /* Kill and access passwords: 8 hex digits, shown upper case ("0x" and spaces are dropped). */
  function tidyPassword(id) {
    const box = $(id), v = box.value.trim().replace(/^0x/i, "").replace(/\s+/g, "").toUpperCase();
    box.value = v;
    const ok = !v || /^[0-9A-F]{8}$/.test(v);
    box.setCustomValidity(ok ? "" : "Use 8 hex digits (0-9, A-F), e.g. 00000000");
    box.title = ok ? "" : "Use 8 hex digits (0-9, A-F), e.g. 00000000";
    box.style.outline = ok ? "" : "2px solid #c62828";
    return ok;
  }
  function badPasswords() {
    return PL_INPUTS.filter(([, id]) => HEX_PASSWORDS.includes(id) && $(id) && !tidyPassword(id)).map(([, , label]) => label.replace(/ \(8 hex\)$/, ""));
  }

  let pendingReplaces = "";
  /* Called once the host says whether it accepts proofs. */
  function enableHandoff(on) {
    const sec = $("pl-lib");
    if (!sec) return;
    sec.dataset.handoff = on ? "1" : "";
    $("pl-send").disabled = !on; $("pl-find").disabled = !on;
    if (!on) {
      $("pl-status").textContent = onHost ? "Sending proofs to the library is turned off on this host."
        : "Open the Label Spec Builder from the Proof Library host (top menu) to send proofs to the library.";
      return;
    }
    if (pendingReplaces) { const p = pendingReplaces; pendingReplaces = ""; loadReplaced(p, true); }
    if (plJob) refreshStatus();
  }
  function missingFields() {
    if (!lastSpec) return { core: CORE.slice(), rest: [] };
    const f = templateFields(lastSpec);
    const miss = COMPLETE.filter(k => !String(f[k] || "").trim());
    const core = miss.filter(k => CORE.includes(k)), rest = miss.filter(k => !CORE.includes(k));
    /* the builder's own review: red items must be fixed, open questions can wait for the customer */
    const sb = $("statusbar");
    if (sb && sb.classList.contains("bad")) core.push(`the ${sb.textContent.replace(/ for review$/, "")} marked for review in Review`);
    for (const name of badPasswords()) core.push(`a ${name.toLowerCase()} of 8 hex digits`);
    if (Array.isArray(lastSpec.waitingOn) && lastSpec.waitingOn.length) rest.push("answers for " + lastSpec.waitingOn.join(", "));
    return { core, rest };
  }
  function checkLibrary() {
    const box = $("pl-missing");
    if (!box) return;
    const m = missingFields();
    box.className = "hint " + (m.core.length ? "bad" : m.rest.length ? "" : "okc");
    box.textContent = m.core.length ? `Needed before it can go to the library: ${m.core.join(", ")}.`
      : m.rest.length ? `Still missing on the proof: ${m.rest.join(", ")}. You can send it now and fill these in later, or fill them in first.`
      : "Everything the proof needs is filled in.";
  }

  async function findCurrent() {
    render();
    const f = templateFields(lastSpec), box = $("pl-matches");
    const item = f["UPC or Item Number"], customer = f["Customer"];
    if (!item && !customer) { box.textContent = "Enter the customer and item first."; return; }
    box.textContent = "Looking in the Proof Library...";
    try {
      const r = await fetch(LIB_API + "?" + new URLSearchParams({ item, customer }), { cache: "no-store" });
      if (!r.ok) throw new Error(await r.text());
      const list = (await r.json()).proofs || [];
      if (!list.length) { box.textContent = "No current proof for this item, so this is a new item. Leave Replaces Proof ID blank."; return; }
      box.innerHTML = "";
      for (const p of list) {
        const b = document.createElement("button");
        b.type = "button"; b.className = "btn"; b.style.margin = "4px 6px 0 0";
        b.textContent = `Replaces ${p.id} · ${p.customer} · ${p.item} · ${p.size}${p.date ? " · " + p.date : ""}`;
        b.addEventListener("click", () => { $("pl-replaces").value = p.id; box.textContent = ""; onReplacesChanged(); render(); });
        box.appendChild(b);
      }
      const n = document.createElement("button");
      n.type = "button"; n.className = "btn"; n.textContent = "New item (replaces nothing)";
      n.addEventListener("click", () => { $("pl-replaces").value = ""; box.textContent = ""; render(); });
      box.appendChild(n);
    } catch (e) { box.textContent = "Couldn't reach the Proof Library."; }
  }
  function onReplacesChanged() {
    const v = $("pl-replaces").value.trim().toUpperCase();
    $("pl-replaces").value = v;
    if (/^PF-[0-9A-F]{16}$/.test(v)) loadReplaced(v, false);
  }
  /* The library sends back the proof being replaced: its type and printer settings fill the blanks. */
  async function loadReplaced(pid, quiet) {
    if (!$("pl-lib") || !$("pl-lib").dataset.handoff) { pendingReplaces = pid; return; }
    try {
      const r = await fetch(LIB_API + "/" + encodeURIComponent(pid), { cache: "no-store" });
      if (!r.ok) { if (!quiet) $("pl-matches").textContent = await r.text(); return; }
      const p = await r.json(), filled = [];
      for (const [name, id] of Object.entries(CARRY)) {
        const v = (p.settings || {})[name];
        if (v && !$(id).value.trim()) { $(id).value = v; filled.push(name.toLowerCase()); }
      }
      if (!$("pl-type").value && p.type) $("pl-type").value = p.type;
      $("pl-matches").textContent = `Replaces ${p.id} (${p.customer}, ${p.item}, ${p.size}).` + (filled.length ? ` Copied ${filled.join(", ")} from it.` : "");
      render();
    } catch (e) {}
  }

  function showStatus(j) {
    const box = $("pl-status");
    if (!box) return;
    plLast = j;
    if (!j) { box.textContent = plJob ? `Sent to the Proof Library as ${plJob}.` : ""; box.className = "hint"; $("pl-send").textContent = "Send to Proof Library"; return; }
    let t = "", cls = "hint";
    if (j.status === "holding") {
      t = `${j.id} is on hold in the Proof Library, waiting for customer approval (version ${j.version}, sent ${j.updated_at}). QA can't see it yet. Sending again updates this proof and keeps its Proof ID.`;
      $("pl-send").textContent = "Send updated proof";
    } else if (j.status === "published") {
      const p = j.published || {};
      t = `${j.id} was approved and published on ${p.at}${p.replaced ? `, replacing ${p.replaced}` : ""}. QA uses it now. Sending again makes a new proof that replaces ${j.id}.`;
      cls = "hint okc"; $("pl-send").textContent = "Send as a new proof";
    } else if (j.status === "cancelled") {
      t = `${j.id} was taken off hold${(j.cancelled || {}).reason ? ": " + j.cancelled.reason : ""}. Sending again makes a new proof.`;
      $("pl-send").textContent = "Send as a new proof";
    }
    box.textContent = t; box.className = cls;
  }
  async function refreshStatus() {
    const pid = plJob;
    if (!pid || !$("pl-lib") || !$("pl-lib").dataset.handoff) return;
    try {
      const r = await fetch(JOBS_API + "/" + encodeURIComponent(pid), { cache: "no-store" });
      if (!r.ok || pid !== plJob) return;
      const j = await r.json();
      /* once published, the next version replaces the proof that was just published */
      if (j.status === "published" && $("pl-replaces").value !== j.id) $("pl-replaces").value = j.id;
      showStatus(j);
    } catch (e) {}
  }

  async function sendToLibrary(confirmSupersede) {
    if (plSending) return;
    if (confirmSupersede !== true) confirmSupersede = false;
    render();
    const m = missingFields();
    if (m.core.length) { checkLibrary(); flash(`Not sent yet. Still needed: ${m.core.join(", ")}.`); return; }
    plSending = true; $("pl-send").disabled = true;
    const box = $("pl-status"); box.className = "hint"; box.textContent = "Making the proof and sending it to the Proof Library...";
    try {
      /* save the spec on the host first, so the library can link back to it */
      if (DIR && DIR.proofLibraryHost && dirOK) { try { await saveSpec(); } catch (e) {} }
      const L = lastSpec;
      const job = plLast && plLast.status !== "holding" ? "" : plJob;
      const body = { fields: templateFields(L), epc_hex: L.encoding ? L.encoding.firstHex : "", label_png: await labelPng(),
        job, spec_name: (typeof curFile === "string" && curFile) || "", confirm_supersede: confirmSupersede };
      const r = await fetch(JOBS_API, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });
      /* V3.4.1: the proof it replaces is for another item. Ask, then send again with the confirmation. */
      if (r.status === 409) {
        const x = await r.json().catch(() => ({}));
        if (x.confirm === "supersede") { askSupersede(x); return; }
      }
      if (!r.ok) throw new Error(await r.text());
      const j = await r.json();
      plJob = j.job.id;
      /* the customer copy: the same PDF that is on hold */
      const bin = atob(j.pdf), bytes = new Uint8Array(bin.length);
      for (let i = 0; i < bin.length; i++) bytes[i] = bin.charCodeAt(i);
      const href = URL.createObjectURL(new Blob([bytes], { type: "application/pdf" })), a = document.createElement("a");
      a.href = href; a.download = safeName(j.file.replace(/\.pdf$/i, "")) + ".pdf"; document.body.appendChild(a); a.click(); a.remove();
      setTimeout(() => URL.revokeObjectURL(href), 4000);
      render();
      if (DIR && DIR.proofLibraryHost && dirOK) { try { await saveSpec(); } catch (e) {} }
      showStatus(j.job);
      flash(`Proof ${plJob} is on hold in the Proof Library and downloaded for the customer. When they approve it, publish it from Proofs on hold.`);
    } catch (e) {
      box.className = "hint bad"; box.textContent = "Not sent: " + (e && e.message ? e.message : "couldn't reach the Proof Library.");
    } finally { plSending = false; $("pl-send").disabled = false; }
  }
  function askSupersede(x) {
    const box = $("pl-status"); box.className = "hint bad"; box.textContent = "";
    const p = document.createElement("span"); p.textContent = "Check before sending: " + x.error + " ";
    const yes = document.createElement("button"); yes.type = "button"; yes.className = "btn primary"; yes.id = "pl-supersede";
    yes.textContent = `Yes, this proof supersedes ${x.replaces}. Send it`;
    yes.addEventListener("click", () => sendToLibrary(true));
    const no = document.createElement("button"); no.type = "button"; no.className = "btn";
    no.textContent = "No, let me fix it";
    no.addEventListener("click", () => { box.className = "hint"; box.textContent = "Not sent. Change Replaces Proof ID or the item, then send again."; });
    const row = document.createElement("div"); row.style.cssText = "display:flex;gap:8px;flex-wrap:wrap;margin-top:8px";
    row.append(yes, no); box.append(p, row);
  }
  setInterval(() => { if (plJob && $("proofpanel") && !$("proofpanel").hidden) refreshStatus(); }, 30000);

  window.ProofLibraryBridge = { parseSize, templateFields, xfdf, HOST_DIR, missingFields, readPL, writePL };
  addTemplateButton();
  addLibrarySection();
  prefillFromHash();
  window.addEventListener("hashchange", prefillFromHash);
  hostSetup();
})();
