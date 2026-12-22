"""Licensed label fonts live in label_fonts/ on the host PC and never in the repo (which holds only the code)."""
import os
import subprocess

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _put(jm, name, data=b"OTTO font"):
    d = os.path.join(jm.root, "label_fonts")
    os.makedirs(d, exist_ok=True)
    with open(os.path.join(d, name), "wb") as fh:
        fh.write(data)


def test_only_the_fonts_that_are_there_are_listed_and_served(jm):
    c = jm.app.app.test_client()
    for f in ("Bogle-Regular.otf", "Bogle-Bold.otf", "Bogle-Black.otf"):
        if os.path.exists(os.path.join(jm.root, "label_fonts", f)):
            os.remove(os.path.join(jm.root, "label_fonts", f))
    assert c.get("/api/label-fonts").get_json() == []
    _put(jm, "Bogle-Bold.otf")
    assert c.get("/api/label-fonts").get_json() == ["Bogle Bold"]
    r = c.get("/api/label-fonts/Bogle Bold")
    assert r.status_code == 200 and r.data == b"OTTO font" and r.mimetype == "font/otf"
    assert c.get("/api/label-fonts/Bogle").status_code == 404


def test_nothing_else_in_the_folder_is_served(jm):
    c = jm.app.app.test_client()
    _put(jm, "notes.txt")
    for name in ("notes.txt", "../config.ini", "..%2Fconfig.ini", "Bogle-Bold.otf"):
        assert c.get(f"/api/label-fonts/{name}").status_code == 404


def test_git_ignores_the_font_files():
    r = subprocess.run(["git", "check-ignore", "-q", "label_fonts/Bogle-Regular.otf"], cwd=ROOT)
    assert r.returncode in (0, 128)          # 128: not a git checkout
    out = subprocess.run(["git", "ls-files", "*.otf", "*.ttf", "*.woff*"], cwd=ROOT, capture_output=True, text=True).stdout
    assert out == ""
