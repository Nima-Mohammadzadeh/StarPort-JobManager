/* help-md:start */
const HELP_REF_CARDS = {A: '11.2', B: '11.3', C: '11.4', D: '11.5'};
function mdEsc(v) { return String(v ?? '').replace(/[&<>"']/g, c => ({'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'}[c])); }
/* Cross references in the text become links: WI-ENC-503, section 11.3, Card B. ref(kind, key) gives a page id or ''. */
function mdRefs(html, ref) {
  if (!ref) return html;
  const a = (id, text) => id ? `<a href="#help/${id}" class="xref">${text}</a>` : text;
  return html
    .replace(/\bWI-ENC-(\d{3})\b/g, (m, n) => a(ref('wi', n), m))
    .replace(/\b(sections?) (\d{1,2}(?:\.\d{1,2})?)\b/g, (m, w, n) => w + ' ' + a(ref('page', n), n))
    .replace(/\bCard ([A-D])\b/g, (m, c) => a(ref('page', HELP_REF_CARDS[c]), m));
}
function mdInline(src, ref) {
  const keep = [];
  const put = html => '\u0000' + (keep.push(html) - 1) + '\u0000';
  let s = String(src);
  s = s.replace(/`([^`]+)`/g, (m, c) => put(`<code>${mdEsc(c)}</code>`));
  s = s.replace(/\\([\\`*_\[\]()#|!-])/g, (m, c) => put(mdEsc(c)));
  s = s.replace(/!\[([^\]]*)\]\(img\/([\w.-]+)\)/g, (m, alt, f) => put(`<img src="/help/img/${f}" alt="${mdEsc(alt)}" loading="lazy">`));
  s = s.replace(/!\[([^\]]*)\]\(upload\/(\d+)\)/g, (m, alt, n) => put(`<img src="/help/upload/${n}" alt="${mdEsc(alt)}" loading="lazy">`));
  s = s.replace(/\[([^\]]+)\]\(([^)\s]+)\)/g, (m, text, url) => {
    const inner = mdEsc(text).replace(/\*\*(.+?)\*\*/g, '<strong>$1</strong>');
    if (/^#help\//.test(url)) return put(`<a href="${mdEsc(url)}" class="xref">${inner}</a>`);
    if (/^https?:\/\//i.test(url)) return put(`<a href="${mdEsc(url)}" target="_blank" rel="noopener noreferrer">${inner}</a>`);
    return m;
  });
  s = mdEsc(s).replace(/\*\*(.+?)\*\*/g, '<strong>$1</strong>');
  s = mdRefs(s, ref);
  for (let i = 0; i < 3 && s.includes('\u0000'); i++) s = s.replace(/\u0000(\d+)\u0000/g, (m, n) => keep[+n]);
  return s;
}
function mdCells(line) {
  const cells = []; let cur = '';
  const t = line.trim().replace(/^\|/, '').replace(/\|$/, '');
  for (let i = 0; i < t.length; i++) {
    if (t[i] === '\\' && t[i + 1] === '|') { cur += '\\|'; i++; continue; }
    if (t[i] === '|') { cells.push(cur.trim()); cur = ''; continue; }
    cur += t[i];
  }
  cells.push(cur.trim());
  return cells;
}
function mdToHtml(md, ref) {
  const lines = String(md || '').replace(/\r/g, '').split('\n');
  const out = []; let i = 0;
  const isList = l => /^\s*(- |\d+\. )/.test(l);
  const isBlockStart = l => /^(#{1,6} |\||```|!\[)/.test(l) || isList(l);
  while (i < lines.length) {
    const l = lines[i];
    if (!l.trim()) { i++; continue; }
    let m;
    if ((m = l.match(/^(#{1,6}) (.*)$/))) {
      const lvl = Math.min(6, Math.max(3, m[1].length - 1));
      out.push(`<h${lvl}>${mdInline(m[2], ref)}</h${lvl}>`); i++; continue;
    }
    if (l.startsWith('```')) {
      const code = []; i++;
      while (i < lines.length && !lines[i].startsWith('```')) code.push(lines[i++]);
      i++; out.push(`<pre><code>${mdEsc(code.join('\n'))}</code></pre>`); continue;
    }
    if (l.startsWith('|')) {
      const rows = [];
      while (i < lines.length && lines[i].startsWith('|')) rows.push(lines[i++]);
      const sep = rows.length > 1 && /^\|[\s|:-]+\|?$/.test(rows[1]);
      const head = sep ? mdCells(rows[0]) : null;
      const body = (sep ? rows.slice(2) : rows).map(mdCells);
      /* A work instruction's header table: Purpose / Who / When / Tools / Safety down the left. */
      const kv = head && head.length === 2 && head[0] === 'Purpose';
      let h = `<div class="md-table"><table class="${kv ? 'md-kv' : ''}">`;
      if (kv) [head, ...body].forEach(r => { h += `<tr><th scope="row">${mdInline(r[0], ref)}</th><td>${mdInline(r[1] || '', ref)}</td></tr>`; });
      else {
        if (head) h += '<thead><tr>' + head.map(c => `<th>${mdInline(c, ref)}</th>`).join('') + '</tr></thead>';
        h += '<tbody>' + body.map(r => '<tr>' + r.map(c => `<td>${mdInline(c, ref)}</td>`).join('') + '</tr>').join('') + '</tbody>';
      }
      out.push(h + '</table></div>'); continue;
    }
    if (isList(l)) {
      /* Nested lists: three spaces per level. */
      const items = [];
      while (i < lines.length && (isList(lines[i]) || (lines[i].trim() && /^\s{2,}/.test(lines[i]) && items.length))) {
        const lm = lines[i].match(/^(\s*)(- |(\d+)\. )(.*)$/);
        if (lm) items.push({lvl: Math.floor(lm[1].length / 3), ol: !!lm[3], start: +lm[3] || 1, text: lm[4]});
        else items[items.length - 1].text += ' ' + lines[i].trim();
        i++;
      }
      let h = ''; const stack = [];
      const open = it => { const tag = it.ol ? 'ol' : 'ul'; stack.push(tag); h += it.ol && it.start !== 1 ? `<ol start="${it.start}">` : `<${tag}>`; };
      items.forEach((it, k) => {
        if (!stack.length) open(it);
        else if (it.lvl + 1 > stack.length) { h = h.replace(/<\/li>$/, ''); open(it); }
        else {
          while (stack.length > it.lvl + 1) h += `</${stack.pop()}></li>`;
          const want = it.ol ? 'ol' : 'ul';
          if (stack[stack.length - 1] !== want) { h += `</${stack.pop()}>`; open(it); }
        }
        h += `<li>${mdInline(it.text, ref)}</li>`;
      });
      while (stack.length) h += `</${stack.pop()}>` + (stack.length ? '</li>' : '');
      out.push(h); continue;
    }
    if ((m = l.match(/^!\[([^\]]*)\]\((?:img\/[\w.-]+|upload\/\d+)\)\s*$/))) { out.push(`<figure>${mdInline(l, ref)}</figure>`); i++; continue; }
    if ((m = l.match(/^\*([^*].*[^*])\*$/))) { out.push(`<p class="md-cap">${mdInline(m[1], ref)}</p>`); i++; continue; }
    const para = [l.trim()]; i++;
    while (i < lines.length && lines[i].trim() && !isBlockStart(lines[i])) para.push(lines[i++].trim());
    out.push(`<p>${mdInline(para.join(' '), ref)}</p>`);
  }
  return out.join('\n');
}
/* Page text without markup, for search and snippets. */
function mdPlain(md) {
  return String(md || '')
    .replace(/```[\s\S]*?```/g, m => m.replace(/```/g, ' '))
    .replace(/!\[[^\]]*\]\([^)]*\)/g, ' ')
    .replace(/\[([^\]]+)\]\([^)]*\)/g, '$1')
    .replace(/^\|[\s|:-]+\|$/gm, ' ')
    .replace(/[*`#|]/g, ' ').replace(/\\(.)/g, '$1')
    .replace(/\s+/g, ' ').trim();
}
/* Search every page. Each word must appear somewhere; title hits count most. A WI number, "WI-ENC-503",
   "503" or a section number like "5.3" goes straight to that page. */
function helpSearch(pages, q, max = 40) {
  q = String(q || '').trim().toLowerCase();
  if (!q) return [];
  const wi = q.match(/^(?:wi[-\s]?enc[-\s]?)?(\d{3})$/);
  const sec = q.match(/^(\d{1,2}(?:\.\d{1,2}){0,2})$/);
  const exact = pages.filter(p => (wi && p.wi === wi[1]) || (sec && p.id === sec[1]));
  const words = q.split(/[^a-z0-9.%"'-]+/).map(w => w.replace(/^["'.-]+|["'.-]+$/g, '')).filter(w => w.length > 1 || /\d/.test(w));
  if (!words.length) return exact.map(p => ({page: p, score: 1000, snippet: ''}));
  const hits = [];
  for (const p of pages) {
    const title = (p.num + ' ' + p.title + ' ' + (p.area ? p.area.title : '')).toLowerCase();
    const text = (p.text || '').toLowerCase();
    let score = exact.includes(p) ? 1000 : 0, ok = true;
    for (const w of words) {
      const t = title.split(w).length - 1, b = text.split(w).length - 1;
      if (!t && !b) { ok = false; break; }
      score += t * 8 + Math.min(b, 12);
    }
    if (!ok && !exact.includes(p)) continue;
    if (words.length > 1 && text.includes(q)) score += 20;    // the whole phrase, as typed
    hits.push({page: p, score, snippet: helpSnippet(p.text || '', words.length > 1 && text.includes(q) ? [q] : words)});
  }
  return hits.sort((a, b) => b.score - a.score).slice(0, max);
}
function helpSnippet(text, words, width = 160) {
  const low = text.toLowerCase();
  let at = -1;
  for (const w of words) { const k = low.indexOf(w); if (k >= 0 && (at < 0 || k < at)) at = k; }
  if (at < 0) return text.slice(0, width) + (text.length > width ? '…' : '');
  const start = Math.max(0, at - 50);
  return (start ? '…' : '') + text.slice(start, start + width) + (start + width < text.length ? '…' : '');
}
/* help-md:end */
