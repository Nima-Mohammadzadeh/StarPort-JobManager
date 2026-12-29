"""Pictures of the BarTender templates: found in the team's folder, or made by BarTender (faked here: there is none on a test PC)."""
import io
import os
import subprocess
import time

import pytest

PNG = b"\x89PNG\r\n\x1a\n demo"


@pytest.fixture
def lib(jm, monkeypatch):
    """A Master Templates folder with three templates, and a fake BarTender on a fake Windows host."""
    from jobmanager import template_pictures as P
    root = os.path.join(jm.root, "share", "Master Templates")
    out = os.path.join(jm.root, "share", "Template Pictures")
    for rel in ("Acme/Acme - Tag.btw", "Acme/Acme - 012345678905.btw", "Top.btw"):
        os.makedirs(os.path.dirname(os.path.join(root, rel)), exist_ok=True)
        with open(os.path.join(root, rel), "wb") as fh:
            fh.write(b"btw")
    os.makedirs(out)
    jm.P, jm.root_tpl, jm.pics, jm.ran, jm.say = P, root, out, [], {}
    monkeypatch.setattr(P, "SYSTEM", "Windows")

    def run(rows):
        jm.ran.append(rows)
        said = []
        for src, dst, replace in rows:
            why = jm.say.get(os.path.basename(src)) or ("There is already a picture. It was kept." if os.path.exists(dst) and not replace else None)
            if not why:
                os.makedirs(os.path.dirname(dst), exist_ok=True)
                with open(dst, "wb") as fh:
                    fh.write(PNG + b" made")
            said.append(("FAIL", why) if why else ("OK", ""))
        return said
    monkeypatch.setattr(P, "_run", run)
    c = jm.app.app.test_client()
    assert c.post("/api/settings", json={"btw_template_dir": root, "template_pictures_bartender": True}).status_code == 200
    assert jm.app.sync_templates()["found"] == 3
    jm.c = c
    return jm


def tid(lib, name):
    return next(t["id"] for t in lib.c.get("/api/templates?per=50").get_json()["templates"] if t["name"] == name)


def put(lib, rel, body=PNG):
    p = os.path.join(lib.pics, rel)
    os.makedirs(os.path.dirname(p), exist_ok=True)
    with open(p, "wb") as fh:
        fh.write(body)
    lib.P.look_again()


def wait(lib, t):
    end = time.time() + 5
    while time.time() < end:
        s = lib.c.get(f"/api/templates/{t}/picture").get_json()
        if not s["making"]:
            return s
        time.sleep(0.02)
    raise AssertionError("still making")


def names(lib):
    return [os.path.basename(src) for rows in lib.ran for src, _, _ in rows]


def test_the_folders_picture_is_used_and_one_added_on_the_page_wins(lib):
    t = tid(lib, "Acme - Tag")
    assert lib.c.get(f"/api/templates/{t}/thumbnail").status_code == 404
    put(lib, "Acme/acme - tag.PNG")
    assert lib.c.get(f"/api/templates/{t}/thumbnail").data == PNG
    assert [x["has_thumb"] for x in lib.c.get("/api/templates?q=Tag&per=5").get_json()["templates"]] == [True]
    lib.c.post(f"/api/templates/{t}/thumbnail", data={"file": (io.BytesIO(b"mine"), "x.png")})
    assert lib.c.get(f"/api/templates/{t}/thumbnail").data == b"mine"


def test_a_name_in_two_other_places_is_not_guessed(lib):
    t = tid(lib, "Top")
    put(lib, "Old/Top.png")
    assert lib.c.get(f"/api/templates/{t}/thumbnail").status_code == 200
    put(lib, "Older/Top.png")
    assert lib.c.get(f"/api/templates/{t}/thumbnail").status_code == 404


def test_make_one_with_bartender(lib):
    t = tid(lib, "Acme - Tag")
    assert lib.c.post(f"/api/templates/{t}/picture", json={}).status_code == 202
    assert wait(lib, t)["has"]
    assert os.path.isfile(os.path.join(lib.pics, "Acme", "Acme - Tag.png"))


def test_a_picture_is_only_replaced_when_asked(lib):
    t = tid(lib, "Acme - Tag")
    put(lib, "Acme/Acme - Tag.png")
    lib.c.post(f"/api/templates/{t}/picture", json={"replace": "yes"})
    assert "was kept" in wait(lib, t)["why"] and lib.c.get(f"/api/templates/{t}/thumbnail").data == PNG
    lib.c.post(f"/api/templates/{t}/picture", json={"replace": True})
    assert wait(lib, t)["why"] is None and lib.c.get(f"/api/templates/{t}/thumbnail").data == PNG + b" made"


def test_nothing_is_made_by_itself_until_it_is_switched_on(lib):
    lib.app._make_pictures()
    assert lib.ran == []
    lib.c.post("/api/settings", json={"template_pictures_make": True})
    put(lib, "Top.png")
    lib.say["Acme - Tag.btw"] = "The picture is blank."
    lib.app._make_pictures()
    assert sorted(names(lib)) == ["Acme - 012345678905.btw", "Acme - Tag.btw"]
    assert not any(replace for rows in lib.ran for _, _, replace in rows)
    lib.app._make_pictures()                                      # the failed one waits until its file changes
    assert len(lib.ran) == 1
    path = os.path.join(lib.root_tpl, "Acme", "Acme - Tag.btw")
    os.utime(path, (time.time() + 60, time.time() + 60))
    lib.app._make_pictures()
    assert names(lib)[2:] == ["Acme - Tag.btw"]


def test_a_missing_pictures_folder_stops_it(lib):
    os.rmdir(lib.pics)                                            # as when Z: is not connected
    t = tid(lib, "Top")
    lib.c.post(f"/api/templates/{t}/picture", json={})
    assert "can't be reached" in wait(lib, t)["why"] and not os.path.exists(lib.pics) and lib.ran == []


def test_a_pc_without_windows_says_so(lib, monkeypatch):
    monkeypatch.setattr(lib.P, "SYSTEM", "Linux")
    r = lib.c.post(f"/api/templates/{tid(lib, 'Top')}/picture", json={})
    assert r.status_code == 400 and "Windows" in r.get_json()["error"]


def job(lib, **more):
    r = lib.c.post("/api/jobs", json={"job_type": "special", "customer": "Acme", "title": "Tag", "quantity": 10, "created_by": "D", **more})
    assert r.status_code == 201, r.get_json()
    return r.get_json()["job"]["id"]


def test_a_job_shows_its_templates_picture_or_has_it_made(lib):
    t = tid(lib, "Acme - Tag")
    j = job(lib, template_id=t)
    look = lambda: lib.c.get(f"/api/jobs/{j}/label-picture").get_json()
    s = look()
    assert (s["id"], s["has"], s["making"], s["can_make"]) == (t, False, False, True) and lib.ran == []
    lib.c.post("/api/settings", json={"template_pictures_make": True})
    look(); wait(lib, t)
    assert look()["has"] and names(lib) == ["Acme - Tag.btw"]
    assert lib.c.get(f"/api/jobs/{job(lib, customer='Nobody')}/label-picture").get_json() == {"id": None}


def test_a_hung_bartender_is_stopped_and_only_the_one_that_was_started(jm, monkeypatch, tmp_path):
    from jobmanager import template_pictures as P
    killed = []

    class Hung:
        def __init__(self, *a, **k): self.n = 0
        def communicate(self, timeout=None):
            self.n += 1
            if self.n == 1:
                raise subprocess.TimeoutExpired("x", timeout)
            return "PID\t4242\nOK\t\n", None
        def kill(self): killed.append("helper")
    monkeypatch.setattr(P, "_compiled", lambda: "x.exe")
    monkeypatch.setattr(P.subprocess, "Popen", Hung)
    monkeypatch.setattr(P.subprocess, "run", lambda a, **k: killed.append(a[-1]))
    monkeypatch.setattr(P, "SYSTEM", "Windows")
    root, pics = tmp_path / "Master Templates", tmp_path / "Template Pictures"
    root.mkdir(); pics.mkdir()
    for n in "ab":
        (root / f"{n}.btw").write_bytes(b"x")
    (pics / "a.png").write_bytes(PNG)
    out = P.make({"btw_template_dir": str(root)}, [str(root / "a.btw"), str(root / "b.btw")])
    assert killed == ["helper", "4242"]
    assert list(out.values()) == [None, "BarTender took too long and was stopped."]


def test_bartender_stays_off_until_settings_switches_it_on(lib):
    lib.c.post("/api/settings", json={"template_pictures_bartender": False, "template_pictures_make": True})
    t = tid(lib, "Acme - Tag")
    assert lib.c.get(f"/api/templates/{t}/picture").get_json()["can_make"] is False
    r = lib.c.post(f"/api/templates/{t}/picture", json={})
    assert r.status_code == 400 and "Settings" in r.get_json()["error"]
    lib.app._make_pictures()
    lib.c.get(f"/api/jobs/{job(lib, template_id=t)}/label-picture")
    assert lib.ran == []


def test_bartender_is_off_on_a_new_install(jm):
    s = jm.app.get_settings()
    assert (s["template_pictures_bartender"], s["template_pictures_make"]) == (False, False)


def test_one_picture_is_not_shared_by_two_templates_of_the_same_name(lib):
    for rel in ("A/Tag_1.btw", "B/Tag_1.btw"):
        p = os.path.join(lib.root_tpl, rel)
        os.makedirs(os.path.dirname(p), exist_ok=True)
        with open(p, "wb") as fh:
            fh.write(b"btw")
    lib.app.sync_templates()
    pics = lambda: {t["folder"]: t["has_thumb"] for t in lib.c.get("/api/templates?per=50").get_json()["templates"] if t["name"] == "Tag_1"}
    put(lib, "A/Tag_1.png")
    assert pics() == {"A": True, "B": False}
    os.remove(os.path.join(lib.pics, "A", "Tag_1.png"))
    put(lib, "Tag_1.png")                                         # could be either: not guessed
    assert pics() == {"A": False, "B": False}


def test_a_template_outside_master_templates_does_not_stop_the_others(lib, tmp_path):
    outside = tmp_path / "elsewhere.btw"
    outside.write_bytes(b"x")
    lib.c.post("/api/settings", json={"template_pictures_make": True})
    with lib.app.DB.connect() as conn:
        conn.execute("INSERT INTO btw_templates (name, file_path, active, created_at, updated_at) VALUES ('elsewhere', ?, 1, 'x', 'x')",
                     (str(outside),))
        conn.commit()
    lib.app._make_pictures()
    assert sorted(names(lib)) == ["Acme - 012345678905.btw", "Acme - Tag.btw", "Top.btw"]
    assert "not in the Master Templates" in lib.P.state(str(outside))[1]


def test_a_replaced_picture_is_kept(lib):
    t = tid(lib, "Acme - Tag")
    put(lib, "Acme/Acme - Tag.png")
    lib.c.post(f"/api/templates/{t}/picture", json={"replace": True})
    assert wait(lib, t)["why"] is None
    kept = os.path.join(lib.pics, "_Previous pictures", "Acme")
    with open(os.path.join(kept, os.listdir(kept)[0]), "rb") as fh:
        assert fh.read() == PNG
    with lib.app.DB.connect() as conn:
        assert conn.execute("SELECT COUNT(*) FROM activity WHERE message LIKE '%BarTender%'").fetchone()[0]


def test_the_newer_of_two_pictures_wins(lib):
    t = tid(lib, "Acme - Tag")
    put(lib, "Acme/Acme - Tag.png", PNG + b" new")
    put(lib, "Acme/Acme - Tag.webp", b"old")
    os.utime(os.path.join(lib.pics, "Acme", "Acme - Tag.webp"), (1, 1))
    lib.P.look_again()
    assert lib.c.get(f"/api/templates/{t}/thumbnail").data == PNG + b" new"
