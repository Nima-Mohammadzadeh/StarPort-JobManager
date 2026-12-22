/* label-fonts.js: licensed label fonts (Bogle). The files stay in label_fonts/ on the host PC, never in the repo, and are
   served by /api/label-fonts. A label only gets a font once its file is here, so text is never measured in the wrong one. */
window.LabelFonts = (function () {
  'use strict';
  let names = null;                     // the fonts the host PC has
  const data = {};                      // name -> its file in base64
  const url = name => '/api/label-fonts/' + encodeURIComponent(name);
  async function list() { return names || (names = await api('/api/label-fonts')); }
  const ready = name => !name || name in data;
  /* Loads a font for the screen and for the PDF. False when the host PC doesn't have it. */
  async function load(name) {
    if (ready(name)) return true;
    try {
      if (!(await list()).includes(name)) return false;
      const r = await fetch(url(name)); if (!r.ok) return false;
      const buf = await r.arrayBuffer();
      document.fonts.add(await new FontFace(name, buf).load());
      const bytes = new Uint8Array(buf); let s = '';
      for (let i = 0; i < bytes.length; i += 32768) s += String.fromCharCode.apply(null, bytes.subarray(i, i + 32768));
      data[name] = btoa(s);
      return true;
    } catch (e) { return false; }
  }
  /* The PDF's drawing is an image, which can't load files, so the font goes inside it. */
  const css = name => data[name] ? `@font-face{font-family:'${name}';src:url(data:font/otf;base64,${data[name]}) format('opentype')}` : '';
  return {list, load, ready, css};
})();
