"""Taking any GS1 EPC apart (jobmanager/epc_read.py), and what Check a tag answers for one that isn't ours."""
import json
import os
import shutil
import subprocess

import pytest

ENGINE = os.path.join(os.path.dirname(__file__), "..", "static", "proofs", "label-engine.js")
CASE_EPC = "3054047918A199C000063D7E"        # from GS1's encoder: GTIN 10073286654790, 7-digit prefix, filter 2, serial 408958


@pytest.fixture
def reader(jm):
    from jobmanager import epc_read           # the jm fixture puts the copied app on the path
    return epc_read


@pytest.fixture
def cl(jm):
    return jm.app.app.test_client()


def look(cl, raw):
    return cl.post("/api/rewind/lookup", json={"raw": raw, "job_id": ""}).get_json()


def rows(says):
    assert says and not says["problem"], says
    return dict(says["rows"])


def pack(*fields):
    """An EPC from (value, bits) pairs."""
    bits = "".join(format(v, f"0{n}b") for v, n in fields)
    bits += "0" * (-len(bits) % 16)
    return format(int(bits, 2), f"0{len(bits) // 4}X")


def test_the_gs1_example(reader):
    says = reader.read(CASE_EPC)
    assert (says["kind"], says["prefix_digits"]) == ("SGTIN-96", 7)
    assert rows(says) == {"Filter value": "2, full case", "Company prefix": "0073286 (7 digits)", "Pack digit": "1",
                          "Item number": "65479", "GTIN": "10073286654790", "Serial": "408958"}


def test_our_own_tags_read_the_same_as_decode_epc(reader):
    from jobmanager.output.generators import decode_epc, generate_epc
    for upc in ("719195001340", "012345678905", "10073286654790"):
        for f in range(8):
            epc = generate_epc(upc, 2 ** 38 - 1, f)
            got, ours = rows(reader.read(epc)), decode_epc(epc)
            assert got.get("UPC", got.get("GTIN")) == ours["upc"] == upc
            assert got["Serial"] == str(ours["serial"]) and got["Filter value"].startswith(f"{f}, ")


@pytest.mark.skipif(not shutil.which("node"), reason="needs node")
def test_agrees_with_the_proof_builder_for_every_kind_and_prefix_length(reader):
    js = """
    const E = require(process.argv[1]), out = [];
    const put = (sch, o, serial) => { const p = E.epcPlan(sch, o); if (!p.ok) throw new Error(sch + ' ' + o.plen + ': ' + p.err);
      const x = p.make(BigInt(serial)); out.push({sch, plen: o.plen, hex: x.hex, human: x.human}); };
    for (const g of ['00614141123452', '04012345678901', '10073286654790']) for (let plen = 6; plen <= 12; plen++) {
      const prefix = g.slice(1, 1 + plen), o = {plen, prefix, gtin14: g, filter: '1', ext: '3', assetType: '123456'.slice(0, 12 - plen), serText: 'A/0'};
      put('SGTIN-96', o, 274877906943); put('SGTIN-198', o, 42);
      put('SSCC-96', {...o, filter: '2'}, 1234); put('GRAI-96', {...o, filter: '0'}, 77); put('GIAI-96', {...o, filter: '0'}, 5150); }
    console.log(JSON.stringify(out));"""
    run = subprocess.run(["node", "-e", js, os.path.abspath(ENGINE)], capture_output=True, text=True)
    assert run.returncode == 0, run.stderr
    tags = json.loads(run.stdout)
    assert len(tags) == 3 * 7 * 5
    for t in tags:
        says = reader.read(t["hex"])
        got = rows(says)
        assert (says["kind"], says["prefix_digits"]) == (t["sch"], t["plen"])
        prefix = got["Company prefix"].split()[0]
        if t["sch"].startswith("SGTIN"):
            code = next(got[k] for k in ("UPC", "EAN", "GTIN") if k in got)
            human = f"(01){code.zfill(14)}(21){got['Serial']}"
        else:
            human = {"SSCC-96": lambda: f"(00){got['SSCC']}", "GRAI-96": lambda: f"(8003)0{got['GRAI']}{got['Serial']}",
                     "GIAI-96": lambda: f"(8004){prefix}{got['Asset number']}"}[t["sch"]]()
        assert human == t["human"], t


@pytest.mark.parametrize("fields, why", [
    ([(0x30, 8), (1, 3), (7, 3), (0, 82)], "company prefix length"),
    ([(0x30, 8), (1, 3), (5, 3), (10 ** 7, 24), (0, 20), (1, 38)], "company prefix is too large for 7 digits"),
    ([(0x30, 8), (1, 3), (5, 3), (1, 24), (10 ** 6, 20), (1, 38)], "item number is too large for 6 digits"),
    ([(0x36, 8), (1, 3), (5, 3), (1, 24), (1, 20), (0, 140)], "no serial"),
    ([(0x36, 8), (1, 3), (5, 3), (1, 24), (1, 20), (ord("#"), 7), (0, 133)], "character"),
])
def test_a_broken_epc_says_what_is_wrong(reader, cl, fields, why):
    epc = pack(*fields)
    says = reader.read(epc)
    assert why in says["problem"] and says["rows"] == []
    r = look(cl, epc)
    assert r["result"] == "invalid" and why in r["message"] and "No job with ticket" not in r["message"]


def test_what_is_not_a_gs1_epc_is_left_alone(reader):
    for v in (None, "", "30", "E2004" + "0" * 19, "BEEF" + "0" * 20, CASE_EPC[:-1], CASE_EPC + "0", "36" + "0" * 22,
              "36" + "F" * 50, "30" + "Z" * 22):
        assert reader.read(v) is None, v


def test_check_a_tag_takes_our_tag_and_a_strange_one_apart(jm, cl):
    job = jm.job(1)["job"]
    ours = cl.get(f"/api/jobs/{job['id']}").get_json()["rolls"][0]["epc_start"]
    r = look(cl, ours)
    assert r["result"] == "found" and rows(r["says"])["UPC"] == job["upc"]

    r = look(cl, " ".join(CASE_EPC[i:i + 4] for i in range(0, 24, 4)).lower())      # as the encoder's page shows it
    assert r["result"] == "not_issued" and rows(r["says"])["GTIN"] == "10073286654790"

    six = pack((0x30, 8), (1, 3), (6, 3), (614141, 20), (12345, 24), (7, 38))        # another company's prefix length
    r = look(cl, six)
    assert r["result"] == "invalid" and "6-digit company prefix, and ours have 7" in r["message"]
    assert rows(r["says"])["Company prefix"] == "614141 (6 digits)" and rows(r["says"])["EAN"] == "6141410123454"


def test_a_long_epc_is_read_and_a_ticket_or_tid_is_not(jm, cl):
    long = pack((0x36, 8), (1, 3), (5, 3), (614141, 24), (12345, 20), (ord("A"), 7), (0, 133))
    r = look(cl, long)
    assert len(long) == 52 and r["message"].startswith("This tag was not made by Job Manager. It is an SGTIN-198")
    assert rows(r["says"])["Serial"] == "A"
    assert look(cl, "E2004" + "0" * 19)["says"] is None and look(cl, "no such ticket")["says"] is None


def test_a_customers_file_still_wins_over_the_reading(jm, cl):
    """Their numbers can start like an EPC without following the rules. The roll is the answer."""
    import csv
    res, code = jm.app.create_job({"customer": "Zed", "title": "Item", "job_ticket": "Z1", "job_type": "special", "quantity": 10, "lpr": 5})
    assert code == 201
    with open(os.path.join(res["folder_path"], "Data", "c.csv"), "w", newline="") as fh:
        csv.writer(fh).writerows([["EPC"], *[[f"30FF{n:020X}"] for n in range(10)]])
    assert cl.post(f"/api/jobs/{res['job']['id']}/rolls/from-data",
                   json={"files": ["c.csv"], "epc_column": 0, "lpr": 5, "apply": True}).status_code == 200
    r = look(cl, f"30FF{7:020X}")
    assert r["result"] == "found" and r["roll"]["roll_number"] == 2
