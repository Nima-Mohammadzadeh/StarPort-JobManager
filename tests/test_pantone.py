"""The team's Pantone colors for the proof builder (jobmanager/proofs/pantone.py, /api/proofs/pantone)."""
import json

import pytest
import source

R = source.load("jobmanager.ribbon")
URL = "/api/proofs/pantone"
RED = {"name": "186c", "hex": "#C8102E", "ribbon": "Red"}


@pytest.fixture
def api(jm):
    return jm.app.app.test_client()


def names(r):
    return [c["name"] for c in r.get_json()["colors"]]


def test_a_color_is_added_changed_and_removed(api):
    assert api.get(URL).get_json() == {"colors": [], "ribbons": ["Black", "Blue", "Silver", "Gold", "Red", "White"]}
    d = api.post(URL, json=RED).get_json()
    assert d["color"] == {"name": "PANTONE 186 C", "hex": "#c8102e", "ribbon": "Red"} and d["colors"] == [d["color"]]
    api.post(URL, json={"name": "Warm Red C", "hex": "#f9423a"})
    assert names(api.post(URL, json={"name": "PMS 72 c", "hex": "#10069f"})) == ["PANTONE 72 C", "PANTONE 186 C", "PANTONE Warm Red C"]
    changed = api.post(URL, json={"name": "pantone 186 C", "hex": "#c00000", "ribbon": ""}).get_json()
    assert len(changed["colors"]) == 3 and changed["color"]["hex"] == "#c00000"
    assert names(api.delete(URL, json={"name": "PANTONE 186 C"})) == names(api.get(URL)) == ["PANTONE 72 C", "PANTONE Warm Red C"]


@pytest.mark.parametrize("change", [{"name": ""}, {"name": "PANTONE"}, {"name": '"><b>'}, {"name": ["186 C"]}, {"name": "1" * 41}, {"hex": "red"},
                                    {"hex": "#c8102"}, {"hex": None}, {"ribbon": "Green"}, {"ribbon": ["Red"]}])
def test_a_bad_color_is_refused(api, change):
    assert api.post(URL, json={**RED, **change}).status_code == 400
    assert names(api.get(URL)) == []


@pytest.mark.parametrize("saved", ["not json", "{}", '["x", {"name": "y"}]'])
def test_a_damaged_list_reads_as_empty(jm, api, saved):
    with jm.app.get_db() as c:
        c.execute("INSERT INTO app_settings (key, value) VALUES ('pantone_colors', ?)", (saved,)); c.commit()
    assert names(api.get(URL)) == [] and names(api.post(URL, json=RED)) == ["PANTONE 186 C"]


@pytest.mark.parametrize("color, ribbon", [("PANTONE 186 C (Red ribbon)", "Red"), ("PANTONE Red 032 C (Gold ribbon)", "Gold")])
def test_the_job_gets_the_ribbon_picked_for_the_color(color, ribbon):
    assert R.proof_ribbon(color)["color"] == ribbon


def test_a_pantone_color_without_a_stocked_ribbon():
    assert R.proof_ribbon("PANTONE Black C (Black ribbon)") is None
    assert R.proof_ribbon("PANTONE Red 032 C") == {"name": None, "color": "PANTONE Red 032 C"}   # "Red" in its name is not the ribbon
