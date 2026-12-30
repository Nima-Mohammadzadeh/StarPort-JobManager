"""Looking inside a job's data file (data_rolls.look): first and last rows, row count and serials, and nothing is changed."""
import hashlib
import os
import re
import zipfile
from pathlib import Path

import pytest
from openpyxl import Workbook

import source

ROLLS = source.load("jobmanager.data_rolls")


def _xlsx(path, rows):
    wb = Workbook()
    for r in rows:
        wb.active.append(r)
    wb.save(path)
    return str(path)


def _csv(path, *lines):
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return str(path)


def _state(folder):
    return {os.path.join(d, f): (os.path.getmtime(os.path.join(d, f)), hashlib.sha256(open(os.path.join(d, f), "rb").read()).hexdigest())
            for d, _, names in os.walk(folder) for f in names}


def test_a_jobs_own_file(jm):
    res = jm.job(1, qty=100)
    job, c = res["job"], jm.app.app.test_client()
    name = c.get(f"/api/jobs/{job['id']}/data-files").get_json()["files"][0]["name"]
    before = _state(res["folder_path"])
    r = c.get(f"/api/jobs/{job['id']}/data-files/look", query_string={"name": name})
    d = r.get_json()
    assert r.status_code == 200, d
    rolls = c.get(f"/api/jobs/{job['id']}").get_json()["rolls"]
    assert d["name"] == name and d["header"] == ["Serial #", "UPC", "EPC"]
    assert d["rows"] == sum(x["quantity"] for x in rolls)
    assert d["serials"] == {"first": f"{rolls[0]['serial_start']:,}", "last": f"{rolls[-1]['serial_end']:,}", "in_order": True, "blank": 0}
    assert [n for n, _ in d["first"]] == [1, 2, 3, 4, 5] and d["last"][-1][0] == d["rows"] and len(d["last"]) == 5
    assert d["first"][0][1][2] == rolls[0]["epc_start"] and d["last"][-1][1][2] == rolls[-1]["epc_end"]
    assert _state(res["folder_path"]) == before


def test_only_files_in_the_data_folder(jm):
    res = jm.job(1, qty=10)
    c, url = jm.app.app.test_client(), f"/api/jobs/{res['job']['id']}/data-files/look"
    _csv(Path(res["folder_path"]) / "secret.csv", "EPC", "AA")
    for bad in ("../secret.csv", "secret.csv", "", os.path.join(res["folder_path"], "secret.csv")):
        assert c.get(url, query_string={"name": bad}).status_code == 400, bad
    assert c.get("/api/jobs/99999/data-files/look?name=x.csv").status_code == 404


def test_a_damaged_file_gets_a_plain_message(jm):
    res = jm.job(1, qty=10)
    with open(os.path.join(res["folder_path"], "Data", "broken.xlsx"), "wb") as fh:
        fh.write(b"not a workbook")
    r = jm.app.app.test_client().get(f"/api/jobs/{res['job']['id']}/data-files/look?name=broken.xlsx")
    assert r.status_code == 400 and "couldn't be read" in r.get_json()["error"]


def test_the_file_is_closed_before_it_is_read_through(tmp_path, monkeypatch):
    path = _xlsx(tmp_path / "a.xlsx", [["Serial", "EPC"], [1, "AA"]])
    real = ROLLS.iter_rows

    def moved(p, raw=None):
        os.rename(p, p + ".moved")          # on Windows this fails while the file is open
        return real(p, raw)
    monkeypatch.setattr(ROLLS, "iter_rows", moved)
    assert ROLLS.look(path)["rows"] == 1


@pytest.mark.parametrize("n, first, last", [(0, 0, 0), (1, 1, 0), (5, 5, 0), (7, 5, 2), (10, 5, 5), (500, 5, 5)])
def test_no_row_is_shown_twice(tmp_path, n, first, last):
    d = ROLLS.look(_csv(tmp_path / "a.csv", "Serial,EPC", *(f"{i},E{i}" for i in range(1, n + 1))))
    assert (d["rows"], len(d["first"]), len(d["last"])) == (n, first, last)
    assert [i for i, _ in d["last"]] == list(range(n - last + 1, n + 1))


def test_serials_that_are_not_a_plain_run(tmp_path):
    def serials(name, *rows):
        return ROLLS.look(_csv(tmp_path / name, "Serial,EPC", *rows))["serials"]
    assert serials("shuffled.csv", "3,A", "1,B", "1200,C") == {"first": "1", "last": "1,200", "in_order": False, "blank": 0}
    assert serials("missing.csv", "1,A", ",B", "2,C") == {"first": "1", "last": "2", "in_order": False, "blank": 1}
    assert serials("words.csv", "A-01,A", "A-02,B", "A-03,C") == {"first": "A-01", "last": "A-03", "in_order": None, "blank": 0}
    assert serials("long.csv", "90071992547409931,A", "90071992547409932,B")["last"] == "90,071,992,547,409,932"
    assert ROLLS.look(_csv(tmp_path / "none.csv", "EPC,Item", "AA,1"))["serials"] is None


def test_a_wrong_sheet_size_does_not_hide_rows(tmp_path):
    """Some programs write <dimension ref="A1"/> whatever the sheet holds."""
    good, bad = _xlsx(tmp_path / "good.xlsx", [["Serial", "EPC"]] + [[i, f"E{i}"] for i in range(1, 21)]), str(tmp_path / "bad.xlsx")
    with zipfile.ZipFile(good) as src, zipfile.ZipFile(bad, "w") as out:
        for item in src.namelist():
            data = src.read(item)
            if item.endswith("sheet1.xml"):
                data, hits = re.subn(rb'<dimension ref="[^"]+"', b'<dimension ref="A1"', data)
                assert hits == 1
            out.writestr(item, data)
    assert ROLLS.look(bad)["rows"] == 20
    assert ROLLS.plan([bad], 1, 0, 10)["rows"] == 20
