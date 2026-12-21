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


def test_a_colored_ribbon_replaces_the_material_ribbon_and_brings_its_own_width():
    r = R.callout("BOPP", "4 x 2", "RL GENIUS CSO RC3 110mmx300m")
    assert r["code"] == "RL GENIUS CSO RC3 110mmx300m" and r["color"] == "Blue" and r["width"] == '4.33"'
    assert r["text"] == "RL GENIUS CSO RC3 110mmx300m (Blue, colored)" and not r["too_narrow"]
    assert R.callout(None, "2 x 1", "h-gld-80-z")["color"] == "Gold"          # no material needed, any case
    assert R.callout("BOPP", "4 x 2", "  ")["code"] == "AXR1"


def test_the_five_stocked_colored_ribbons():
    assert [(c["color"], c["width"]) for c in R.COLORED] == [
        ("Blue", '4.33"'), ("Silver", '3.15"'), ("Gold", '3.15"'), ("Red", '3.15"'), ("White", '3.15"')]


def test_a_label_wider_than_the_colored_ribbon_is_flagged():
    r = R.callout("Paper", "4 x 2", "RL GENIUS CSO DC200RD 80mmx300m")
    assert r["too_narrow"] and "wider than this 3.15\" ribbon" in r["text"]
    assert not R.callout("Paper", "3 x 2", "RL GENIUS CSO DC200RD 80mmx300m")["too_narrow"]


def test_a_colored_ribbon_saved_before_the_list_still_shows():
    assert R.callout("Paper", "2 x 1", "Purple")["text"] == "Purple (colored)"


def test_unknown_material_is_not_a_material():
    assert R.material_name("Vinyl") == "" and R.material_name(" ") is None


STD = {"customer": "Acme", "title": "Blue shirt", "job_ticket": "T100", "quantity": 120, "lpr": 50,
       "label_size": "2 x 1", "inlay_type": "M730", "created_by": "Dana"}


def test_new_job_saves_material_and_color_and_every_screen_gets_the_ribbon(jm):
    body, code = jm.app.create_job({**STD, "upc": jm.upc(1), "material": "bopp", "ribbon_color": "rl genius cso dc200rd 80mmx300m"})
    assert code == 201, body
    j = body["job"]
    assert j["material"] == "BOPP" and j["ribbon_color"] == "RL GENIUS CSO DC200RD 80mmx300m" and j["ribbon"]["color"] == "Red"
    cl = jm.app.app.test_client()
    assert cl.get(f"/api/jobs/{j['id']}").get_json()["job"]["ribbon"]["code"] == "RL GENIUS CSO DC200RD 80mmx300m"
    assert cl.get(f"/api/rewind/jobs/{j['id']}").get_json()["job"]["ribbon"]["width"] == '3.15"'
    with open(_checklist(body["folder_path"]), encoding="utf-8") as fh:
        page = fh.read()
    assert "RL GENIUS CSO DC200RD 80mmx300m (Red, colored)" in page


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
    assert [m["name"] for m in meta["materials"]] == ["Paper", "BOPP", "HDPE", "Clear Wet"] and meta["ribbon_narrow_max"] == 2.56 and len(meta["colored_ribbons"]) == 5


# ── the proof says which ribbon ───────────────────────────────────────────────
@pytest.mark.parametrize("print_color, name", [("Red", "RL GENIUS CSO DC200RD 80mmx300m"), ("gold", "H-GLD-80-Z"),
                                               ("Blue ribbon", "RL GENIUS CSO RC3 110mmx300m"), ("H-GLD-80-Z", "H-GLD-80-Z")])
def test_proof_print_color_names_a_stocked_ribbon(print_color, name):
    assert R.proof_ribbon(print_color)["name"] == name


@pytest.mark.parametrize("v", ["", "Black", "none", "Standard", None])
def test_proof_without_a_color_means_the_standard_ribbon(v):
    assert R.proof_ribbon(v) is None


def test_proof_mismatch_sentences():
    red = "RL GENIUS CSO DC200RD 80mmx300m"
    assert R.proof_mismatch("Red", red) is None and R.proof_mismatch("", "") is None
    assert "standard ribbon" in R.proof_mismatch("Red", "")
    assert "set to H-GLD-80-Z" in R.proof_mismatch("Red", "H-GLD-80-Z")
    assert "standard ribbon" in R.proof_mismatch("Black", red)
    assert "isn't one of the stocked" in R.proof_mismatch("Purple", "")


def _registry(jm, upc, color):
    from openpyxl import Workbook
    path = os.path.join(jm.root, "Proof_Registry.xlsx")
    wb = Workbook(); ws = wb.active; ws.title = "Proof Registry"
    ws.append(["Proof ID", "Customer", "UPC / Item Number", "Label Size", "Date Last Modified", "PDF Path", "Print Color"])
    ws.append(["PF-000001", "Acme", upc, "2 x 1", "2026-12-01", os.path.join(jm.root, "nope.pdf"), color])
    wb.save(path)
    return path


def test_upc_lookup_and_new_job_use_the_proof_print_color(jm, monkeypatch):
    upc = jm.upc(5)
    monkeypatch.setattr(jm.proofs, "PROOF_REGISTRY", _registry(jm, upc, "Red"))
    d = jm.app.app.test_client().get(f"/api/upc/{upc}?customer=Acme").get_json()
    assert d["proof"] == {"id": "PF-000001", "print_color": "Red", "ribbon": "RL GENIUS CSO DC200RD 80mmx300m", "ribbon_color": "Red"}
    body, code = jm.app.create_job({**STD, "upc": upc})                          # standard ribbon picked: warned
    assert code == 201 and any("calls for the Red colored ribbon" in w for w in body["warnings"]), body["warnings"]
    body, code = jm.app.create_job({**STD, "job_ticket": "T101", "upc": upc, "ribbon_color": "RL GENIUS CSO DC200RD 80mmx300m"})
    assert code == 201 and not any(w.startswith("Ribbon:") for w in body["warnings"])


def test_print_color_is_read_from_the_proof_pdf_form_field(jm, monkeypatch):
    from pypdf import PdfWriter
    from pypdf.generic import NameObject, TextStringObject, DictionaryObject, ArrayObject, NumberObject
    upc = jm.upc(6)
    pdf = os.path.join(jm.root, "proof.pdf")
    w = PdfWriter(); w.add_blank_page(200, 200)
    field = DictionaryObject({NameObject("/FT"): NameObject("/Tx"), NameObject("/T"): TextStringObject("Print Color"),
                              NameObject("/V"): TextStringObject("Gold"), NameObject("/Type"): NameObject("/Annot"),
                              NameObject("/Subtype"): NameObject("/Widget"),
                              NameObject("/Rect"): ArrayObject([NumberObject(0), NumberObject(0), NumberObject(10), NumberObject(10)])})
    ref = w._add_object(field)
    w.pages[0][NameObject("/Annots")] = ArrayObject([ref])
    w._root_object[NameObject("/AcroForm")] = DictionaryObject({NameObject("/Fields"): ArrayObject([ref])})
    with open(pdf, "wb") as fh:
        w.write(fh)
    reg = _registry(jm, upc, "")
    from openpyxl import load_workbook
    wb = load_workbook(reg); wb["Proof Registry"]["F2"] = pdf; wb.save(reg)
    monkeypatch.setattr(jm.proofs, "PROOF_REGISTRY", reg)
    d = jm.app.app.test_client().get(f"/api/upc/{upc}").get_json()
    assert d["proof"]["print_color"] == "Gold" and d["proof"]["ribbon"] == "H-GLD-80-Z"


# ── ribbon estimator ──────────────────────────────────────────────────────────
def test_estimate_uses_label_length_gap_and_roll_length():
    r = R.callout("Paper", "4 x 2")
    e = R.estimate(r, "4 x 2", 10000, roll_m=450, gap_in=0.125, waste_pct=0)
    # 10,000 x 2.125 in = 21,250 in = 539.75 m -> 1.2 rolls of 450 m, pull 2
    assert e["metres"] == 539.8 and e["rolls"] == 1.2 and e["pull"] == 2 and e["roll_m"] == 450


def test_colored_ribbon_roll_length_comes_from_its_name():
    r = R.callout("Paper", "2 x 1", "RL GENIUS CSO DC200RD 80mmx300m")
    assert R.estimate(r, "2 x 1", 1000, waste_pct=0)["roll_m"] == 300
    assert R.roll_length_m(R.callout(None, "2 x 1", "H-GLD-80-Z"), 450) == 450      # no length in the name


def test_waste_allowance_and_no_estimate_without_what_it_needs():
    r = R.callout("BOPP", "2 x 1")
    assert R.estimate(r, "2 x 1", 1000, gap_in=0, waste_pct=10)["metres"] == round(1000 * 1 * 0.0254 * 1.1, 1)
    assert R.estimate(None, "2 x 1", 1000) is None and R.estimate(r, "2", 1000) is None and R.estimate(r, "2 x 1", 0) is None


def test_job_detail_settings_and_open_job_needs(jm):
    cl = jm.app.app.test_client()
    assert cl.post("/api/settings", json={"ribbon_roll_m": 600, "ribbon_gap_in": 0.125, "ribbon_waste_pct": 0}).status_code == 200
    body, code = jm.app.create_job({**STD, "upc": jm.upc(7), "material": "Paper", "label_size": "4 x 2", "quantity": 1000, "lpr": 500})
    assert code == 201
    jid = body["job"]["id"]
    use = cl.get(f"/api/jobs/{jid}").get_json()["job"]["ribbon_use"]
    assert use["roll_m"] == 600 and use["labels"] == 1000 and use["pull"] == 1
    jm.app.create_job({**STD, "job_ticket": "T200", "upc": jm.upc(8), "label_size": "4 x 2"})       # no material: listed as missing
    d = cl.get("/api/ribbon/needs").get_json()
    assert [(g["code"], g["width"]) for g in d["ribbons"]] == [("AWXFH", '4.33"')]
    assert d["ribbons"][0]["jobs"][0]["labels_left"] == 1000
    assert [m["why"] for m in d["missing"]] == ["no material set"]
    cl.post(f"/api/jobs/{jid}/rolls/1", json={"status": "complete", "operator": "Dana"})                # half done: half the ribbon left
    d = cl.get("/api/ribbon/needs").get_json()
    assert d["ribbons"][0]["jobs"][0]["labels_left"] == 500


@pytest.mark.parametrize("t", ["Hang tag RFID", "hangtags", "HANG-TAG", "Hang_Tag"])
def test_hang_tags_are_found_from_the_item(t):
    assert R.is_hangtag(t)


def test_hang_tags_have_no_gap(jm):
    st = {"ribbon_roll_m": 450, "ribbon_gap_in": 0.125, "ribbon_waste_pct": 0}
    job = {"title": "Hang tag RFID", "label_size": "2 x 3", "ribbon": R.callout("Paper", "2 x 3")}
    e = jm.ribbon_stock.ribbon_estimate(job, 1000, st)
    assert e["gap_in"] == 0 and e["metres"] == round(1000 * 3 * 0.0254, 1) and "no gap" in e["text"]
    assert jm.ribbon_stock.ribbon_estimate({**job, "title": "Care label"}, 1000, st)["gap_in"] == 0.125


def test_catalog_lists_standard_ribbons_in_both_widths_then_colored():
    cat = [(c["code"], c["width"]) for c in R.catalog()]
    assert cat[:6] == [("AWXFH", '2.56"'), ("AWXFH", '4.33"'), ("AXR1", '2.56"'), ("AXR1", '4.33"'), ("AWR1", '2.56"'), ("AWR1", '4.33"')]
    assert len(cat) == 11


def test_ribbon_inventory_counts_receives_uses_and_flags_short_and_reorder(jm):
    cl = jm.app.app.test_client()
    cl.post("/api/settings", json={"ribbon_roll_m": 450, "ribbon_gap_in": 0.125, "ribbon_waste_pct": 0})
    jm.app.create_job({**STD, "upc": jm.upc(9), "material": "Paper", "label_size": "4 x 2", "quantity": 20000, "lpr": 5000})
    post = lambda **b: cl.post("/api/ribbon/inventory", json={"code": "AWXFH", "width": '4.33"', "operator": "Dana", **b})
    row = lambda: next(r for r in cl.get("/api/ribbon/inventory").get_json()["ribbons"] if r["code"] == "AWXFH" and r["width"] == '4.33"')
    assert row()["on_hand"] == 0 and row()["needed"] == 2.4 and row()["state"] == "short"
    assert post(on_hand=2).status_code == 200
    assert post(add=3).get_json()["on_hand"] == 5
    assert post(add=-1).get_json()["on_hand"] == 4
    assert post(add=-10).status_code == 400                                 # can't go below 0
    assert row()["reorder_at"] == 12 and row()["state"] == "low"            # default: fewer than 12 rolls = reorder
    assert post(reorder_at=1.6).status_code == 200
    assert row()["state"] == "ok"                                            # 1.6 left is not fewer than 1.6
    assert post(reorder_at=2).status_code == 200
    r = row()
    assert r["on_hand"] == 4 and r["after"] == 1.6 and r["state"] == "low" and r["reorder_at"] == 2
    log = cl.get("/api/ribbon/inventory").get_json()["log"]
    assert [l["change"] for l in log] == [-1, 3, 2] and log[0]["who"] == "Dana"
    assert post(on_hand="lots").status_code == 400
