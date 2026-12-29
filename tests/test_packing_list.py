"""The packing list that goes with a job (output/packing_list.py)."""
import pytest


@pytest.fixture
def cl(jm):
    return jm.app.app.test_client()


def make(jm):
    jid = jm.job(1, qty=200)["job"]["id"]                 # 204 labels, 50 to a roll: 5 rolls, the last one short
    return jid, jm.app.app.test_client().get(f"/api/jobs/{jid}").get_json()["rolls"]


def sheet(cl, jid, **q):
    r = cl.get(f"/jobs/{jid}/packing-list", query_string=q)
    return r.status_code, r.get_data(as_text=True)


def test_every_roll_is_listed_whatever_its_state(jm, cl):
    jid, rolls = make(jm)
    cl.post(f"/api/jobs/{jid}/rolls/1", json={"status": "complete", "operator": "Sam"})
    code, page = sheet(cl, jid)
    assert code == 200 and len(rolls) == 5 and ">204<" in page
    for r in rolls:
        assert f"{r['serial_start']:,} - {r['serial_end']:,}" in page and r["epc_start"][-5:] in page and r["epc_end"][-5:] in page
    assert "PARTIAL" not in page and "Sam" not in page and "Box" not in page and "window.print" not in page
    assert "window.print" in sheet(cl, jid, print=1)[1]


def test_partial_shipment(jm, cl):
    jid, rolls = make(jm)
    code, page = sheet(cl, jid, rolls="1 \u2013 2, 5")
    assert code == 200 and "PACKING LIST - PARTIAL SHIPMENT" in page and "3 of 5" in page and ">104<" in page
    shown = [f"{r['serial_start']:,} - " in page for r in rolls]
    assert shown == [True, True, False, False, True]
    assert "PARTIAL" not in sheet(cl, jid, rolls="1-5")[1]


@pytest.mark.parametrize("text", ["x", "6", "0", "3-1", "1-2-3", "1,", "-1", "1 2", "1-99999", "1" + " " * 5000 + "x"])
def test_rolls_that_cannot_be_read_are_refused(jm, cl, text):
    jid, _ = make(jm)
    assert sheet(cl, jid, rolls=text)[0] == 400


def test_text_is_escaped_and_a_missing_job_is_a_404(jm, cl):
    jid, _ = make(jm)
    cl.patch(f"/api/jobs/{jid}", json={"title": "<b>Tag</b>"})
    page = sheet(cl, jid)[1]
    assert "&lt;b&gt;Tag" in page and "<b>Tag" not in page
    assert sheet(cl, 99)[0] == 404


def test_a_job_with_no_serials(jm, cl):
    res, code = jm.app.create_job({"customer": "Acme", "title": "Plain", "job_ticket": "P1", "job_type": "special", "quantity": 100, "lpr": 50})
    assert code == 201, res
    page = sheet(cl, res["job"]["id"])[1]
    assert ">100<" in page and "Serial Range" not in page and "EPC" not in page
