"""
Picking the BarTender template for a new job from the UPC, customer, size, item code and history.
"""
import os
import re
import time

import db as DB
from services.template_library import sync_templates, template_of_job_copy, tpl_newer_map, tpl_root
from services.template_pictures import folder_pic, pic_index, thumb_ids


# Master Templates are named "<Customer> - <UPC>.btw" (most of them) or
# "<Customer> - <size / description>.btw". The UPC decides; customer, size, part #
# and what was used last time for this UPC break ties and cover the rest.
_GENERIC = {"label", "labels", "products", "product", "master", "file", "inc", "llc", "co",
            "corp", "company", "the", "group", "solutions", "systems", "system", "tech", "and"}


def _norm(t):
    return re.sub(r"[^a-z0-9]", "", (t or "").lower())


def _tokens(t):
    return {w for w in re.findall(r"[a-z0-9]+", (t or "").lower()) if len(w) >= 3 and w not in _GENERIC}


def _sizes(text):
    """All 'W x H' sizes in a string, as sorted float pairs."""
    out = []
    parts, used = re.split("[xX×]", text or ""), 0      # used: characters of a part already read as the second number
    for left, right in zip(parts, parts[1:]):
        left, used = left[used:].rstrip(), 0
        start = _number_start(left)
        b = re.match(r"\s*(\d*\.?\d+)", right)
        if start == len(left) or not b:
            continue
        out.append(tuple(sorted((float(left[start:]), float(b.group(1))))))
        used = b.end()
    return out


def _number_start(s):
    """Where the number at the end of s starts (len(s) if there is none). Reads each character once, so a very
    long name can't tie up the server."""
    i = len(s)
    while i and s[i - 1].isdecimal():
        i -= 1
    if i < len(s) and i and s[i - 1] == ".":
        i -= 1
        while i and s[i - 1].isdecimal():
            i -= 1
    return i


def _upc_forms(upc):
    """12-digit UPC plus the forms it shows up as in file names."""
    return {"exact": [upc], "variant": list({upc.lstrip("0"), "0" + upc, "00" + upc} - {upc, ""})}


def match_templates(upc="", customer="", label_size="", part_number="", limit=8):
    upc, part_number = (upc or "").strip(), (part_number or "").strip()
    with DB.connect() as conn:
        rows = [dict(r) for r in conn.execute("SELECT id, name, file_path FROM btw_templates WHERE active=1")]
        used_upc, used_cust = {}, {}
        if upc or customer:
            for r in conn.execute("""SELECT upc, customer, template_path FROM jobs
                                 WHERE template_path IS NOT NULL ORDER BY id DESC"""):
                base = template_of_job_copy(r["template_path"])
                if upc and r["upc"] == upc:
                    used_upc[base.lower()] = used_upc.get(base.lower(), 0) + 1
                if customer and _norm(r["customer"]) == _norm(customer):
                    used_cust[base.lower()] = used_cust.get(base.lower(), 0) + 1

    forms = _upc_forms(upc) if re.fullmatch(r"\d{12}", upc) else {"exact": [], "variant": []}
    c_norm, c_tok = _norm(customer), _tokens(customer)
    sizes = _sizes(label_size)
    out = []
    for t in rows:
        fname = re.split(r"[\\/]", t["file_path"])[-1]
        stem = fname[:-4] if fname.lower().endswith(".btw") else fname
        t_cust = stem.split(" - ", 1)[0]
        digits = set(re.findall(r"\d{11,14}", stem))
        score, why = 0, []
        if any(f in digits for f in forms["exact"]):
            score += 200; why.append("UPC")
        elif any(f in digits for f in forms["variant"]):
            score += 180; why.append("UPC (other format)")
        elif digits and forms["exact"]:
            score -= 40                 # a template for a different UPC
        if used_upc.get(fname.lower()):
            score += 150; why.append("Used before for this UPC")
        tc = _norm(t_cust)
        if c_norm and tc and (tc == c_norm or tc in c_norm or c_norm in tc):
            score += 40; why.append("Customer")
        elif c_tok and c_tok & _tokens(t_cust + " " + t["name"]):
            score += 20; why.append("Customer (partial)")
        if sizes and any(abs(a[0] - b[0]) <= 0.03 and abs(a[1] - b[1]) <= 0.03
                         for a in sizes for b in _sizes(stem)):
            score += 30; why.append("Label size")
        if len(part_number) >= 4 and _norm(part_number) in _norm(stem):
            score += 60; why.append("Item code")
        if "customer" in " ".join(why).lower():
            if used_cust.get(fname.lower()):
                score += 15; why.append("Used before for this customer")
            if "master file" in stem.lower():
                score += 5
        if score >= 20 and why:
            out.append({"id": t["id"], "name": t["name"], "file_path": t["file_path"],
                        "file_name": fname, "score": score, "reasons": why})
    out.sort(key=lambda r: (-r["score"], r["file_name"].lower()))
    seen, uniq = {}, []
    for r in out:                       # same file listed twice (old and new path): keep one
        k = r["file_name"].lower()
        if k in seen:
            if not os.path.isfile(seen[k]["file_path"]) and os.path.isfile(r["file_path"]):
                seen[k].update(id=r["id"], file_path=r["file_path"], name=r["name"])
            continue
        seen[k] = r; uniq.append(r)
    out = _prefer_newest(uniq)[:limit]

    thumbs, pics = thumb_ids(), pic_index()
    for r in out:
        st = thumbs.get(str(r["id"]))
        r["has_thumb"] = st is True or st == "uploaded" or bool(folder_pic(r, pics))
        r.setdefault("newer", None)

    auto, confidence, ambiguous = None, None, False
    if out:
        top = out[0]
        tied = len(out) > 1 and out[1]["score"] == top["score"]
        if top["score"] >= 150:
            confidence = "upc" if top["reasons"][0].startswith("UPC") else "history"
            ambiguous = tied
            auto = None if tied else top["id"]
        elif top["score"] >= 70 and not tied:
            confidence, auto = "guess", top["id"]
    return {"candidates": out, "auto_id": auto, "confidence": confidence, "ambiguous": ambiguous}


def _prefer_newest(cands):
    """An older file for the same label (same customer and UPC or description) never wins over
    the newest one: it drops below it with a note, and the newest one is added if it wasn't listed."""
    if not cands:
        return cands
    root = tpl_root()
    with DB.connect() as conn:
        every = [dict(r) for r in conn.execute("SELECT id, name, file_path, file_mtime FROM btw_templates WHERE active=1")]
    newer = tpl_newer_map(every, root)
    by_id = {r["id"]: r for r in every}
    listed = {c["id"]: c for c in cands}
    for c in list(cands):
        n = newer.get(c["id"])
        if not n:
            continue
        c["newer"] = n
        if n["id"] not in listed:
            row = by_id[n["id"]]
            listed[n["id"]] = dict(c, id=n["id"], name=row["name"], file_path=row["file_path"],
                                   file_name=os.path.basename(row["file_path"]), newer=None,
                                   reasons=["Newest file"] + [r for r in c["reasons"] if not r.startswith("Used before")])
            cands.append(listed[n["id"]])
        top = listed[n["id"]]
        if "Newest file" not in top["reasons"]:
            top["reasons"] = top["reasons"] + ["Newest file"]
        top["score"] = max(top["score"], c["score"])
        c["score"] = top["score"] - 1
        c["reasons"] = ["Older version"] + c["reasons"]
    cands.sort(key=lambda r: (-r["score"], r.get("newer") is not None, r["file_name"].lower()))
    return cands


_last_sync = {"t": 0.0}


def match_templates_fresh(upc="", customer="", label_size="", part_number=""):
    """match_templates, but if the UPC isn't in the index yet, rescan Master Templates
    (at most once a minute) so a template saved there minutes ago is still found."""
    m = match_templates(upc, customer, label_size, part_number)
    upc_hit = any(r.startswith("UPC") for c in m["candidates"] for r in c["reasons"])
    if re.fullmatch(r"\d{12}", upc or "") and not upc_hit and time.time() - _last_sync["t"] > 60:
        _last_sync["t"] = time.time()
        try:
            r = sync_templates()
            if r.get("added") or r.get("repointed"):
                m = match_templates(upc, customer, label_size, part_number)
        except Exception:
            pass
    return m
