"""Ready to run asks someone to compare the job's template with its approved proof (template_check.py)."""
import io
import os
import shutil
import time

import pytest

from test_job_proof_version import make, newer
from test_job_proofs import add, api, line  # noqa: F401  (api is a fixture)
from test_proofs import lib  # noqa: F401
from test_ready import _close, _patch, _tick

PNG = b"\x89PNG\r\n\x1a\n demo"


@pytest.fixture
def tpl(jm, lib, api):  # noqa: F811
    """A Master Templates folder with two templates (the first has a picture), and a job with an approved proof and that first one."""
    root = os.path.join(jm.root, "share", "Master Templates")
    os.makedirs(root)
    for n in ("Acme_NoUPC_2x1", "Acme_NoUPC_4x2"):
        with open(os.path.join(root, n + ".btw"), "wb") as fh:
            fh.write(b"btw " + n.encode())
        os.utime(fh.name, (time.time() - 9000,) * 2)
    assert api.post("/api/settings", json={"btw_template_dir": root}).status_code == 200
    jm.app.sync_templates()
    jm.master, jm.ids = root, {t["name"]: t["id"] for t in api.get("/api/templates?per=50").get_json()["templates"]}
    picture(api, jm.ids["Acme_NoUPC_2x1"])
    jm.proof = add(api, jm.upc(1))
    jm.jid = make(jm)
    assert _patch(api, jm.jid, label_size='2" x 1"', inlay_type="Dogbone").status_code == 200
    assert line(api, jm.jid)["done"] and use(api, jm, "Acme_NoUPC_2x1").status_code == 200
    return jm


def picture(api, tid):  # noqa: F811
    assert api.post(f"/api/templates/{tid}/thumbnail", data={"file": (io.BytesIO(PNG), "p.png")}, content_type="multipart/form-data").status_code == 200


def use(api, jm, name):  # noqa: F811
    return api.post(f"/api/jobs/{jm.jid}/template", json={"template_id": jm.ids[name]})


def temp(api, jid):  # noqa: F811
    return next(l for l in api.get(f"/api/jobs/{jid}").get_json()["job"]["ready"]["lines"] if l["key"] == "template")


def look(api, jid):  # noqa: F811
    r = api.get(f"/api/jobs/{jid}/template-check")
    assert r.status_code == 200
    return r.get_json()


def match(api, jid):  # noqa: F811
    return _tick(api, jid, "template", look(api, jid)["line"]["options"][0])


def test_a_job_cant_start_until_someone_compared_them(tpl, api):  # noqa: F811
    l = temp(api, tpl.jid)
    assert l["compare"] and not l["done"] and "match" in l["detail"]
    _close(api, tpl.jid, skip=("template",))
    r = _patch(api, tpl.jid, status="In Progress")
    assert r.status_code == 409 and r.get_json()["error"].endswith("Still open: Template.")
    listed = next(j for j in api.get("/api/jobs").get_json()["jobs"] if j["id"] == tpl.jid)
    assert listed["ready"] == {"done": 5, "total": 6}
    assert match(api, tpl.jid).status_code == 200
    l = temp(api, tpl.jid)
    assert l["done"] and l["by"] == "Sam" and l["answer"] == f"Acme_NoUPC_2x1 matches proof {tpl.proof['pf_number']}"
    assert _patch(api, tpl.jid, status="In Progress").status_code == 200
    l = temp(api, tpl.jid)
    assert l["done"] and l["by"] == "Sam" and "matches proof" in l["answer"]            # kept as the record of who looked


def test_the_window_shows_the_picture_and_the_jobs_own_proof(tpl, api):  # noqa: F811
    d = look(api, tpl.jid)
    assert d["open"] and d["template"]["id"] == tpl.ids["Acme_NoUPC_2x1"] and d["template"]["has"] and d["template"]["notes"] == []
    assert tpl.proof["pf_number"] in d["proof"]["file"]
    assert api.get(f"/api/jobs/{tpl.jid}/file/Proof/{d['proof']['file']}").status_code == 200
    assert api.get("/api/jobs/9999/template-check").status_code == 404


def test_a_newer_loose_pdf_is_not_shown_as_the_approved_proof(tpl, api):  # noqa: F811
    d = look(api, tpl.jid)["proof"]["file"]
    folder = os.path.join(api.get(f"/api/jobs/{tpl.jid}").get_json()["job"]["folder_path"], "Proof")
    shutil.copy(os.path.join(folder, d), os.path.join(folder, "zz other.pdf"))
    assert look(api, tpl.jid)["proof"]["file"] == d


def test_another_proof_or_template_asks_again(tpl, api):  # noqa: F811
    old = look(api, tpl.jid)["line"]["options"][0]
    assert match(api, tpl.jid).status_code == 200
    newer(api, tpl.proof)
    assert api.post(f"/api/jobs/{tpl.jid}/proof").status_code == 200
    assert not temp(api, tpl.jid)["done"]
    r = _tick(api, tpl.jid, "template", old)                                             # a window left open since before
    assert r.status_code == 400 and "changed" in r.get_json()["error"]
    assert match(api, tpl.jid).status_code == 200 and temp(api, tpl.jid)["done"]
    picture(api, tpl.ids["Acme_NoUPC_4x2"])
    assert use(api, tpl, "Acme_NoUPC_4x2").status_code == 200 and not temp(api, tpl.jid)["done"]
    assert match(api, tpl.jid).status_code == 200
    assert use(api, tpl, "Acme_NoUPC_4x2").status_code == 200 and not temp(api, tpl.jid)["done"]      # the same one, copied again


def test_without_a_picture_the_app_closes_the_line_as_before(tpl, api):  # noqa: F811
    assert use(api, tpl, "Acme_NoUPC_4x2").status_code == 200
    l = temp(api, tpl.jid)
    assert l["done"] and l["by_app"] and not l["compare"] and "no picture" in l["detail"]
    assert not look(api, tpl.jid)["template"]["has"]
    _close(api, tpl.jid)
    assert _patch(api, tpl.jid, status="In Progress").status_code == 200


def test_a_job_that_needs_no_proof_has_nothing_to_compare(tpl, api, jm):  # noqa: F811
    with jm.db.connect() as c:
        c.execute("UPDATE jobs SET proof_status='added', proof_pf=NULL WHERE id=?", (tpl.jid,)); c.commit()
    assert temp(api, tpl.jid)["compare"] and "the job's proof" in temp(api, tpl.jid)["options"][0]
    assert _tick(api, tpl.jid, "proof", "No proof needed").status_code == 200
    assert temp(api, tpl.jid)["done"] and not temp(api, tpl.jid)["compare"]


def test_a_changed_template_file_is_pointed_out(tpl, api):  # noqa: F811
    master = os.path.join(tpl.master, "Acme_NoUPC_2x1.btw")
    with open(master, "ab") as fh:
        fh.write(b" new logo")
    os.utime(master, (time.time() + 30,) * 2)
    notes = look(api, tpl.jid)["template"]["notes"]
    assert any("still has the older file" in n for n in notes) and any("picture is older" in n for n in notes)
    assert use(api, tpl, "Acme_NoUPC_2x1").status_code == 200
    assert not any("older file" in n for n in look(api, tpl.jid)["template"]["notes"])
    with open(api.get(f"/api/jobs/{tpl.jid}").get_json()["job"]["template_path"], "ab") as fh:
        fh.write(b" by hand")
    os.utime(fh.name, (time.time() + 60,) * 2)
    assert any("job's copy was changed" in n for n in look(api, tpl.jid)["template"]["notes"])


def test_two_templates_with_one_name_are_not_guessed_between(tpl, api, jm):  # noqa: F811
    os.makedirs(os.path.join(tpl.master, "Old"))
    shutil.copy(os.path.join(tpl.master, "Acme_NoUPC_2x1.btw"), os.path.join(tpl.master, "Old", "Acme_NoUPC_2x1.btw"))
    jm.app.sync_templates()
    d = look(api, tpl.jid)
    assert "Two templates" in d["template"]["why"] and not d["template"]["has"] and temp(api, tpl.jid)["done"]


def test_a_picture_in_the_teams_folder_counts_and_lists_dont_wait_for_it(tpl, api, jm, monkeypatch):  # noqa: F811
    from jobmanager import template_pictures as P
    out = os.path.join(jm.root, "share", "Template Pictures")
    os.makedirs(out)
    with open(os.path.join(out, "Acme_NoUPC_4x2.png"), "wb") as fh:
        fh.write(PNG)
    assert use(api, tpl, "Acme_NoUPC_4x2").status_code == 200
    P.look_again(); P.index(out)
    assert temp(api, tpl.jid)["compare"]
    waited, real = [], P.index
    P._index["dir"] = None                                                                # as after a restart
    monkeypatch.setattr(P, "index", lambda d: (time.sleep(0.3), waited.append(d), real(d))[2])
    t0 = time.time()
    assert P.index_now(out, wait=False)["by_rel"] == {} and time.time() - t0 < 0.2
    end = time.time() + 5
    while not waited or P._refreshing.is_set():
        assert time.time() < end
        time.sleep(0.02)
    assert P.index_now(out, wait=False)["by_rel"]


def test_a_name_with_another_upc_or_size_is_pointed_out(jm):
    from jobmanager.template_check import name_notes
    job = lambda name, **k: {"template_path": f"X/Print/JOB-0001 - {name}.btw", "upc": "012345678905", "label_size": '2" x 1"', **k}
    assert name_notes(job("Acme_012345678905_2x1")) == [] == name_notes(job("Acme_NoUPC_2x1")) == name_notes(job("Blank master")) == name_notes(job("Acme_NoUPC_1x2"))
    assert name_notes(job("Acme_036000291452_4x2", upc=None, label_size=None)) == []
    two = name_notes(job("Acme_036000291452_4x2"))
    assert len(two) == 2 and "UPC 036000291452" in two[0] and "size 4x2" in two[1]
