"""Bogle comes with the app in static/fonts. A file in label_fonts/ on the host PC is used instead of the app's own."""
import os

SHIPPED = ("Bogle-Regular.otf", "Bogle-RegularItalic.otf", "Bogle-Bold.otf", "Bogle-BoldItalic.otf", "Bogle-Black.otf", "Bogle-BlackItalic.otf")


def _put(jm, name, data=b"OTTO font"):
    d = os.path.join(jm.root, "label_fonts")
    os.makedirs(d, exist_ok=True)
    with open(os.path.join(d, name), "wb") as fh:
        fh.write(data)


def test_bogle_comes_with_the_app(jm):
    c = jm.app.app.test_client()
    assert c.get("/api/label-fonts").get_json() == ["Bogle", "Bogle Bold", "Bogle Black"]
    for name in ("Bogle", "Bogle Bold", "Bogle Black"):
        for q in ("", "?italic=1"):
            r = c.get(f"/api/label-fonts/{name}{q}")
            assert r.status_code == 200 and r.data[:4] == b"OTTO" and r.mimetype == "font/otf"
    assert c.get("/api/label-fonts/Bogle").data != c.get("/api/label-fonts/Bogle?italic=1").data
    assert sorted(os.listdir(os.path.join(jm.root, "static", "fonts"))) == sorted(SHIPPED)


def test_a_file_on_the_host_pc_is_used_instead(jm):
    c = jm.app.app.test_client()
    _put(jm, "Bogle-Bold.otf")
    assert c.get("/api/label-fonts/Bogle Bold").data == b"OTTO font"
    assert c.get("/api/label-fonts/Bogle").data != b"OTTO font"


def test_a_font_with_no_file_is_not_offered(jm):
    c = jm.app.app.test_client()
    for f in SHIPPED:
        os.remove(os.path.join(jm.root, "static", "fonts", f))
    assert c.get("/api/label-fonts").get_json() == []
    _put(jm, "Bogle-Bold.otf")
    assert c.get("/api/label-fonts").get_json() == ["Bogle Bold"]
    assert c.get("/api/label-fonts/Bogle").status_code == 404 and c.get("/api/label-fonts/Bogle Bold?italic=1").status_code == 404


def test_nothing_else_in_the_folder_is_served(jm):
    c = jm.app.app.test_client()
    _put(jm, "notes.txt")
    for name in ("notes.txt", "../config.ini", "..%2Fconfig.ini", "Bogle-Bold.otf"):
        assert c.get(f"/api/label-fonts/{name}").status_code == 404
