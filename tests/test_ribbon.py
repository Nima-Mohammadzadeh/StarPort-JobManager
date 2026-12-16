"""ribbon.py: each job says which ribbon it needs (material -> type, label width -> 2" or 4")."""
import os

import pytest

import ribbon as R


@pytest.mark.parametrize("material, code", [("Paper", "AWXFH"), ("BOPP", "AXR1"), ("HDPE", "AXR1"), ("Clear Wet", "AWR1"),
                                            ("bopp", "AXR1"), ("clear  wet", "AWR1"), ("ClearWet", "AWR1")])
def test_material_picks_the_ribbon(material, code):
    assert R.callout(material, "2 x 1")["code"] == code


@pytest.mark.parametrize("size, width", [("2 x 1", '2.56"'), ('2.5" x 1"', '2.56"'), ("2.56 x 1", '2.56"'), (".75 x 1.755", '2.56"'),
                                         ("2.57 x 1", '4.33"'), ("2.7 x 0.39", '4.33"'), ("4 x 6", '4.33"'), ('6" x 2"', '4.33"')])
def test_up_to_2_56_wide_is_the_2_56_ribbon_otherwise_4_33(size, width):
    assert R.callout("Paper", size)["width"] == width


def test_no_material_means_no_callout_and_no_size_means_no_width():
    assert R.callout(None, "4 x 2") is None and R.callout("", "4 x 2") is None
    r = R.callout("HDPE", "")
    assert r["width"] is None and "label size" in r["text"]


def test_a_colored_ribbon_has_its_own_name_and_replaces_the_material_ribbon():
    r = R.callout("BOPP", "4 x 2", "RED-110")
    assert r["code"] == "RED-110" and r["text"] == 'RED-110 4.33" (colored)' and r["material"] == "BOPP"
    assert R.callout(None, "2 x 1", "BLU-65")["text"] == 'BLU-65 2.56" (colored)'     # no material needed
    assert R.callout("BOPP", "4 x 2", "  ")["code"] == "AXR1"


def test_unknown_material_is_not_a_material():
    assert R.material_name("Vinyl") == "" and R.material_name(" ") is None


STD = {"customer": "Acme", "title": "Blue shirt", "job_ticket": "T100", "quantity": 120, "lpr": 50,
       "label_size": "2 x 1", "inlay_type": "M730", "created_by": "Dana"}


def test_new_job_saves_material_and_color_and_every_screen_gets_the_ribbon(jm):
    body, code = jm.app.create_job({**STD, "upc": jm.upc(1), "material": "bopp", "ribbon_color": "RED-65"})
    assert code == 201, body
    j = body["job"]
    assert j["material"] == "BOPP" and j["ribbon_color"] == "RED-65" and j["ribbon"]["text"] == 'RED-65 2.56" (colored)'
    cl = jm.app.app.test_client()
    assert cl.get(f"/api/jobs/{j['id']}").get_json()["job"]["ribbon"]["code"] == "RED-65"
    assert cl.get(f"/api/rewind/jobs/{j['id']}").get_json()["job"]["ribbon"]["width"] == '2.56"'
    with open(_checklist(body["folder_path"]), encoding="utf-8") as fh:
        page = fh.read()
    assert "RED-65 2.56&quot; (colored)" in page


def _checklist(folder):
    for base, _, files in os.walk(folder):
        for f in files:
            if f.lower().endswith(".html") and "checklist" in f.lower():
                return os.path.join(base, f)
    raise AssertionError("no checklist in " + folder)


def test_unknown_material_is_refused_before_anything_is_taken(jm):
    body, code = jm.app.create_job({**STD, "upc": jm.upc(2), "material": "Vinyl"})
    assert code == 400 and "Material must be one of" in body["error"]
    assert os.listdir(jm.customers) == []


def test_edit_changes_material_and_color_and_the_width_follows_the_size(jm):
    body, _ = jm.app.create_job({**STD, "upc": jm.upc(3)})
    jid = body["job"]["id"]
    assert body["job"]["ribbon"] is None
    cl = jm.app.app.test_client()
    r = cl.patch(f"/api/jobs/{jid}", json={"material": "Clear Wet", "label_size": "4 x 3", "ribbon_color": ""}).get_json()
    assert r["job"]["ribbon"]["text"] == 'AWR1 4.33"' and r["job"]["ribbon_color"] is None
    assert cl.patch(f"/api/jobs/{jid}", json={"material": "Foil"}).status_code == 400
    meta = cl.get("/api/meta").get_json()
    assert [m["name"] for m in meta["materials"]] == ["Paper", "BOPP", "HDPE", "Clear Wet"] and meta["ribbon_narrow_max"] == 2.56 and meta["ribbon_colors"] == []
