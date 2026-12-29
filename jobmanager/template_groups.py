"""
template_groups.py: whose template is it, and is there a newer file for the same label?
========================================================================================
Works from the names and dates in the template index; it never opens a template. The team names Master Templates
"<Customer>_<UPC or NoUPC>_<label size>.btw" ("Shopify_NoUPC_1.764x0.719.btw"); older ones are "<Customer> - <UPC>.btw".
For names that follow neither, Who reads the customer from a known customer name at the start, the jobs that used the
file, or a first word that several files share. Two files are versions of the same label only when the customer is the same and the rest of the name is the
same once words like "old", "copy" or "v2" and dates are left out. So "(blue)" and "(red)", or two sizes with one UPC,
stay separate labels.
"""
import re

OTHER = "Other"
_DATE = re.compile(r"(?<![\d-])(?:20\d\d-\d{1,2}-\d{1,2}|(?:0?[1-9]|1[0-2])-(?:0?[1-9]|[12]\d|3[01])-(?:20)?[12]\d)(?![\d-])")
_COPY_NUMBER = re.compile(r"\(\d{1,2}\)")                    # "Tag (2)": how Windows and this app name a second copy
_VERSION = re.compile(r"(?:v|ver|version|rev)\d+")
_VERSION_WORDS = {"v", "ver", "version", "rev"}
_NOISE = {"old", "new", "copy", "latest", "final", "layout"}


_JOB_COPY = re.compile(r"^\s*(JOB-\d+)\s*-\s*", re.I)       # a job's copy saved back: "JOB-0104 - Acme - 0123"
_WORDS = re.compile(r"[^a-z0-9&]+")
_FIRST = re.compile(r"^[^_\-\s.()]+")
_NOT_A_CUSTOMER = {"job", "upc", "noupc", "no", "label", "labels", "tag", "tags", "hang", "hangtag", "rfid", "blank",
                   "master", "template", "templates", "new", "old", "copy", "test", "sample", "generic", "other", "the",
                   "sgtin", "sscc", "grai", "giai", "epc", "white", "clear", "paper", "bopp", "hdpe"}


def _job_copy(name):
    """("JOB-0104", rest of the name) for a job's copy, else (None, name)."""
    m = _JOB_COPY.match(name or "")
    return (m.group(1).upper(), name[m.end():]) if m else (None, name or "")


def _spaced(text):
    return " ".join(_WORDS.split((text or "").lower())).strip()


def _plain_first(name):
    first, dash, _ = name.partition(" - ")
    return first.strip() if dash and first.strip() else ""


def underscore(name):
    """The team's naming, "Customer_UPC_LabelSize" or "Customer_NoUPC_LabelSize": the part before the first "_"."""
    first, bar, _ = (name or "").partition("_")
    first = first.strip()
    ok = bar and re.search(r"[a-z]", first, re.I) and not re.fullmatch(r"[\d.\sx×]+", first, re.I) \
        and first.lower() not in _NOT_A_CUSTOMER
    return first if ok and " - " not in first else ""


def customer(name, folder=""):
    """"Customer_UPC_Size" or "Customer - ...". A name with neither goes under its top folder."""
    name = _job_copy(name)[1]
    return underscore(name) or _plain_first(name) or (folder or "").split("/")[0].strip() or OTHER


def _most(counts):
    """The most common one; on a tie, one with capitals ("Shopify" over "shopify")."""
    return max(counts.items(), key=lambda kv: (kv[1], not kv[0].islower(), kv[0]))[0]


class Who:
    """Whose template is it. In order: the part before the first "_" (the team's naming), a known customer name at the
    start of the file name (longest first, so "Bayer - Monsanto Caribe" beats "Bayer"), the part before " - ", the top
    folder, the customer of the jobs that used the file, and last a first word that at least two template names start
    with ("Shopify_NoUPC_..." and "Shopify 2x1 ..." are Shopify's). Anything else is Other.
    A name with a UPC in it and nothing else to go on takes the customer of the jobs for that UPC.
    known: customer names; used: {file name, lower case: customer}; jobs: {"JOB-0104": customer}; upcs: {UPC: customer};
    names: every template name, to find shared first words."""

    def __init__(self, known=(), used=None, jobs=None, names=(), upcs=None):
        self.known = {}
        for k in known:
            s = _spaced(k)
            if len(s.replace(" ", "")) >= 3 and s not in self.known:
                self.known[s] = k.strip()
        self.compact = {s.replace(" ", ""): v for s, v in self.known.items()}
        self.order = sorted(self.known, key=len, reverse=True)
        self.used = {k.lower(): v for k, v in (used or {}).items() if v}
        self.jobs = {k.upper(): v for k, v in (jobs or {}).items() if v}
        self.upcs = {k.lstrip("0"): v for k, v in (upcs or {}).items() if k and v}
        counts, spell = {}, {}
        for n in names:
            w = self._word(_job_copy(n)[1])
            if w:
                counts[w.lower()] = counts.get(w.lower(), 0) + 1
                spell.setdefault(w.lower(), {}).setdefault(w, 0)
                spell[w.lower()][w] += 1
        self.shared = {k: max(spell[k].items(), key=lambda kv: (kv[1], kv[0]))[0] for k, n in counts.items() if n >= 2}
        self.spelling, seen = {}, {}
        for n in names:
            hit = self._raw(n)
            seen.setdefault(key(hit), {}).setdefault(hit, 0)
            seen[key(hit)][hit] += 1
        self.spelling = {k: _most(v) for k, v in seen.items()}

    @staticmethod
    def _word(name):
        m = _FIRST.match(name.strip())
        w = m.group() if m else ""
        return w if len(w) >= 3 and re.search(r"[a-z]", w, re.I) and not re.search(r"\d", w) \
            and w.lower() not in _NOT_A_CUSTOMER else ""

    def _known_start(self, name):
        s = _spaced(name)
        for k in self.order:
            if s == k or s.startswith(k + " "):
                return self.known[k]
        m = _FIRST.match(name.strip())                       # "AcmeApparel_0123" for "Acme Apparel"
        return self.compact.get(_spaced(m.group()).replace(" ", "")) if m else None

    def __call__(self, name, folder="", file_name=""):
        """The customer, spelled as most of that customer's files spell it ("shopify_..." shows as Shopify)."""
        hit = self._raw(name, folder, file_name)
        return self.spelling.get(key(hit), hit)

    def _raw(self, name, folder="", file_name=""):
        job, rest = _job_copy(name)
        team = underscore(rest)
        hit = team and (self.known.get(_spaced(team)) or self.compact.get(_spaced(team).replace(" ", "")))
        if not hit and (not team or re.search(r"\d", team)):    # "Acme Apparel 2x1_old": not the team's naming
            hit = self._known_start(rest)
        hit = hit or team
        if hit:
            return hit
        hit = _plain_first(rest) or (folder or "").split("/")[0].strip()
        if hit:
            return hit
        used = self.used.get((file_name or rest + ".btw").lower()) or (self.jobs.get(job) if job else None) \
            or next((self.upcs[d.lstrip("0")] for d in re.findall(r"(?<!\d)\d{11,14}(?!\d)", rest)
                     if d.lstrip("0") in self.upcs), None)
        if used:
            return self.known.get(_spaced(used), used.strip())
        w = self._word(rest)
        return self.shared.get(w.lower(), OTHER) if w else OTHER


def key(text):
    """A customer name as it is compared: capitals and extra spaces don't matter."""
    return " ".join((text or "").split()).casefold()


def label(name, folder="", who=None):
    """What two versions of one label have in common, or None when the name says nothing."""
    name = _job_copy(name)[1]
    first, dash, rest = name.partition(" - ")
    rest = rest if dash and first.strip() else name
    if underscore(name):
        rest = name.partition("_")[2]
    rest = _COPY_NUMBER.sub(" ", _DATE.sub(" ", rest.lower()))
    words = [w for w in re.split(r"[^a-z0-9.]+", rest) if w.strip(".")]
    kept, skip = [], False
    for i, w in enumerate(words):
        if skip:                                            # the number after "rev"
            skip = False
            continue
        if w in _VERSION_WORDS and i + 1 < len(words) and words[i + 1].isdigit():
            skip = True
        elif w not in _NOISE and not _VERSION.fullmatch(w):
            kept.append(w.lstrip("0") if re.fullmatch(r"\d{12,14}", w) else w)   # a UPC with or without its leading zeros
    return (key((who or customer)(name, folder)), " ".join(kept)) if kept else None


def by_label(rows, who=None):
    """{label: its templates, newest first}. Rows need name, folder and file_mtime; ones without a date are left out."""
    out = {}
    for r in rows:
        k = label(r["name"], r["folder"], who)
        if k and r.get("file_mtime"):
            out.setdefault(k, []).append(r)
    for group in out.values():
        group.sort(key=lambda r: (r["file_mtime"], r["id"]), reverse=True)
    return out


def newer(row, groups, exists=lambda path: True, who=None):
    """The newest template of the same label that was changed after this one, or None. `exists` skips files that are gone."""
    if not row.get("file_mtime"):
        return None
    for r in groups.get(label(row["name"], row["folder"], who), []):
        if r["file_mtime"] <= row["file_mtime"]:
            return None
        if r["id"] != row["id"] and exists(r["file_path"]):
            return r
    return None


def customers(rows, who=None, goes_by=lambda name: name):
    """The customer list: name as most files spell it, how many templates, last change, how many are older versions,
    and the folder most of them are in. goes_by: the name to list a customer under (customer_names.current)."""
    pick = who or customer
    groups, by = by_label(rows, who), {}
    for r in rows:
        name = goes_by(pick(r["name"], r["folder"]))
        c = by.setdefault(key(name), {"names": {}, "folders": {}, "count": 0, "older": 0, "latest": None})
        c["names"][name] = c["names"].get(name, 0) + 1
        c["folders"][r["folder"]] = c["folders"].get(r["folder"], 0) + 1
        c["count"] += 1
        c["older"] += newer(r, groups, who=who) is not None
        c["latest"] = max(c["latest"] or "", r.get("file_mtime") or "") or None
    out = [{"name": _most(c["names"]), "folder": _most(c["folders"]), "count": c["count"], "older": c["older"],
            "latest": c["latest"]} for c in by.values()]
    return sorted(out, key=lambda c: (c["name"] == OTHER, c["name"].casefold()))
