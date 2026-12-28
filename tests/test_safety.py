"""Names typed or sent never leave their folder, and raw system errors never reach the browser."""
import io
import os
import time

import pytest


def client(jm):
    return jm.app.app.test_client()


def files_under(d):
    return sorted(os.path.join(r, f) for r, _, fs in os.walk(d) for f in fs)


def test_inside_refuses_every_way_out(jm):
    import importlib
    S = importlib.import_module("safe")
    root = os.path.join(jm.root, "box")
    assert S.inside(root, "a.txt") == os.path.join(root, "a.txt")
    assert S.inside(root, "sub", "a..b.txt") == os.path.join(root, "sub", "a..b.txt")
    for bad in ("..", "../x", "sub/../../x", "/etc/passwd", "", ".", "../box2/x"):
        with pytest.raises(S.PathError):
            S.inside(root, bad)


@pytest.mark.parametrize("ticket", ["../../out", "..\\..\\out", "12/34", "a:b", "CON"])
def test_checklist_ticket_is_only_ever_a_name(jm, ticket):
    """Tools > Print checklist wrote its file under the typed ticket: on Windows "..\\.." could leave the folder."""
    from jobmanager.output import checklist_generator as C
    r = client(jm).get("/tools/checklist", query_string={"job_ticket": ticket, "quantity": 100, "lpr": 50})
    assert r.status_code == 200, r.get_data(as_text=True)      # a ticket with a slash used to fail here
    d = os.path.join(jm.root, "box")
    out = C.generate_checklist_html(d, {"job_number": ticket})
    assert out["success"] and os.path.dirname(out["path"]) == d
    assert not set('/\\:') & set(os.path.basename(out["path"]))


def test_serial_registry_files_stay_in_the_registry(jm):
    for bad in ("../x", "a/../../x", "/tmp/x"):
        with pytest.raises(ValueError):
            jm.R.read_records(bad)
        with pytest.raises(ValueError):
            jm.R.append_records(bad, [{"timestamp": "t", "job_number": "J", "start": 1, "end": 2, "qty": 2}])
    assert not os.path.exists(os.path.join(jm.root, "x.txt")) and not os.path.exists(os.path.join(jm.root, "x.lock"))


def test_upc_in_other_digits_is_refused(jm):
    """Python counts other scripts' digits as digits. The same UPC written that way would get its own serial file."""
    from jobmanager.output import generators as G
    upc = jm.upc(3)
    other = "".join(chr(0x0660 + int(c)) for c in upc)
    assert G.validate_upc(upc)["valid"]
    assert not G.validate_upc(other)["valid"]
    assert client(jm).get(f"/api/serials/{other}").status_code == 400
    assert client(jm).get("/api/serials/" + "\u00b2" * 12).status_code == 400


def test_job_files_only_from_the_job_folder(jm):
    res = jm.job(1)
    jid, folder = res["job"]["id"], res["folder_path"]
    with open(folder + "2.txt", "w") as f:                      # a neighbour whose name starts the same
        f.write("no")
    c = client(jm)
    good = os.path.relpath(files_under(folder)[0], folder).replace(os.sep, "/")
    assert c.get(f"/api/jobs/{jid}/file/{good}").status_code == 200
    for bad in (f"../{os.path.basename(folder)}2.txt", "../../../local.db", "%2e%2e/%2e%2e/config.ini", "/etc/passwd"):
        assert c.get(f"/api/jobs/{jid}/file/{bad}", follow_redirects=True).status_code == 404, bad
    try:
        os.symlink(folder + "2.txt", os.path.join(folder, "link.txt"))
    except OSError:                                             # Windows may not allow links
        return
    assert c.get(f"/api/jobs/{jid}/file/link.txt").status_code == 404


def test_template_names_and_versions_stay_in_master_templates(jm):
    c = client(jm)
    root = os.path.join(jm.root, "Master")
    os.makedirs(root)
    with jm.db.connect() as conn:
        conn.execute("INSERT OR REPLACE INTO app_settings (key, value) VALUES ('btw_template_dir', ?)", (root,))
        conn.commit()
    up = lambda name, body=b"v1": {"file": (io.BytesIO(body), name)}
    r = c.post("/api/templates/upload", data=up("Label.btw"))
    assert r.status_code == 200, r.get_json()
    tid = r.get_json()["id"]
    for bad in ("../out", "..\\out", "/tmp/out", "a/b"):
        assert c.post(f"/api/templates/{tid}/rename", json={"name": bad}).status_code == 400
        assert c.post(f"/api/templates/{tid}/duplicate", json={"name": bad}).status_code == 400
    assert c.post(f"/api/templates/{tid}/replace", data=up("n.btw", b"v2")).status_code == 200
    version = c.get(f"/api/templates/{tid}").get_json()["versions"][0]["file"]
    assert c.get(f"/api/templates/{tid}/versions/{version}").data == b"v1"
    for bad in ("Label.btw", "../Label.btw", "../../config.ini", "Label (replaced x).btw"):
        assert c.get(f"/api/templates/{tid}/versions/{bad}").status_code == 404
    assert c.post(f"/api/templates/{tid}/rename", json={"name": "New"}).status_code == 200    # history moves along
    assert c.get(f"/api/templates/{tid}/versions/" + version.replace("Label", "New", 1)).data == b"v1"
    assert not {"out.btw", "b.btw"} & {os.path.basename(p) for p in files_under(jm.root)}


def test_system_errors_are_put_in_plain_words(jm, monkeypatch, capsys):
    import importlib, sqlite3
    S = importlib.import_module("safe")
    secret = os.path.join(jm.root, "private", "Label.xlsx")
    said = S.explain(PermissionError(13, "Permission denied", secret))
    assert said.startswith("Label.xlsx: it is open in another program") and "private" not in said
    assert "private" in capsys.readouterr().out                 # the full detail is in the window on the host PC
    assert S.explain(ValueError("Quantity is required")) == "Quantity is required"
    assert "try again" in S.explain(sqlite3.OperationalError("database is locked"))
    assert "SELECT" not in S.explain(sqlite3.OperationalError("near SELECT"))
    assert "KeyError" not in S.explain(KeyError("x"))
    L = jm.app
    def boom(*a, **k): raise KeyError("inner detail")
    monkeypatch.setattr(L, "validate_upc", boom)
    app = jm.app.app
    app.config["PROPAGATE_EXCEPTIONS"] = False
    r = app.test_client().get(f"/api/upc/{jm.upc(1)}/range?start=1&qty=1")
    assert r.status_code == 500 and "Server error" in r.get_json()["error"] and "inner detail" not in r.get_data(as_text=True)


def test_sizes_in_names_read_the_same_and_quickly(jm):
    _sizes = jm.app._sizes
    for text, want in {"Label 4 x 6 v2": [(4, 6)], "2.5X1.25": [(1.25, 2.5)], ".5x.75 and 3×2": [(.5, .75), (2, 3)],
                       "1x2x3": [(1, 2)], "1x2x3x4": [(1, 2), (3, 4)], "12.5.3x4": [(4, 5.3)], "box": [], "5. x 3": [], "": [],
                       None: []}.items():
        assert _sizes(text) == want, text
    t = time.time()
    _sizes("9" * 200_000)
    _sizes("9 " * 100_000)
    assert time.time() - t < 2


def test_qr_sign_escapes_the_address(jm):
    with jm.db.connect() as conn:
        conn.execute("INSERT OR REPLACE INTO app_settings (key, value) VALUES ('rewind_base_url', ?)", ('http://x/"><script>1</script>',))
        conn.commit()
    assert "<script>1" not in client(jm).get("/floor/qr").get_data(as_text=True)


def test_upload_names_stay_in_the_job_folder(jm):
    res = jm.job(1)
    jid, folder = res["job"]["id"], res["folder_path"]
    r = client(jm).post(f"/api/jobs/{jid}/upload", data={"folder": "Proof", "files": [
        (io.BytesIO(b"a"), ".."), (io.BytesIO(b"b"), "../../out.pdf"), (io.BytesIO(b"c"), "..\\..\\out2.pdf")]})
    assert r.status_code == 200, r.get_json()
    assert not [p for p in files_under(jm.root) if os.path.basename(p) in ("out.pdf", "out2.pdf") and not p.startswith(os.path.join(folder, "Proof"))]


def test_print_command_never_goes_through_a_shell(jm, monkeypatch):
    """A file name with & or % in it must stay a file name."""
    from jobmanager.proofs import proofs
    ran = []
    monkeypatch.setattr(proofs, "SYSTEM", "Windows")
    monkeypatch.setattr(proofs, "PROOF_PRINT_COMMAND", 'print.exe "{file}"')
    monkeypatch.setattr(proofs.subprocess, "Popen", lambda cmd, **k: ran.append((cmd, k)))
    assert proofs.print_pdf("a & b.pdf") is None
    assert ran == [('print.exe "a & b.pdf"', {})]


def test_a_failed_proof_copy_doesnt_show_folders(jm, monkeypatch):
    from jobmanager.proofs import proofs
    src = os.path.join(jm.root, "p.pdf")
    with open(src, "wb") as f:
        f.write(b"%PDF-1.4")
    def refuse(*a, **k): raise PermissionError(13, "Permission denied", os.path.join(jm.root, "private", "p.pdf"))
    monkeypatch.setattr(proofs.shutil, "copyfile", refuse)
    job_dir = os.path.join(jm.root, "job")
    os.makedirs(job_dir)
    path, said = proofs.copy_into({"id": "PF-1", "pdf": src, "src": None, "sha": ""}, job_dir)
    assert path is None and "isn't allowed" in said and "private" not in said


def test_a_very_long_size_is_read_quickly(jm):
    from jobmanager.proofs import proof_library as P
    assert P.shown_size('3" x 1" in') == '3" x 1" in' and P.shown_size('3. x 1') == '3. x 1' and P.shown_size('3" x .5 in') == "3.00 x 0.50"
    t = time.time()
    for text in ("9" * 100_000, "9" + " " * 100_000, "9 x 9" + " " * 100_000 + "y"):
        assert P.shown_size(text) == text
    assert time.time() - t < 2
