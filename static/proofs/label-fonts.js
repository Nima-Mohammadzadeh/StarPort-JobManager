/* label-fonts.js: the label fonts (Bogle), served by /api/label-fonts. A label only gets a font once its file is here,
   so text is never measured in the wrong one. Each font's own italic is loaded with it, when there is one. */
window.LabelFonts = (function () {
  'use strict';
  let names = null;                     // the fonts the host PC has
  const data = {}, slanted = {};        // name -> its file in base64, and its italic's
  const url = name => '/api/label-fonts/' + encodeURIComponent(name);
  async function list() { return names || (names = await api('/api/label-fonts')); }
  const ready = name => !name || name in data;
  /* Loads a font for the screen and for the PDF. False when the host PC doesn't have it. */
  async function load(name) {
    if (ready(name)) return true;
    try {
      if (!(await list()).includes(name)) return false;
      const r = await fetch(url(name)); if (!r.ok) return false;
      const b64 = buf => { const bytes = new Uint8Array(buf); let s = '';
        for (let i = 0; i < bytes.length; i += 32768) s += String.fromCharCode.apply(null, bytes.subarray(i, i + 32768));
        return btoa(s); };
      const buf = await r.arrayBuffer();
      document.fonts.add(await new FontFace(name, buf).load());
      try {                               // without its italic the browser slants the upright one
        const i = await fetch(url(name) + '?italic=1');
        if (i.ok) { const ibuf = await i.arrayBuffer(); document.fonts.add(await new FontFace(name, ibuf, {style: 'italic'}).load()); slanted[name] = b64(ibuf); }
      } catch (e) {}
      data[name] = b64(buf);
      return true;
    } catch (e) { return false; }
  }
  /* The PDF's drawing is an image, which can't load files, so the font goes inside it. */
  const face = (name, b64, style) => `@font-face{font-family:'${name}';font-style:${style};src:url(data:font/otf;base64,${b64}) format('opentype')}`;
  const css = name => data[name] ? face(name, data[name], 'normal') + (slanted[name] ? face(name, slanted[name], 'italic') : '') : '';
  return {list, load, ready, css};
})();
