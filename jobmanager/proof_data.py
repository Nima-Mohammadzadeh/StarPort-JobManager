"""
proof_data.py: does the job's data file match the proof the customer approved?
=============================================================================
A proof made in the builder keeps the label it was drawn from (proof_versions.spec): UPC, EPC scheme, filter, company
prefix, first serial and number of labels. The app works out the same tags from it as static/proofs/label-engine.js does,
reads the job's real data file and compares the two, every row. A proof that is only a PDF can't be compared, and says so.

The data file is only ever read: its bytes are copied into memory and it is closed at once, so BarTender and Excel can keep
using it. Nothing here takes, checks out or writes a serial number.

When someone says a difference is right, that is one row in job_ready (line "proof_data"). It names what was different, so
another file, or another proof, asks again.
"""
import hashlib
import json
import os
import re
import threading

from jobmanager import data_rolls as DATA_ROLLS
from jobmanager.output.generators import GO2_SHEET, production_qty, upc_check_digit
from safe import explain

LINE = "proof_data"                     # its row in job_ready
MAX_MB = 100
_GROUPS = 20                            # different kinds of tag kept apart in one file; the rest are only counted
_ADDED = re.compile(r"_ADD\d+", re.I)
_HEX = re.compile(r"[0-9A-F]+")

# ---------------------------------------------------------------- the tags a proof promises
# GS1 EPC Tag Data Standard. Index = partition value, for a company prefix of 12 to 6 digits.
_PREFIX_BITS = (40, 37, 34, 30, 27, 24, 20)
_REF_BITS = {"sgtin": (4, 7, 10, 14, 17, 20, 24), "grai": (4, 7, 10, 14, 17, 20, 24),
             "sscc": (18, 21, 24, 28, 31, 34, 38), "giai": (42, 45, 48, 52, 55, 58, 62)}
_SCHEMES = {"SGTIN-96": "sgtin", "SGTIN-198": "sgtin198", "SSCC-96": "sscc", "GRAI-96": "grai", "GIAI-96": "giai", "PFX": "pfx"}
_FILTERS = {"sgtin": (1, 0, 2, 3, 4, 5, 6, 7), "sgtin198": (1, 0, 2, 3, 4, 5, 6, 7), "sscc": (0, 2, 6), "grai": (0,), "giai": (0, 1)}
_HEADER = {"sgtin": 0x30, "sgtin198": 0x36, "sscc": 0x31, "grai": 0x33, "giai": 0x34}
_BY_HEADER = {v: k for k, v in _HEADER.items()}
_NAMES = {v: k for k, v in _SCHEMES.items()}


class Unclear(ValueError):
    """The label saved with the proof doesn't say enough to work out its tags."""


def _digits(v):
    return re.sub(r"[^0-9]", "", str(v or ""))


def _gtin14(raw):
    d = _digits(raw)
    if len(d) == 11:
        d += str(upc_check_digit(d))
    if not 12 <= len(d) <= 14 or upc_check_digit(d[:-1]) != int(d[-1]):
        return ""
    return d.zfill(14)


def _shown_upc(g14):
    """A 14-digit number the way people know it: 12 digits for a UPC, 13 for an EAN."""
    return g14[2:] if g14.startswith("00") else g14[1:] if g14.startswith("0") else g14


class Plan:
    """The tags one proof promises: make(serial) is the EPC, split(epc) is (what every tag shares, its serial)."""

    def __init__(self, spec):
        f = {k: str(v) if v is not None else "" for k, v in spec["fields"].items()}
        get = lambda k, default="": f.get(k, default).strip()
        self.fam = _SCHEMES.get(get("scheme"), "sgtin")
        self.g14 = "" if (spec.get("checks") or {}).get("nsUpc") else _gtin14(get("upc"))
        if not re.fullmatch(r"[0-9]+", get("serial", "26000000001")):
            raise Unclear("it has no starting serial number")
        self.start = int(get("serial", "26000000001"))
        try:
            self.qty = max(0, int(float(get("qty") or 0)))
        except (ValueError, OverflowError):
            self.qty = 0
        if self.fam == "pfx":
            self.prefix = re.sub(r"\s", "", get("hexprefix")).upper()
            self.length = 32 if get("epcbits") == "128" else 24
            self.dec = get("serfmt") == "dec"
            self.room = self.length - len(self.prefix)
            if not _HEX.fullmatch(self.prefix) or self.room < 1:
                raise Unclear("it has no customer EPC prefix")
        else:
            self._gs1(get, spec)
        self.first = self.make(self.start)
        self.last = self.make(self.start + self.qty - 1) if self.qty else None
        self.key = self.split(self.first)[0]
        self.facts = self.describe(self.first)
        self.id = json.dumps([self.fam, self.first, self.qty, self.g14, getattr(self, "text", ""), getattr(self, "dec", "")])

    def _gs1(self, get, spec):
        body, choices = self.g14[1:13], _FILTERS[self.fam]
        # Before version 2, UPC labels always used filter 1, whatever was left in the field (cleanSpec in label-engine.js).
        old = not (isinstance(spec.get("v"), (int, float)) and spec["v"] >= 2) and self.fam.startswith("sgtin")
        self.filter = next((n for n in choices if str(n) == get("filter", "1") and not old), choices[0])
        if self.fam.startswith("sgtin") and not self.g14:
            raise Unclear("it has no UPC")
        cp = _digits(get("gcp"))
        if self.fam.startswith("sgtin"):
            if cp and not body.startswith(cp) and body.startswith("0" + cp):
                cp = "0" + cp                       # a U.P.C. company prefix, without its leading 0
            cp = cp or body[:int(_digits(get("plen")) or 0)]
        if not 6 <= len(cp) <= 12 or self.fam.startswith("sgtin") and not body.startswith(cp):
            raise Unclear("its company prefix is missing or doesn't go with its UPC")
        self.cp, p = cp, 12 - len(cp)
        self.head = ((((_HEADER[self.fam] << 3) | self.filter) << 3 | p) << _PREFIX_BITS[p]) | int(cp)
        self.p = p
        if self.fam.startswith("sgtin"):
            self.head = (self.head << _REF_BITS["sgtin"][p]) | int(self.g14[0] + body[len(cp):])
            self.text = get("sertext")
        elif self.fam == "grai":
            asset = _digits(get("assettype"))
            if len(asset) != p:
                raise Unclear("its asset type is missing")
            self.head = (self.head << _REF_BITS["grai"][p]) | int(asset or 0)
        elif self.fam == "sscc":
            self.ext = get("ssccext") or "0"
            if not re.fullmatch(r"[0-9]", self.ext):
                raise Unclear("its extension digit is missing")

    def make(self, serial):
        if self.fam == "pfx":
            tail = str(serial) if self.dec else format(serial, "X")
            if len(tail) > self.room:
                raise Unclear("its serials don't fit in the EPC")
            return self.prefix + tail.zfill(self.room)
        if self.fam == "sgtin198":
            text = self.text + str(serial)
            if len(text) > 20 or not text.isascii():
                raise Unclear("its serials don't fit in the EPC")
            n = self.head
            for i in range(20):
                n = n << 7 | (ord(text[i]) if i < len(text) else 0)
            return format(n << 10, "052X")          # 198 bits, filled up to a whole number of 16-bit words
        if self.fam == "sscc":
            width = 16 - len(self.cp)
            bits, value, end = _REF_BITS["sscc"][self.p], int(self.ext + str(serial).zfill(width)), 24
            if len(str(serial)) > width:
                raise Unclear("its serials don't fit in the EPC")
        else:
            bits, value, end = _REF_BITS["giai"][self.p] if self.fam == "giai" else 38, serial, 0
            if value >> bits:
                raise Unclear("its serials don't fit in the EPC")
        return format((self.head << bits | value) << end, "024X")

    def split(self, epc):
        """(what this tag shares with the others, its serial or None). Tags of this proof all have the same first part."""
        if not _HEX.fullmatch(epc):
            return ("no EPC" if not epc else "not hex"), None
        if self.fam == "pfx":
            head, tail = epc[:len(self.prefix)], epc[len(self.prefix):]
            if len(epc) != self.length or self.dec and not tail.isdigit():
                return (head, len(epc), "digits" if tail.isdigit() else "letters"), None
            return (head, len(epc)), int(tail, 10 if self.dec else 16)
        n = int(epc, 16)
        if self.fam == "sgtin198":
            if len(epc) not in (50, 52):
                return (epc[:15], len(epc)), None
            n >>= len(epc) * 4 - 198
            text = "".join(chr(n >> 7 * i & 127) for i in range(19, -1, -1)).rstrip("\0")
            number = text[len(self.text):]
            fits = text.startswith(self.text) and number.isascii() and number.isdigit()
            return (n >> 140, text[:len(self.text)] if fits else "other"), int(number) if fits else None
        if len(epc) != 24:
            return (epc[:15], len(epc)), None
        if self.fam == "sscc":
            width, ref = 16 - len(self.cp), n >> 24 & (1 << _REF_BITS["sscc"][self.p]) - 1
            return (n >> 24 + _REF_BITS["sscc"][self.p], ref // 10 ** width, n & 0xFFFFFF), ref % 10 ** width
        bits = _REF_BITS["giai"][self.p] if self.fam == "giai" else 38
        return n >> bits, n & (1 << bits) - 1

    def describe(self, epc):
        """{name: words} for what a tag says about itself, apart from its serial."""
        if not _HEX.fullmatch(epc):
            return {"Kind of tag": "No EPC" if not epc else f"Not an EPC ({epc[:12]})"}
        if self.fam == "pfx":
            out = {"EPC starts with": epc[:len(self.prefix)], "EPC length": f"{len(epc)} characters"}
            if self.dec:
                out["Serial"] = "Decimal digits" if epc[len(self.prefix):].isdigit() else "Has letters"
            return out
        return decode(epc, getattr(self, "text", ""))


def decode(epc, text=""):
    """What a GS1 tag says, by the standard. text: the letters its serials should start with (SGTIN-198)."""
    fam = _BY_HEADER.get(int(epc[:2], 16)) if len(epc) >= 2 else None
    bits = len(epc) * 4
    if not fam or (len(epc) not in (50, 52) if fam == "sgtin198" else len(epc) != 24):
        return {"Kind of tag": f"Not a standard tag ({len(epc)} characters, starts with {epc[:6]})"}
    n = int(epc, 16)
    at = lambda skip, size: n >> bits - skip - size & (1 << size) - 1
    out, p = {"Kind of tag": _NAMES[fam]}, at(11, 3)
    if p > 6:
        return {"Kind of tag": f"{_NAMES[fam]} that can't be read"}
    plen, after = 12 - p, 14 + _PREFIX_BITS[p]
    cp = str(at(14, _PREFIX_BITS[p])).zfill(plen)
    if fam.startswith("sgtin"):
        ref = str(at(after, _REF_BITS["sgtin"][p])).zfill(p + 1)
        body = ref[0] + cp + ref[1:]
        out["UPC"] = _shown_upc(body + str(upc_check_digit(body))) if len(body) == 13 else "Can't be read"
    out["Filter"] = str(at(8, 3))
    out["Company prefix"] = cp
    if fam == "grai":
        out["Asset type"] = str(at(after, _REF_BITS["grai"][p])).zfill(p) if p else "None"
    if fam == "sscc":
        out["Extension digit"] = str(at(after, _REF_BITS["sscc"][p])).zfill(17 - plen)[0]
    if text:
        serial = "".join(chr(at(58 + 7 * i, 7)) for i in range(20)).rstrip("\0")
        out["Serial starts with"] = text if serial.startswith(text) and serial[len(text):].isdigit() else serial[:len(text)] or "Nothing"
    return out


# ---------------------------------------------------------------- the data file
_cache, _cache_lock = {}, threading.Lock()


def _upc_column(header):
    low = [h.lower() for h in header]
    return next((i for i, h in enumerate(low) if re.search(r"\b(upc|gtin|ean)\b", h)), None)


def _signature(path):
    st = os.stat(path)
    return path, st.st_mtime_ns, st.st_size


def scan(path, plan, epc_header=None):
    """One data file, every row: {"rows", "groups": {shared part: [rows, first row number, an EPC]}, "more", "upcs", "first", "last"}.
    first and last are (EPC, serial). Kept until the file changes. Raises DataFileError or OSError."""
    key = (*_signature(path), plan.id, epc_header)
    with _cache_lock:
        if key in _cache:
            return _cache[key]
    if key[2] > MAX_MB * 1024 * 1024:
        raise DATA_ROLLS.DataFileError(f"{os.path.basename(path)} is over {MAX_MB} MB, too big to compare")
    with open(path, "rb") as fh:
        raw = fh.read()
    it = DATA_ROLLS.iter_rows(path, raw)
    header, row = next(it, None), next(it, None)
    if row is None:
        raise DATA_ROLLS.DataFileError(f"{os.path.basename(path)} has no rows")
    col = DATA_ROLLS.guess_columns(header, [row], epc_header)["epc"]
    if col is None:
        raise DATA_ROLLS.DataFileError(f"{os.path.basename(path)} has no EPC column")
    upc_col, groups, upcs = _upc_column(header), {}, {}
    out = {"rows": 0, "groups": groups, "more": 0, "upcs": upcs, "first": None, "last": None}
    while row is not None:
        out["rows"] += 1
        epc = re.sub(r"[\s\-]", "", row[col]).upper() if col < len(row) else ""
        shared, serial = plan.split(epc)
        if shared in groups:
            groups[shared][0] += 1
        elif len(groups) < _GROUPS or shared == plan.key:
            groups[shared] = [1, out["rows"], epc]
        else:
            out["more"] += 1
        out["first"], out["last"] = out["first"] or (epc, serial), (epc, serial)
        if upc_col is not None:
            upc = row[upc_col] if upc_col < len(row) else ""
            if upc in upcs:
                upcs[upc][0] += 1
            elif len(upcs) < _GROUPS:
                upcs[upc] = [1, out["rows"]]
        row = next(it, None)
    with _cache_lock:
        if len(_cache) > 300:
            _cache.clear()
        _cache[key] = out
    return out


# ---------------------------------------------------------------- side by side
def _line(name, proof, file, same, note=""):
    """same: True, False, or None when there is nothing to hold it against."""
    return {"name": name, "proof": proof, "file": file, "same": same, "note": note}


def _values(found, total):
    """{value: [rows, where the first one is]} in words, the most common first."""
    if len(found) == 1:
        return next(iter(found))
    parts = [f"{v} ({n:,} row{'s' if n > 1 else ''}, first at {where})" for v, (n, where) in sorted(found.items(), key=lambda x: -x[1][0])]
    return "; ".join(parts[:3]) + (f"; and {len(parts) - 3} more" if len(parts) > 3 else "")


def _count(found, value, rows, where):
    found.setdefault(value, [0, where])[0] += rows


def compare(plan, files, job, used):
    """The lines people see. files: [(name, scan)] in the order they are loaded. used(serial): was this serial taken by an earlier order?"""
    lines, total, many = [], sum(s["rows"] for _, s in files), len(files) > 1
    at = lambda name, row: f"row {row + 1:,}" + (f" of {name}" if many else "")       # as Excel numbers it, under the header
    tags = [(plan.describe(epc), rows, at(name, row)) for name, s in files for rows, row, epc in s["groups"].values()]
    for name, want in plan.facts.items():
        found = {}
        for facts, rows, where in tags:
            if name in facts:
                _count(found, facts[name], rows, where)
        if found:
            lines.append(_line(name, want, _values(found, total), set(found) == {want}))
        else:
            lines.append(_line(name, want, "Can't tell from this file", False))
    if plan.g14:
        found = {}
        for name, s in files:
            for upc, (rows, row) in s["upcs"].items():
                g = _gtin14(upc.zfill(12)) if upc.isascii() and upc.isdigit() else ""         # Excel drops the zeros in front
                _count(found, _shown_upc(g) if g else upc or "Blank", rows, at(name, row))
        want = _shown_upc(plan.g14)
        if found:
            lines.append(_line("UPC column", want, _values(found, total), set(found) == {want}))
    wrong = sum(rows for _, s in files for k, (rows, *_) in s["groups"].items() if k != plan.key) + sum(s["more"] for _, s in files)
    lines.append(_line("Rows checked", "Every tag for this proof", f"{total:,} row{'s' if total != 1 else ''}"
                       + (f", {wrong:,} not for this proof" if wrong else ", all for this proof"), not wrong))
    return lines + _ends(plan, files, job, used)


def _ends(plan, files, job, used):
    """The first and last tag. Added data comes later with its own serials, so only the job's first files count."""
    own = [s for name, s in files if not _ADDED.search(name)] or [s for _, s in files]
    (first, a), (last, b) = own[0]["first"], own[-1]["last"]
    tag = lambda epc, serial: epc if serial is None else f"{epc}, serial {serial:,}"
    want_first = tag(plan.first, plan.start)
    end = plan.start + plan.qty - 1
    want_last = tag(plan.last, end) if plan.last else "No number of labels on the proof"
    if job.get("data_sheet") == GO2_SHEET and not job.get("upc"):
        note = "This customer's numbers are random, so there is no first or last tag to compare."
        return [_line("First tag", want_first, first, None, note), _line("Last tag", want_last, last, None)]
    if first != plan.first and a is not None and a > plan.start and used(plan.start):
        note = "An earlier order used the proof's first tag. Serials are never used twice, so this order goes on after it."
        return [_line("First tag", want_first, tag(first, a), None, note), _line("Last tag", want_last, tag(last, b), None)]
    out = [_line("First tag", want_first, tag(first, a), first == plan.first,
                 "The serial is right. The tag differs because of the lines above." if first != plan.first and a == plan.start else "")]
    if not plan.last:
        return out + [_line("Last tag", want_last, tag(last, b), None)]
    if b is None or own[-1]["last"][0] and plan.split(last)[0] != plan.key:
        return out + [_line("Last tag", want_last, tag(last, b), last == plan.last)]
    extra, allowed = b - end, production_qty(plan.qty, job.get("overage_pct") or 0) - plan.qty
    note = "" if not extra else f"{extra:,} more than the proof" + (", the job's overage" if extra <= allowed else "") if extra > 0 else f"Ends {-extra:,} before the proof does"
    return out + [_line("Last tag", want_last, tag(last, b), 0 <= extra <= allowed, note)]


# ---------------------------------------------------------------- a job
OPEN = ("Pending", "In Progress", "On Hold")


def _answer(conn, job, state, title, text, key=None, lines=(), files=(), proof="", version_id=None):
    row = conn.execute("SELECT * FROM job_ready WHERE job_id=? AND line=?", (job["id"], LINE)).fetchone() if key else None
    ok = {"by": row["done_by"], "at": row["done_at"]} if row and row["answer"] == key else None
    return {"state": state, "title": title, "text": text, "key": key, "lines": list(lines), "files": list(files), "proof": proof,
            "version_id": version_id, "ok": ok, "asks": bool(key) and not ok}


def view(conn, job, epc_header, used):
    """How the job's data file compares with its proof, or None when there is nothing to say (no proof in the job, or the job is over).
    state: same, different, unread (the file can't be read now), nofile, or pdf (the proof doesn't say enough to compare).
    asks: different or unread, and nobody has said yet that it is right. used(serial): see compare()."""
    if job["status"] not in OPEN or job.get("archived_at") or not job.get("proof_pf"):
        return None
    v = conn.execute("SELECT id, n, source, spec FROM proof_versions WHERE pf_number=?", (job["proof_pf"],)).fetchone()
    proof = f"{job['proof_pf']}" + (f" (v{v['n']})" if v else "")
    say = lambda state, title, text, **k: _answer(conn, job, state, title, text, proof=proof, version_id=v["id"] if v else None, **k)
    if not v or v["source"] != "builder" or not v["spec"]:
        return say("pdf", "Data not compared with the proof",
                   "This proof is only a PDF, so the app can't read its numbers. Compare the data file with it by eye")
    try:
        plan = Plan(json.loads(v["spec"]))
    except (Unclear, ValueError, KeyError, TypeError, AttributeError) as e:
        return say("pdf", "Data not compared with the proof", "The app can't work out this proof's tags"
                   + (f": {explain(e)}" if isinstance(e, Unclear) else "") + ". Compare the data file with it by eye")
    unread = lambda why: say("unread", "The data file could not be compared with the proof", why, key=f"unread:{job['proof_pf']}")
    folder = job.get("folder_path")
    if not folder or not os.path.isdir(folder):
        return unread("The job folder can't be reached right now")
    files, name = [], ""
    try:
        for name in DATA_ROLLS.list_files(folder):
            files.append((name, scan(os.path.join(folder, "Data", name), plan, epc_header)))
        lines = compare(plan, files, job, used) if files else []
    except DATA_ROLLS.DataFileError as e:
        return unread(explain(e))
    except Exception:                               # open in Excel, damaged, or the share just dropped
        return unread(f"{name or 'The Data folder'} can't be read right now. It may be open in Excel, or damaged")
    if not files:
        return say("nofile", "Data not compared with the proof", "There is no data file in the job's Data folder yet")
    names = [n for n, _ in files]
    wrong = [l for l in lines if l["same"] is False]
    if not wrong:
        rows = sum(s["rows"] for _, s in files)
        return say("same", "Data matches the approved proof", f"{rows:,} row{'s' if rows != 1 else ''} checked", lines=lines, files=names)
    key = hashlib.sha256(json.dumps([job["proof_pf"], names, [[l["name"], l["proof"], l["file"]] for l in lines]]).encode()).hexdigest()[:20]
    return say("different", "The data file does not match the approved proof", "Different: " + ", ".join([l["name"] for l in wrong if l["name"] != "Rows checked"] or ["Rows checked"]),
               key=key, lines=lines, files=names)


def accept(conn, job, seen, who, now):
    """Someone looked at the difference and says the data is right. Returns the words for the activity log."""
    conn.execute("INSERT OR REPLACE INTO job_ready (job_id, line, answer, done_by, done_at) VALUES (?,?,?,?,?)",
                 (job["id"], LINE, seen["key"], who, f"{now:%Y-%m-%d %H:%M:%S}"))
    return (f"data file is right although it could not be compared with proof {seen['proof']}" if seen["state"] == "unread"
            else f"data file is right although it differs from proof {seen['proof']}. {seen['text']}")
