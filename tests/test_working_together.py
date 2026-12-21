"""Features merged into one release that meet each other: completion, auto-archive, the database guide,
batch add, Tools fill, customer data sheets, rolls from a data file, Help, suggestions and backups."""
import os
import re
import sqlite3
import zipfile
from datetime import datetime, timedelta

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def cl(jm):
    return jm.app.app.test_client()


def multi_db_job(jm, n=1):
    # 980 x 1.02 = 1000 labels, rolls of 200, files of 300: roll 2 crosses from DB 1 into DB 2
    res, code = jm.app.create_job({"customer": "Acme", "title": f"Item {n}", "job_ticket": f"T{n}", "upc": jm.upc(n),
                                   "quantity": 980, "lpr": 200, "qty_db": 300, "overage_pct": 2})
    assert code == 201, res
    return res["job"]["id"]


def roll(c, jid, n, status, **kw):
    return c.post(f"/api/jobs/{jid}/rolls/{n}", json={"status": status, "operator": "Sam", **kw})


def start(c, jid, n, ack):
    return c.post(f"/api/jobs/{jid}/rolls/{n}/printer", json={"printer": "P1", "operator": "Sam", "db_ack": ack})


def age(jm, jid, hours=48, field="completed_at"):
    old = (datetime.now() - timedelta(hours=hours)).strftime("%Y-%m-%d %H:%M:%S")
    conn = jm.app.get_db()
    conn.execute(f"UPDATE jobs SET {field}=?, updated_at=? WHERE id=?", (old, old, jid))
    conn.commit(); conn.close()


def test_multi_database_job_runs_to_complete_and_auto_archive(jm):
    """Database guide + roll safeguards + Complete guard + auto-archive on one job."""
    c = cl(jm)
    jid = multi_db_job(jm)
    # roll 1 needs DB 1 confirmed, then completes; roll 2 crosses into DB 2 and needs that switch confirmed
    assert start(c, jid, 1, None).status_code == 409
    assert start(c, jid, 1, "O:1").status_code == 200
    assert roll(c, jid, 1, "complete").status_code == 200
    assert start(c, jid, 2, "O:1").status_code == 200
    r = roll(c, jid, 2, "complete")
    assert r.status_code == 409 and r.get_json()["problem"] == "db_switch"
    assert roll(c, jid, 2, "complete", db_ack=["O:2"]).status_code == 200
    g = c.get(f"/api/jobs/{jid}").get_json()["db_guide"]
    assert g["produced"] == 400 and g["clear"] in (True, False)

    # Complete with rolls 3-5 still open: asks first, nothing changes
    r = c.patch(f"/api/jobs/{jid}", json={"status": "Complete", "operator": "Dana"})
    assert r.status_code == 409 and r.get_json()["open_rolls"] == [3, 4, 5]
    assert c.get(f"/api/jobs/{jid}").get_json()["job"]["status"] != "Complete"

    # auto-archive never takes a Complete job with open rolls, even an old one
    conn = jm.app.get_db()
    conn.execute("UPDATE jobs SET status='Complete', completed_at='2000-01-01 00:00:00' WHERE id=?", (jid,))
    conn.commit(); conn.close()
    assert c.post("/api/settings", json={"auto_archive_hours": 24}).status_code == 200
    jm.app.auto_archive_completed()
    assert c.get(f"/api/jobs/{jid}").get_json()["job"]["archived_at"] is None

    # finishing the rolls with the job lets auto-archive take it, and the guide still reads the job
    conn = jm.app.get_db(); conn.execute("UPDATE jobs SET status='In Progress' WHERE id=?", (jid,)); conn.commit(); conn.close()
    r = c.patch(f"/api/jobs/{jid}", json={"status": "Complete", "operator": "Dana", "finish_rolls": True})
    assert r.status_code == 200 and r.get_json()["rolls_finished"] == 3
    age(jm, jid)
    assert jm.app.auto_archive_completed() >= 1
    d = c.get(f"/api/jobs/{jid}").get_json()
    assert d["job"]["archived_at"] and d["db_guide"]["produced"] == 1000


def test_cancelled_job_with_a_running_roll_waits_for_auto_archive(jm):
    c = cl(jm)
    busy, idle = jm.job(1)["job"]["id"], jm.job(2)["job"]["id"]
    assert roll(c, busy, 1, "running").status_code == 200
    for jid in (busy, idle):
        assert c.patch(f"/api/jobs/{jid}", json={"status": "Cancelled", "operator": "Dana"}).status_code == 200
        age(jm, jid, field="updated_at")
    assert c.post("/api/settings", json={"auto_archive_hours": 24}).status_code == 200
    jm.app.auto_archive_completed()
    assert c.get(f"/api/jobs/{busy}").get_json()["job"]["archived_at"] is None
    assert c.get(f"/api/jobs/{idle}").get_json()["job"]["archived_at"]


def test_batch_added_job_works_with_tools_fill_and_the_job_button_data(jm):
    c = cl(jm)
    row = {"job_ticket": "B1", "customer": "Acme", "title": "Item", "label_size": "2 x 1", "inlay_type": "M830",
           "material": "Paper", "upc": jm.upc(7), "quantity": "100", "lpr": "50", "due_date": "2027-01-15"}
    out = c.post("/api/jobs/batch", json={"jobs": [row], "confirm_missing": True}).get_json()
    made = [r for r in out["results"] if r["ok"]]
    assert made, out
    jid = made[0]["job_id"]
    f = c.get("/api/tools/from-ticket?ticket=B1").get_json()
    assert f["job_id"] == jid and f["has_serials"] and f["fields"]["upc"] == jm.upc(7)
    d = c.get(f"/api/jobs/{jid}").get_json()
    assert d["db_guide"]["multi"] is False and sum(x["quantity"] for x in d["rolls"]) == d["job"]["quantity"]


def test_custom_sheet_job_and_rolls_from_its_data_file(jm):
    """Customer data sheet job -> rebuild rolls from its own file -> database guide and Tools fill still read it."""
    c = cl(jm)
    sheet = {"customer": "Acme Tags", "first_serial": 500, "epc_column": "EPC",
             "columns": [{"header": "Prefix", "type": "text", "value": "AC0FFEE0"},
                         {"header": "Serial", "type": "serial", "digits": 16, "base": "dec"},
                         {"header": "EPC", "type": "combine", "template": "{Prefix}{Serial}"}]}
    r = c.post("/api/custom-sheets", json=sheet)
    assert r.status_code == 201, r.get_json()
    key = r.get_json()["sheet"]["sheet_key"]
    res, code = jm.app.create_job({"customer": "Acme Tags", "title": "Tag", "job_ticket": "C1", "job_type": "special",
                                   "data_sheet": key, "quantity": 120, "lpr": 50})
    assert code == 201, res
    jid = res["job"]["id"]
    files = c.get(f"/api/jobs/{jid}/data-files").get_json()["files"]
    assert files and "error" not in files[0]
    body = {"files": [files[0]["name"]], "epc_column": files[0]["epc"], "serial_column": files[0]["serial"], "lpr": 40}
    done = c.post(f"/api/jobs/{jid}/rolls/from-data", json={**body, "apply": True}).get_json()
    assert done.get("success"), done
    d = c.get(f"/api/jobs/{jid}").get_json()
    assert [x["quantity"] for x in d["rolls"]] == [40, 40, 40] and d["db_guide"] is not None
    assert c.get("/api/tools/from-ticket?ticket=C1").status_code == 200


def test_help_suggestions_and_db_reports_are_in_backups(jm):
    """Tables made on first use (suggestions, Help feedback and tips, database events) go into the backup zip."""
    c = cl(jm)
    jid = multi_db_job(jm)
    assert c.post("/api/suggestions", json={"text": "More coffee", "name": ""}).status_code == 200
    assert c.post("/api/help/feedback", json={"page_id": "guide/jobs", "helpful": False, "note": "x"}).status_code == 200
    r = c.post(f"/api/jobs/{jid}/db-issues", json={"issue": "damaged", "roll_number": 1, "note": "torn", "operator": "Sam"})
    assert r.status_code == 200, r.get_json()
    b = jm.app.make_backup("test")
    assert b["success"], b
    assert b["verify"]["ok"], b["verify"]
    zpath = os.path.join(jm.app.backup_dir_effective(), b["file"])
    with zipfile.ZipFile(zpath) as z:
        name = next(n for n in z.namelist() if n.endswith(".db"))
        data = z.read(name)
    tmp = zpath + ".db"
    with open(tmp, "wb") as fh:
        fh.write(data)
    con = sqlite3.connect(tmp)
    tables = {r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    assert "suggestions" in tables and any(t.startswith("help_") for t in tables)
    assert con.execute("SELECT COUNT(*) FROM suggestions").fetchone()[0] == 1
    con.close(); os.remove(tmp)


def test_activity_list_reads_every_new_kind(jm):
    c = cl(jm)
    jid = multi_db_job(jm)
    start(c, jid, 1, "O:1"); roll(c, jid, 1, "complete")
    c.post(f"/api/jobs/{jid}/archive", json={"operator": "Dana"})
    c.post("/api/archive/restore", json={"ids": [jid], "operator": "Dana"})
    r = c.get("/api/activity?limit=200")
    assert r.status_code == 200


def test_whats_new_reads_the_merged_changelog(jm):
    pages = {p["id"]: p for a in cl(jm).get("/api/help").get_json()["areas"] for p in a["pages"]}
    un = pages.get("news/unreleased")
    assert un, "the Unreleased lines show as Not released yet"
    text = un.get("body") or un.get("md") or ""
    for words in ("Fill from ticket", "Suggestions box", "Database panel", "Export CSV", "Help screen"):
        assert words in text, words


def _defined(js):
    return set(re.findall(r"(?:async\s+)?function\s+([A-Za-z_$][\w$]*)\s*\(", js)) | \
        set(re.findall(r"(?:const|let|var)\s+([A-Za-z_$][\w$]*)\s*=\s*(?:async\s*)?(?:\([^)]*\)\s*=>|[A-Za-z_$][\w$]*\s*=>|debounce\()", js))


def _inline_scripts(html):
    """Text of every <script> block in a page, read with the standard HTML parser."""
    from html.parser import HTMLParser

    class P(HTMLParser):
        def __init__(self):
            super().__init__(); self.on = False; self.out = []
        def handle_starttag(self, tag, attrs):
            self.on = tag == "script"
        def handle_endtag(self, tag):
            if tag == "script":
                self.on = False
        def handle_data(self, data):
            if self.on:
                self.out.append(data)
    p = P(); p.feed(html)
    return "".join(p.out)


def test_every_inline_handler_calls_a_function_that_exists(jm):
    """After the static file move and seven merges, no onclick/onchange in a page points at a missing function."""
    c = cl(jm)
    js = "".join(open(os.path.join(ROOT, "static", "js", f), encoding="utf-8").read() for f in ("app.js", "help_md.js"))
    builtins = {"if", "return", "event", "this", "document", "window", "location", "history", "setTimeout", "Number",
                "String", "confirm", "alert", "navigator", "localStorage", "N", "$"}
    for url in ("/", "/floor", "/rewind", "/help/m"):
        html = c.get(url).get_data(as_text=True)
        page_js = js if url == "/" else ""
        page_js += _inline_scripts(html)
        known = _defined(page_js) | builtins
        missing = set()
        for h in re.findall(r'\son[a-z]+="([^"]*)"', html):
            for name in re.findall(r"(?<![\w$.'])([A-Za-z_$][\w$]*)\s*\(", h):
                if name not in known:
                    missing.add(name)
        assert not missing, f"{url}: {sorted(missing)}"
    assert "arcade" not in js.lower()
