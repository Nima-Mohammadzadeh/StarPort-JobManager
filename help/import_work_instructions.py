"""
Turn the Master Work Instructions PDF into the Help pages Job Manager shows.

    pip install pymupdf
    python help/import_work_instructions.py "Starport_Encoding_Team_Master_Work_Instructions.pdf"

Writes help/work_instructions/NN-<slug>.md (one file per numbered section) and any pictures to
help/img/. Run it again whenever a new revision of the PDF is approved, check the pages in the
app, and commit the changed files. Only the app's own Markdown subset is written: headings,
paragraphs, **bold**, `code`, [links](url), bullet and numbered lists, tables, code blocks and
pictures. Job Manager itself never needs pymupdf.

The reader is made for the PDF that Claude Docs prints (Anthropic fonts, 16.5 pt sections, 13.5 pt
subsections, 11.3 pt tables with thin tan borders, small round bullets). Another layout needs
these numbers changed.
"""
import json
import os
import re
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, "work_instructions")
IMG = os.path.join(HERE, "img")

BORDER = (0.91, 0.9, 0.86)      # table cell borders
SECTION, SUBSECTION, TITLE = 16.5, 13.5, 24.0


def rgb(c):
    return tuple(round(v, 2) for v in (c or ()))


def slug(text):
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")[:48]


def md_escape(text):
    # Only what our renderer treats as markup. Pipes are escaped later, in table cells only.
    return text.replace("\\", "\\\\").replace("*", "\\*").replace("`", "\\`").replace("[", "\\[")


class Span:
    def __init__(self, s, page):
        self.x0, self.y0, self.x1, self.y1 = s["bbox"]
        self.base = s["origin"][1]
        self.font, self.size = s["font"], round(s["size"], 1)
        self.text = s["text"].replace("\u200b", "")
        self.page = page
        self.bold = "Semib" in self.font or "Bold" in self.font
        self.mono = "Mono" in self.font
        self.link = None

    @property
    def cx(self):
        return (self.x0 + self.x1) / 2

    @property
    def cy(self):
        return (self.y0 + self.y1) / 2


def inline(spans):
    """Spans of one line -> Markdown text, merging runs of the same style."""
    out, cur, style = [], "", None
    for s in spans:
        st = ("mono" if s.mono else "bold" if s.bold else "", s.link)
        if st != style and cur:
            out.append((style, cur)); cur = ""
        style = st
        cur += s.text
    if cur:
        out.append((style, cur))
    parts = []
    for (kind, link), text in out:
        lead = text[:len(text) - len(text.lstrip())]
        trail = text[len(text.rstrip()):]
        core = text.strip()
        if not core:
            parts.append(text); continue
        if kind == "mono":
            core = "`" + core.replace("`", "'") + "`"
        else:
            core = md_escape(core)
            if kind == "bold":
                core = "**" + core + "**"
        if link:
            core = f"[{core}]({link})"
        parts.append(lead + core + trail)
    text = "".join(parts)
    # Neighbouring links / bold runs split over lines join back up later; tidy doubled spaces.
    return re.sub(r"[ \t]+", " ", text)


def lines_of(spans):
    """Group spans into lines by baseline."""
    rows = []
    for s in sorted(spans, key=lambda s: (round(s.base), s.x0)):
        if rows and abs(rows[-1][0].base - s.base) < 2.5:
            rows[-1].append(s)
        else:
            rows.append([s])
    return [sorted(r, key=lambda s: s.x0) for r in rows]


def tables_on(page, spans):
    """Find bordered tables. Returns [(bbox, rows)] and the spans they used."""
    h, v = [], []
    for g in page.get_drawings():
        if rgb(g.get("fill")) != BORDER:
            continue
        r = g["rect"]
        if r.height <= 1.6 and r.width > 3:
            h.append(r)
        elif r.width <= 1.6 and r.height > 3:
            v.append(r)
    # cluster lines into tables by touching boxes
    groups = []
    for r in h + v:
        box = [r.x0, r.y0, r.x1, r.y1]
        hit = [g for g in groups if not (box[2] < g["box"][0] - 2 or box[0] > g["box"][2] + 2 or box[3] < g["box"][1] - 2 or box[1] > g["box"][3] + 2)]
        for g in hit:
            groups.remove(g)
            box = [min(box[0], g["box"][0]), min(box[1], g["box"][1]), max(box[2], g["box"][2]), max(box[3], g["box"][3])]
        lines = [r] + [x for g in hit for x in g["lines"]]
        groups.append({"box": box, "lines": lines})
    used, found = set(), []
    for g in sorted(groups, key=lambda g: g["box"][1]):
        xs = sorted({round(r.x0) for r in g["lines"] if r.width <= 1.6})
        ys = sorted({round(r.y0) for r in g["lines"] if r.height <= 1.6})
        xs = [x for i, x in enumerate(xs) if i == 0 or x - xs[i - 1] > 3]
        ys = [y for i, y in enumerate(ys) if i == 0 or y - ys[i - 1] > 3]
        if len(xs) < 2 or len(ys) < 2:
            continue
        rows = []
        for r0, r1 in zip(ys, ys[1:]):
            row = []
            for c0, c1 in zip(xs, xs[1:]):
                inside = [s for s in spans if c0 <= s.cx <= c1 and r0 <= s.cy <= r1]
                used.update(id(s) for s in inside)
                row.append(cell_text(inside))
            if any(row):
                rows.append(row)
        found.append((g["box"], rows))
    return found, used


def cell_text(spans):
    if not spans:
        return ""
    text = ""
    for ln in lines_of(spans):
        t = inline(ln).strip()
        text = t if not text else text + join(text, t)
    return text.replace("|", "\\|")


def bullets_on(page):
    out = []
    for g in page.get_drawings():
        r = g["rect"]
        items = "".join(i[0] for i in g["items"])
        if 3 <= r.width <= 5 and 3 <= r.height <= 5 and items and set(items) == {"c"}:
            out.append((r.x0, (r.y0 + r.y1) / 2))
    return out


def code_boxes_on(page):
    return [g["rect"] for g in page.get_drawings()
            if rgb(g.get("fill")) == (0.97, 0.97, 0.96) and g["rect"].width > 200]


def read(pdf_path):
    import fitz   # pymupdf; only this importer needs it
    doc = fitz.open(pdf_path)
    outline = {t.strip(): lvl for lvl, t, _ in doc.get_toc()}
    blocks = []        # (kind, data, page)
    os.makedirs(IMG, exist_ok=True)
    for pno, page in enumerate(doc, start=1):
        spans = []
        for b in page.get_text("dict")["blocks"]:
            for ln in b.get("lines", []):
                for s in ln["spans"]:
                    sp = Span(s, pno)
                    if sp.font.startswith("DejaVuSans") and sp.size < 7:
                        continue                         # running header / footer
                    if sp.text.strip() or sp.text:
                        spans.append(sp)
        for lk in page.get_links():
            if lk.get("uri"):
                for s in spans:
                    if lk["from"].contains(fitz.Point(s.cx, s.cy)):
                        s.link = lk["uri"]
        tables, used = tables_on(page, spans)
        rest = [s for s in spans if id(s) not in used]
        bullets = bullets_on(page)
        codes = code_boxes_on(page)
        items = [("table", box[1], rows) for box, rows in tables]
        for ln in lines_of(rest):
            items.append(("line", ln[0].y0, ln))
        for img in page.get_images(full=True):
            for rect in page.get_image_rects(img[0]):
                name = f"wi-page-{pno}.png"
                pix = fitz.Pixmap(doc, img[0])
                if pix.n - pix.alpha > 3:
                    pix = fitz.Pixmap(fitz.csRGB, pix)
                pix.save(os.path.join(IMG, name))
                items.append(("image", rect.y0, name))
        items.sort(key=lambda t: t[1])
        for kind, _, data in items:
            if kind != "line":
                blocks.append((kind, data, pno, None))
                continue
            ln = data
            b = next((bx for bx, by in bullets if ln[0].y0 - 2 <= by <= ln[0].y1 + 2 and bx < ln[0].x0), None)
            code = any(c.contains(fitz.Point(ln[0].cx, ln[0].cy)) for c in codes)
            blocks.append(("line", ln, pno, {"bullet": b, "code": code}))
    return outline, blocks


def build(outline, blocks):
    """Blocks -> {section number: markdown}."""
    files, cur = [], None
    out = []             # markdown lines of the current file
    para = None          # open paragraph: dict(x, text, page, y)
    lst = []             # open list item stack: dicts(kind, level, x_text, text)
    last_table = None

    def flush_para():
        nonlocal para
        if para:
            out.append(para["text"].strip()); out.append("")
            para = None

    def flush_list():
        nonlocal lst
        if lst:
            for it in lst_items:
                out.append(it)
            out.append("")
            lst_items.clear()
        lst = []

    lst_items = []
    last_heading = {}
    item = None          # current list item being built: dict(prefix, text, x_text, level)

    def end_item():
        nonlocal item
        if item:
            lst_items.append("   " * item["level"] + item["prefix"] + item["text"].strip())
            item = None

    def close_all():
        nonlocal last_table
        end_item()
        flush_list()
        flush_para()
        last_table = None

    for kind, data, pno, info in blocks:
        if kind == "table":
            rows = data
            if last_table is not None and out and out[-1] == "" and len(rows[0]) == last_table["cols"]:
                # A table carried over a page break: Chromium repeats the header row.
                if rows and rows[0] == last_table["head"]:
                    rows = rows[1:]
                out.pop()   # blank line after the previous table
                for r in rows:
                    out.append("| " + " | ".join(r) + " |")
                out.append("")
                continue
            close_all()
            cols = len(rows[0])
            out.append("| " + " | ".join(rows[0]) + " |")
            out.append("|" + "---|" * cols)
            for r in rows[1:]:
                out.append("| " + " | ".join(r) + " |")
            out.append("")
            last_table = {"cols": cols, "head": rows[0]}
            continue
        if kind == "image":
            close_all()
            out.append(f"![](img/{data})"); out.append("")
            continue

        ln = data
        text = inline(ln).strip()
        size = max(s.size for s in ln)
        x = ln[0].x0
        raw = "".join(s.text for s in ln).strip()
        if size >= TITLE - 0.5:
            continue                      # document title, shown by the app itself
        if size >= SUBSECTION - 0.5:
            heading_level = 1 if size >= SECTION - 0.5 else 2
            if raw in outline and outline[raw] >= 4:
                heading_level = 3
            # wrapped heading: join with the previous heading line
            if (len(out) >= 2 and out[-2].startswith("#") and out[-1] == "" and para is None and item is None
                    and last_heading.get("page") == pno and ln[0].y0 - last_heading["y"] < 30):
                out[-2] += join(out[-2], raw)
                if out[-2].startswith("# "):
                    cur = out[-2][2:]
                last_heading["y"] = ln[0].y0
                continue
            close_all()
            if heading_level == 1:
                if cur:
                    files.append((cur, out))
                cur, out = raw, []
                out.append("# " + raw); out.append("")
            else:
                out.append("#" * (heading_level + 1) + " " + raw); out.append("")
            last_heading.update(y=ln[0].y0, page=pno)
            continue
        if size < 10.5 and not any(s.mono for s in ln):
            close_all()
            out.append("*" + md_escape(raw) + "*"); out.append("")     # caption under a picture
            continue
        if info["code"]:
            close_all()
            if len(out) >= 2 and out[-2] == "```":
                out.insert(len(out) - 2, raw)
            else:
                out.extend(["```", raw, "```", ""])
            continue
        last_table = None
        num = re.match(r"^(\d+)\.\s", raw)
        if info["bullet"] is not None or num:
            flush_para()
            end_item()
            level = 1 if (info["bullet"] or x) > 80 else 0
            prefix = "- " if info["bullet"] is not None else num.group(1) + ". "
            body = text if info["bullet"] is not None else re.sub(r"^\d+\\?\.\s*", "", text)
            # x where the item's wrapped lines start
            x_text = ln[0].x0 if info["bullet"] is not None else (ln[1].x0 if len(ln) > 1 and re.fullmatch(r"\d+\.\s*", ln[0].text) else ln[0].x0 + 12)
            item = {"prefix": prefix, "text": body, "x": x_text, "level": level, "page": pno}
            lst = lst or [True]
            continue
        if item and (abs(x - item["x"]) < 4 or (item["prefix"][0].isdigit() and x > 58 and x < item["x"] + 4)):
            item["text"] += join(item["text"], text)
            continue
        if item and ln[0].page != item["page"] and abs(x - item["x"]) < 15:
            item["text"] += join(item["text"], text)
            continue
        # plain text
        end_item(); flush_list()
        all_bold = all(s.bold for s in ln if s.text.strip())
        if all_bold and size >= 11.5 and (para is None or ln[0].y0 - para["y"] > 21 or pno != para["page"]):
            flush_para()
            out.append("#### " + raw); out.append("")
            continue
        if para and (abs(para["x"] - x) < 4) and ((pno == para["page"] and ln[0].y0 - para["y"] < 21) or (pno != para["page"] and not re.search(r"[.:!?]$", para["text"].strip()))):
            para["text"] += join(para["text"], text)
            para["y"], para["page"] = ln[0].y0, pno
            continue
        flush_para()
        para = {"x": x, "text": text, "y": ln[0].y0, "page": pno}
    close_all()
    if cur:
        files.append((cur, out))
    return files



def join(prev, nxt):
    """Glue a wrapped line onto the text before it. The PDF breaks lines after a hyphen or a
    dash without adding one, so "climate-" + "controlled" and "0–" + "15" join with no space."""
    if re.search(r"\S[-–]$", prev) and not re.match(r"[-–]", nxt):
        return nxt
    return " " + nxt


def tidy(lines):
    text = "\n".join(lines)
    text = re.sub(r"\*\* \*\*", " ", text)          # bold runs split over two lines
    text = re.sub(r"\*\*\*\*", "", text)
    text = text.replace("**\\\\**", "\\\\")              # **Z:**\\**folder** -> **Z:\\folder**
    # code broken over two lines: `http://<host-` `ip>:5050` -> one code span
    text = re.sub(r"`([^`\n]*?)` `([^`\n]*?)`", lambda m: "`" + m.group(1) + ("" if re.search(r"[-\\\\/]$", m.group(1)) else " ") + m.group(2) + "`", text)
    text = re.sub(r"` ([.,;:)])", r"`\1", text)
    text = re.sub(r"\( `", "(`", text)
    # one link broken over two lines: [a](u) [b](u) -> [a b](u)
    text = re.sub(r"\[([^\]]+)\]\(([^)]+)\) \[([^\]]+)\]\(\2\)", r"[\1 \3](\2)", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip() + "\n"


def source_info(pdf):
    import fitz
    doc = fitz.open(pdf)
    first = doc[0].get_text().replace("\u200b", "")
    rev = re.search(r"Revision\s+([\w.]+)", first)
    date = re.search(r"Revision[^\n]*?·\s*\n?\s*([A-Z][a-z]{2} \d{1,2}, \d{4})", first)
    return {"title": (doc.metadata or {}).get("title") or "Master Work Instructions",
            "revision": rev.group(1) if rev else "", "date": date.group(1) if date else "",
            "file": os.path.basename(pdf)}


def main(pdf):
    outline, blocks = read(pdf)
    files = build(outline, blocks)
    os.makedirs(OUT, exist_ok=True)
    for f in os.listdir(OUT):
        if f.endswith(".md"):
            os.remove(os.path.join(OUT, f))
    for title, lines in files:
        m = re.match(r"(\d+)\.\s*(.*)", title)
        name = f"{int(m.group(1)):02d}-{slug(m.group(2))}.md" if m else slug(title) + ".md"
        with open(os.path.join(OUT, name), "w", encoding="utf-8", newline="\n") as fh:
            fh.write(tidy(lines))
        print("wrote", name)
    with open(os.path.join(OUT, "_source.json"), "w", encoding="utf-8", newline="\n") as fh:
        json.dump(source_info(pdf), fh, indent=2, ensure_ascii=False)
        fh.write("\n")


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    main(sys.argv[1])
