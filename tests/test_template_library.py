"""Templates page: customers list, last-modified dates, "a newer file exists", and previews
pulled out of the .btw files themselves."""
import io
import os
import random
import struct
import time
import zipfile
import zlib

import pytest

import template_preview as TPV


def png(w, h, noisy=False, seed=1):
    rnd = random.Random(seed)
    raw = b"".join(b"\x00" + (bytes(rnd.randrange(256) for _ in range(w * 3)) if noisy else b"\x80" * (w * 3))
                   for _ in range(h))
    chunk = lambda t, d: struct.pack(">I", len(d)) + t + d + struct.pack(">I", zlib.crc32(t + d) & 0xFFFFFFFF)
    return (TPV.PNG_SIG + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(raw)) + chunk(b"IEND", b""))


def jpeg(w, h):
    """Not a decodable picture, but every marker a real baseline JPEG has, in order."""
    seg = lambda m, d: b"\xFF" + bytes([m]) + struct.pack(">H", len(d) + 2) + d
    return (b"\xFF\xD8" + seg(0xE0, b"JFIF\x00\x01\x01\x00\x00\x01\x00\x01\x00\x00")
            + seg(0xC0, struct.pack(">BHHB", 8, h, w, 1) + b"\x01\x11\x00")
            + seg(0xDA, b"\x01\x01\x00\x00\x3F\x00") + b"\x12\x34\xFF\x00\x56\xFF\xD0\x78" + b"\xFF\xD9")


def dib(w, h):
    stride = ((w * 24 + 31) // 32) * 4
    return struct.pack("<IiiHHIIiiII", 40, w, h, 1, 24, 0, stride * h, 2835, 2835, 0, 0) + b"\xEE" * (stride * h)


def junk(n, seed=7):
    return random.Random(seed).randbytes(n)


# ── finding a picture inside a file ─────────────────────────────────────────────
def test_png_inside_a_flat_file_is_found_and_the_largest_wins():
    small, big = png(40, 20), png(240, 120)
    data = b"BTW\x00" + junk(5000) + small + junk(3000, 2) + big + junk(800, 3)
    img, mime = TPV.find_preview_in_bytes(data)
    assert (img, mime) == (big, "image/png")


def test_random_bytes_have_no_preview():
    assert TPV.find_preview_in_bytes(junk(400_000)) is None


def test_tiny_icons_are_ignored():
    assert TPV.find_preview_in_bytes(junk(100) + png(16, 16) + junk(100)) is None


def test_jpeg_and_bare_bitmap_are_found():
    j = jpeg(300, 150)
    assert TPV.find_preview_in_bytes(junk(2000) + j + junk(2000, 4)) == (j, "image/jpeg")
    img, mime = TPV.find_preview_in_bytes(junk(999) + dib(120, 60) + junk(500, 5))
    assert mime == "image/bmp" and img[:2] == b"BM"
    size, _, off = struct.unpack("<IIi", img[2:14])
    assert size == len(img) and off == 54


def test_picture_in_a_zip_package():
    p = png(200, 100)
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("Document.xml", "<doc/>")
        z.writestr("Thumbnail.png", p)
    assert TPV.find_preview_in_bytes(buf.getvalue()) == (p, "image/png")


def ole_file(stream):
    """A compound file holding one stream, written into every other sector in reverse order,
    so the picture's bytes are not contiguous in the file."""
    SS, END, FREE, FATSECT = 512, 0xFFFFFFFE, 0xFFFFFFFF, 0xFFFFFFFD
    stream_secs = -(-len(stream) // SS)
    total = 2 + stream_secs * 2
    data_ids = [2 + 2 * k for k in range(stream_secs)][::-1]      # chain order: last sector first
    fat = [FREE] * (SS // 4)
    fat[0], fat[1] = FATSECT, END
    for a, b in zip(data_ids, data_ids[1:] + [END]):
        fat[a] = b
    assert total <= SS // 4
    secs = [b""] * total
    secs[0] = struct.pack(f"<{SS // 4}I", *fat)

    def entry(name, kind, start, size):
        n = name.encode("utf-16-le") + b"\x00\x00"
        return (n.ljust(64, b"\x00") + struct.pack("<HBB", len(n), kind, 1) + struct.pack("<III", FREE, FREE, 1 if kind == 5 else FREE)
                + b"\x00" * 36 + struct.pack("<IQ", start, size))
    secs[1] = (entry("Root Entry", 5, END, 0) + entry("Preview", 2, data_ids[0], len(stream))).ljust(SS, b"\x00")
    for k, sid in enumerate(data_ids):
        secs[sid] = stream[k * SS:(k + 1) * SS].ljust(SS, b"\x00")
    for sid in range(total):
        if not secs[sid]:
            secs[sid] = junk(SS, sid)
    head = (TPV.OLE_MAGIC + b"\x00" * 16 + struct.pack("<HHHHH", 0x3E, 3, 0xFFFE, 9, 6) + b"\x00" * 6
            + struct.pack("<IIIIIIIII", 0, 1, 1, 0, 4096, END, 0, END, 0)
            + struct.pack("<109I", 0, *([FREE] * 108)))
    assert len(head) == 512
    return head + b"".join(secs)


def test_picture_split_across_ole_sectors_is_put_back_together():
    p = png(64, 32, noisy=True)
    assert len(p) > 4096                       # a regular stream, not the mini stream
    f = ole_file(p)
    assert p not in f                          # the raw bytes alone can't give it back
    assert TPV.find_preview_in_bytes(f) == (p, "image/png")


def test_damaged_ole_file_does_not_raise():
    f = bytearray(ole_file(png(64, 32, noisy=True)))
    f[44:48] = struct.pack("<I", 50)           # claims 50 FAT sectors
    TPV.find_preview_in_bytes(bytes(f))       # no exception


# ── the Templates page API ──────────────────────────────────────────────────────
def _put(root, rel, data=b"MOCK", age_days=0):
    p = os.path.join(root, *rel.split("/"))
    os.makedirs(os.path.dirname(p), exist_ok=True)
    with open(p, "wb") as fh:
        fh.write(data)
    t = time.time() - age_days * 86400
    os.utime(p, (t, t))
    return p


@pytest.fixture
def lib(jm, tmp_path):
    root = str(tmp_path / "Master Templates")
    _put(root, "Acme Apparel/Acme Apparel - 012345678905.btw", junk(300) + png(240, 120) + junk(300), age_days=2)
    _put(root, "Acme Apparel/Archive/Acme Apparel - 012345678905 (old layout).btw", age_days=200)
    _put(root, "Acme Apparel/Acme Apparel - 2x3 hang tag.btw", age_days=30)
    _put(root, "Acme Apparel/Acme Apparel - 2x3 hang tag copy.btw", age_days=10)
    _put(root, "Beta Foods/beta foods - 036000291452.btw", age_days=5)
    _put(root, "Generic/Blank 4x2 RFID master.btw", age_days=90)
    _put(root, "Loose file.btw", age_days=1)
    c = jm.app.app.test_client()
    assert c.post("/api/settings", json={"btw_template_dir": root}).status_code == 200
    assert c.post("/api/templates/sync").get_json()["found"] == 7
    by = {t["name"]: t for t in c.get("/api/templates?per=200").get_json()["templates"]}
    return c, root, by


def test_customers_are_grouped_from_file_names(lib):
    c, _, _ = lib
    d = c.get("/api/templates/customers").get_json()
    got = {x["name"]: x for x in d["customers"]}
    assert d["total"] == 7
    assert got["Acme Apparel"]["count"] == 4 and got["Acme Apparel"]["older"] == 2
    assert got["Acme Apparel"]["folder"] == "Acme Apparel"
    assert got["beta foods"]["count"] == 1               # the spelling the files use
    assert got["Generic"]["count"] == 1                  # no " - ": its folder
    assert got["Other"]["count"] == 1                    # top level, no " - "
    assert [x["name"] for x in d["customers"]][-1] == "Other"


def test_customer_filter_and_newest_first(lib):
    c, _, _ = lib
    d = c.get("/api/templates?per=50&customer=acme%20apparel&sort=modified&dir=desc").get_json()
    names = [t["name"] for t in d["templates"]]
    assert names == ["Acme Apparel - 012345678905", "Acme Apparel - 2x3 hang tag copy",
                     "Acme Apparel - 2x3 hang tag", "Acme Apparel - 012345678905 (old layout)"]
    assert all(t["customer"] == "Acme Apparel" for t in d["templates"])


def test_older_versions_point_at_the_newest(lib):
    c, _, by = lib
    old = c.get(f"/api/templates/{by['Acme Apparel - 012345678905 (old layout)']['id']}").get_json()
    assert old["newer"]["id"] == by["Acme Apparel - 012345678905"]["id"]
    cur = c.get(f"/api/templates/{by['Acme Apparel - 012345678905']['id']}").get_json()
    assert cur["newer"] is None and [f["name"] for f in cur["family"]] == ["Acme Apparel - 012345678905 (old layout)"]
    tag = c.get(f"/api/templates/{by['Acme Apparel - 2x3 hang tag']['id']}").get_json()
    assert tag["newer"]["name"] == "Acme Apparel - 2x3 hang tag copy"
    lone = c.get(f"/api/templates/{by['Loose file']['id']}").get_json()
    assert lone["newer"] is None and lone["family"] == []


def test_modified_date_follows_the_file_on_disk(lib):
    c, root, by = lib
    p = os.path.join(root, "Acme Apparel", "Archive", "Acme Apparel - 012345678905 (old layout).btw")
    os.utime(p, None)                                      # someone saves the old one today
    t = c.get(f"/api/templates/{by['Acme Apparel - 012345678905 (old layout)']['id']}").get_json()
    assert t["modified"][:10] == time.strftime("%Y-%m-%d")
    assert t["newer"] is None                              # it is now the newest of the two
    rows = c.get("/api/templates?per=50&customer=Acme%20Apparel").get_json()["templates"]
    assert {r["name"]: r["newer"] for r in rows}["Acme Apparel - 012345678905"]["name"].endswith("(old layout)")


def test_preview_comes_from_the_btw_and_an_upload_overrides_it(lib):
    c, _, by = lib
    tid = by["Acme Apparel - 012345678905"]["id"]
    r = c.get(f"/api/templates/{tid}/thumbnail")
    assert r.status_code == 200 and r.data == png(240, 120) and r.mimetype == "image/png"
    assert c.get(f"/api/templates/{tid}").get_json()["preview"] == "auto"
    none_id = by["Loose file"]["id"]
    assert c.get(f"/api/templates/{none_id}/thumbnail").status_code == 404
    assert c.get(f"/api/templates/{none_id}").get_json()["preview"] == "none"

    up = png(100, 50, seed=3)
    assert c.post(f"/api/templates/{tid}/thumbnail", data={"file": (io.BytesIO(up), "p.png")},
                  content_type="multipart/form-data").status_code == 200
    d = c.get(f"/api/templates/{tid}").get_json()
    assert d["preview"] == "uploaded" and d["preview_date"]
    assert c.get(f"/api/templates/{tid}/thumbnail").data == up
    assert c.delete(f"/api/templates/{tid}/thumbnail").status_code == 200
    assert c.get(f"/api/templates/{tid}/thumbnail").data == png(240, 120)


def test_list_says_which_previews_are_known(lib):
    c, _, by = lib
    tid = by["Acme Apparel - 012345678905"]["id"]
    first = {t["id"]: t for t in c.get("/api/templates?per=50").get_json()["templates"]}
    assert first[tid]["preview"] == "unknown"              # not looked at yet: the page asks for it
    c.get(f"/api/templates/{tid}/thumbnail")
    c.get(f"/api/templates/{by['Loose file']['id']}/thumbnail")
    after = {t["id"]: t for t in c.get("/api/templates?per=50").get_json()["templates"]}
    assert after[tid]["has_thumb"] and after[tid]["preview"] == "auto"
    assert not after[by["Loose file"]["id"]]["has_thumb"] and after[by["Loose file"]["id"]]["preview"] == "none"


def test_the_page_has_the_customer_pane(jm):
    c = jm.app.app.test_client()
    html, js = c.get("/").get_data(as_text=True), c.get("/static/js/app.js").get_data(as_text=True)
    assert 'id="tl-clist"' in html and 'Last modified' in js and 'id="tl-tree"' not in html


# ── bulk pictures from a zip ─────────────────────────────────────────────────────
def _zip(files):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        for name, data in files.items():
            z.writestr(name, data)
    return buf.getvalue()


def _import(c, data, apply_, replace=False):
    return c.post("/api/templates/thumbnails/import", content_type="multipart/form-data",
                  data={"file": (io.BytesIO(data), "pics.zip"), "apply": "1" if apply_ else "0",
                        "replace": "1" if replace else "0"})


def test_zip_of_pictures_matches_by_name_and_checks_before_writing(lib):
    c, _, by = lib
    hang = by["Acme Apparel - 2x3 hang tag"]["id"]
    c.post(f"/api/templates/{hang}/thumbnail", data={"file": (io.BytesIO(png(60, 30, seed=9)), "p.png")},
           content_type="multipart/form-data")
    z = _zip({"Pictures/acme apparel - 036000291452.PNG": b"x",          # no such template
              "Pictures/ACME APPAREL - 2X3 HANG TAG.png": png(80, 40, seed=4),
              "Beta Foods - 036000291452.btw.jpg": jpeg(100, 50),        # ".btw" in the name is fine
              "Blank 4x2 RFID master.png": png(90, 45, seed=5),
              "notes.txt": b"hello", "__MACOSX/._Blank 4x2 RFID master.png": b"junk", "Thumbs.db": b""})

    d = _import(c, z, apply_=False).get_json()
    assert not d["applied"]
    assert {m["template"] for m in d["matched"]} == {"beta foods - 036000291452", "Blank 4x2 RFID master"}
    assert [s["template"] for s in d["skipped"]] == ["Acme Apparel - 2x3 hang tag"]   # has a picture: not replaced
    assert d["unmatched"] == ["Pictures/acme apparel - 036000291452.PNG"]
    assert [b["file"] for b in d["bad"]] == ["notes.txt"]
    assert c.get(f"/api/templates/{by['Blank 4x2 RFID master']['id']}").get_json()["preview"] != "uploaded"

    d = _import(c, z, apply_=True).get_json()
    assert d["applied"] and len(d["matched"]) == 2
    assert c.get(f"/api/templates/{by['Blank 4x2 RFID master']['id']}/thumbnail").data == png(90, 45, seed=5)
    assert c.get(f"/api/templates/{by['beta foods - 036000291452']['id']}/thumbnail").mimetype == "image/jpeg"
    assert c.get(f"/api/templates/{hang}/thumbnail").data == png(60, 30, seed=9)      # kept

    d = _import(c, z, apply_=True, replace=True).get_json()
    assert {m["template"] for m in d["matched"]} >= {"Acme Apparel - 2x3 hang tag"}
    assert c.get(f"/api/templates/{hang}/thumbnail").data == png(80, 40, seed=4)


def test_import_refuses_a_non_zip(lib):
    c, _, _ = lib
    r = _import(c, b"not a zip", apply_=False)
    assert r.status_code == 400 and "zip" in r.get_json()["error"]


# ── the team's Template Pictures folder ──────────────────────────────────────────
def test_pictures_folder_is_read_by_name(lib, tmp_path):
    c, _, by = lib
    pics = tmp_path / "Template Pictures"
    _put(str(pics), "Acme/ACME APPAREL - 2X3 HANG TAG.png", png(70, 35, seed=21), age_days=40)   # older than the file
    _put(str(pics), "Blank 4x2 RFID master.btw.jpg", jpeg(120, 60), age_days=1)
    _put(str(pics), "Thumbs.db", b"")
    assert c.post("/api/settings", json={"template_pictures_dir": str(pics)}).status_code == 200

    hang = by["Acme Apparel - 2x3 hang tag"]["id"]
    d = c.get(f"/api/templates/{hang}").get_json()
    assert d["preview"] == "folder" and d["has_thumb"] and d["picture_file"] == "ACME APPAREL - 2X3 HANG TAG.png"
    assert d["preview_date"] < d["modified"]                    # the page warns: picture older than the template
    assert c.get(f"/api/templates/{hang}/thumbnail").data == png(70, 35, seed=21)
    blank = by["Blank 4x2 RFID master"]["id"]
    assert c.get(f"/api/templates/{blank}/thumbnail").mimetype == "image/jpeg"
    rows = {t["id"]: t for t in c.get("/api/templates?per=50").get_json()["templates"]}
    assert rows[hang]["preview"] == "folder" and rows[blank]["preview"] == "folder"

    # an added picture wins over the folder; removing it shows the folder one again
    c.post(f"/api/templates/{hang}/thumbnail", data={"file": (io.BytesIO(png(50, 25, seed=22)), "p.png")},
           content_type="multipart/form-data")
    assert c.get(f"/api/templates/{hang}/thumbnail").data == png(50, 25, seed=22)
    c.delete(f"/api/templates/{hang}/thumbnail")
    assert c.get(f"/api/templates/{hang}/thumbnail").data == png(70, 35, seed=21)

    # a picture added to the folder later shows after a rescan
    _put(str(pics), "Loose file.png", png(64, 32, seed=23))
    c.post("/api/templates/sync")
    assert c.get(f"/api/templates/{by['Loose file']['id']}/thumbnail").data == png(64, 32, seed=23)


def test_pictures_folder_can_be_turned_off(lib, tmp_path):
    c, _, by = lib
    pics = tmp_path / "pics"
    _put(str(pics), "Loose file.png", png(64, 32))
    c.post("/api/settings", json={"template_pictures_dir": ""})
    assert c.get("/api/meta").get_json()["settings"]["template_pictures_dir"] == ""
    assert c.get(f"/api/templates/{by['Loose file']['id']}/thumbnail").status_code == 404


def test_job_template_match_prefers_the_newest_file(lib):
    c, _, by = lib
    m = c.get("/api/templates/match?upc=012345678905&customer=Acme%20Apparel").get_json()
    names = [x["name"] for x in m["candidates"]]
    assert m["auto_id"] == by["Acme Apparel - 012345678905"]["id"]
    assert names.index("Acme Apparel - 012345678905") < names.index("Acme Apparel - 012345678905 (old layout)")
    old = next(x for x in m["candidates"] if x["name"].endswith("(old layout)"))
    assert old["reasons"][0] == "Older version" and old["newer"]["id"] == m["auto_id"]
    new = next(x for x in m["candidates"] if x["id"] == m["auto_id"])
    assert "Newest file" in new["reasons"]
    assert c.get(f"/api/templates/{m['auto_id']}").get_json()["preview"] == "auto"     # what New job shows
