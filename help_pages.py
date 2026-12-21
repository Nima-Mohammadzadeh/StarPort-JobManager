"""
Help pages: the team's Master Work Instructions plus Job Manager's own fixes, read from help/.

help/work_instructions/NN-*.md   one file per numbered section of the work instructions, made by
                                 help/import_work_instructions.py from the approved PDF
help/app/*.md                    Job Manager how-to guide (guide.md) and problems with fixes (jm.md),
                                 written by hand. A page
                                 heading can end in {#short-id} to give the page a fixed address.
help/img/                        pictures the pages show

Each file starts with "# <section title>". Every "### " heading starts a page; text before the
first one is the section's Overview page. Files are re-read when they change, so a new revision
shows up without restarting the app.
"""
import json
import os
import re
import threading

HELP_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "help")
WI_DIR = os.path.join(HELP_DIR, "work_instructions")
APP_DIR = os.path.join(HELP_DIR, "app")
IMG_DIR = os.path.join(HELP_DIR, "img")
CHANGELOG = os.path.join(os.path.dirname(os.path.abspath(__file__)), "CHANGELOG.md")
PDF_NAME = "Starport_Encoding_Team_Master_Work_Instructions.pdf"
NEWS_VERSIONS = 8          # What's new shows this many releases

_cache = {"key": None, "data": None}
_lock = threading.Lock()


def _md_files():
    out = []
    for folder, kind in ((APP_DIR, "app"), (WI_DIR, "wi")):
        if os.path.isdir(folder):
            for name in sorted(os.listdir(folder)):
                if name.endswith(".md") and not name.startswith("_"):
                    out.append((os.path.join(folder, name), kind))
    return out


def _slug(text):
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")[:60]


def _who_index(text):
    """WI number -> who, from the work instruction index table in section 1."""
    who = {}
    for m in re.finditer(r"^\|\s*WI-ENC-(\d{3})\s*\|[^|\n]*\|\s*([^|\n]+?)\s*\|\s*$", text, re.M):
        who[m.group(1)] = m.group(2)
    return who


def parse_file(path, kind):
    with open(path, encoding="utf-8") as fh:
        text = fh.read()
    lines = text.splitlines()
    title = lines[0][2:].strip() if lines and lines[0].startswith("# ") else os.path.basename(path)
    m = re.match(r"(\d+)\.\s*(.*)", title)
    num, name = (m.group(1), m.group(2)) if m else ("", title)
    area_id = num if kind == "wi" else _slug(os.path.splitext(os.path.basename(path))[0])
    short = name.split(":")[0].strip()
    pages, cur = [], {"title": "Overview", "lines": []}
    for ln in lines[1:]:
        if ln.startswith("### "):
            pages.append(cur)
            cur = {"title": ln[4:].strip(), "lines": []}
        else:
            cur["lines"].append(ln)
    pages.append(cur)
    out = []
    for p in pages:
        md = "\n".join(p["lines"]).strip()
        if not md:
            continue
        if p["title"] == "Overview":
            pid = area_id if kind == "wi" else area_id + "/overview"
            ptitle = name if kind == "wi" else "Overview"
            num_label = num
        else:
            pm = re.match(r"(\d+(?:\.\d+)+)\s+(.*)", p["title"])
            if pm and kind == "wi":
                pid, ptitle, num_label = pm.group(1), pm.group(2), pm.group(1)
            else:
                fixed = re.match(r"(.*?)\s*\{#([a-z0-9-]+)\}$", p["title"])   # "### Title {#short-id}"
                ptitle = fixed.group(1) if fixed else p["title"]
                pid, num_label = area_id + "/" + (fixed.group(2) if fixed else _slug(ptitle)), ""
        wi = re.search(r"WI-ENC-(\d{3})", ptitle)
        out.append({"id": pid, "num": num_label, "title": ptitle, "wi": wi.group(1) if wi else "", "md": md})
    return {"id": area_id, "num": num, "title": name, "short": short, "kind": kind, "pages": out}


_MONTHS = "Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec".split()


def news_area():
    """What's new: one page per release in CHANGELOG.md, newest first. Lines not yet in a
    release show as "Not released yet" when there are any."""
    try:
        with open(CHANGELOG, encoding="utf-8") as fh:
            text = fh.read()
    except OSError:
        return None
    pages = []
    for m in re.finditer(r"^## \[([^\]]+)\](?:\s*-\s*(\d{4})-(\d{2})-(\d{2}))?\s*$(.*?)(?=^## \[|\Z)", text, re.M | re.S):
        version, body = m.group(1).strip(), m.group(5).strip()
        if not body:
            continue
        body = re.sub(r"^### ", "#### ", body, flags=re.M)
        if version.lower() == "unreleased":
            pid, title = "news/unreleased", "Not released yet"
        else:
            date = f"{_MONTHS[int(m.group(3)) - 1]} {int(m.group(4))}, {m.group(2)}" if m.group(2) else ""
            pid, title = "news/" + version, f"Version {version}" + (f" · {date}" if date else "")
        pages.append({"id": pid, "num": "", "title": title, "wi": "", "md": body})
        if len(pages) >= NEWS_VERSIONS:
            break
    if not pages:
        return None
    return {"id": "news", "num": "", "title": "What's new", "short": "What's new", "kind": "app", "pages": pages}


def _source():
    try:
        with open(os.path.join(WI_DIR, "_source.json"), encoding="utf-8") as fh:
            src = json.load(fh)
    except (OSError, ValueError):
        src = {}
    src["pdf"] = os.path.isfile(os.path.join(WI_DIR, PDF_NAME))
    return src


def load():
    """Every Help area and page. Re-read only when a file under help/ changed."""
    files = _md_files()
    key = tuple((p, os.path.getmtime(p)) for p, _ in files) + ((os.path.getmtime(CHANGELOG),) if os.path.isfile(CHANGELOG) else ())
    with _lock:
        if _cache["key"] == key:
            return _cache["data"]
        areas = [parse_file(p, kind) for p, kind in files]
        news = news_area()
        if news:
            areas.insert(sum(1 for a in areas if a["kind"] == "app"), news)   # after the Job Manager pages
        who = {}
        for a in areas:
            for p in a["pages"]:
                who.update(_who_index(p["md"]))
        for a in areas:
            for p in a["pages"]:
                p["who"] = who.get(p["wi"], "")
        data = {"source": _source(), "areas": areas}
        _cache.update(key=key, data=data)
        return data


IMAGE_TYPES = (".png", ".jpg", ".jpeg", ".gif", ".webp")


def image_path(name):
    """The picture's full path, or None. Only a name listed in help/img matches, so the path is
    always built from the folder's own listing, never from what the browser sent."""
    try:
        listing = os.listdir(IMG_DIR)
    except OSError:
        return None
    for entry in listing:
        if entry == name and entry.lower().endswith(IMAGE_TYPES):
            path = os.path.join(IMG_DIR, entry)
            return path if os.path.isfile(path) else None
    return None


def pdf_path():
    path = os.path.join(WI_DIR, PDF_NAME)
    return path if os.path.isfile(path) else None
