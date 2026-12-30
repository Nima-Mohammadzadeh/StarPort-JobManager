"""Match schedule: a schedule saved from Radius next to the jobs. No real export was available, so these tables are made up."""
import datetime as dt
import io

import openpyxl
import pytest

HEAD = ["Job No.", "Customer Name", "Item Description", "Cust PO", "Qty Ordered", "Due Date"]


@pytest.fixture
def cl(jm):
    return jm.app.app.test_client()


@pytest.fixture
def sm(jm):
    return jm.app.SCHEDULE


def xlsx(*rows, title="Schedule"):
    wb = openpyxl.Workbook()
    wb.active.title = title
    for r in rows:
        wb.active.append(r)
    buf = io.BytesIO(); wb.save(buf)
    return buf.getvalue()


def read(cl, data, name="schedule.xlsx"):
    return cl.post("/api/schedule/read", data={"file": (io.BytesIO(data), name)})


def compare(cl, rows, **more):
    r = cl.post("/api/schedule/compare", json={"rows": rows, **more})
    assert r.status_code == 200, r.get_json()
    return r.get_json()


def one(cl, **row):
    return compare(cl, [row], given=list(row))["tickets"][0]


# ── reading ──
def test_excel_with_a_title_above_the_headings(cl):
    d = read(cl, xlsx(["Production schedule"], [None], HEAD, [40162.0, "Contoso", "Tag", "P1", 8000, dt.datetime(2027, 1, 8)])).get_json()
    assert d["header"] == 1 and not d["known"]
    assert d["columns"] == {"ticket": 0, "customer": 1, "title": 2, "po_number": 3, "quantity": 4, "due_date": 5}
    assert d["table"][2] == ["40162", "Contoso", "Tag", "P1", "8000", "2027-01-08"]


@pytest.mark.parametrize("text, enc", [
    ('Ticket,Customer,Qty\n40162,"Contoso, Inc","8,000"\n', "utf-8-sig"),
    ('Ticket;Customer;Qty\r\n40162;Contoso, Inc;8,000\r\n', "cp1252"),
    ('Ticket\tCustomer\tQty\r\n40162\tContoso, Inc\t8,000\r\n', "utf-16"),
    ('Ticket|Customer|Qty\n40162|Contoso, Inc|8,000\n', "utf-8")])
def test_text_files_whatever_the_separator(cl, text, enc):
    d = read(cl, text.encode(enc), "s.csv").get_json()
    assert d["table"] == [["Ticket", "Customer", "Qty"], ["40162", "Contoso, Inc", "8,000"]]


def test_pasted_rows(cl):
    d = cl.post("/api/schedule/read", json={"text": "Ticket\tQty\n40162\t8000"}).get_json()
    assert d["columns"] == {"ticket": 0, "quantity": 1}


@pytest.mark.parametrize("data, says", [
    (b"%PDF-1.7 ...", "PDF"), (b"\xd0\xcf\x11\xe0\xa1\xb1", ".xlsx"), (b"<html><table>", ".xlsx"), (b"", "No table"),
    (b"just words", "No table"), (b"PK\x03\x04 cut off", "Couldn't read"), (b"a,b\n" + b"1,2\n" * 10_001, "10,000 rows")])
def test_files_that_cannot_be_used_say_why(cl, data, says):
    r = read(cl, data)
    assert r.status_code == 400 and says in r.get_json()["error"]


@pytest.mark.parametrize("text, want", [("15,000", 15000), ("15000.00", 15000), ("500 EA", 500), ("15 M", None), ("1.5", None), ("1,50", None), ("0", None), ("-5", None)])
def test_quantities(sm, text, want):
    assert sm.quantity(text) == want


@pytest.mark.parametrize("text, want", [("1/8/27", "2027-01-08"), ("01/08/2027 12:00:00 AM", "2027-01-08"), ("2027-01-08T00:00:00", "2027-01-08"), ("8-Jan-27", "2027-01-08"),
                                        ("Fri, Jan 8, 2027", "2027-01-08"), ("20270108", "2027-01-08"), ("13/01/2027", None), ("soon", None)])
def test_dates(sm, text, want):
    assert sm.day(text) == want


# ── comparing ──
def test_a_ticket_without_a_job(cl):
    t = one(cl, ticket="40162", customer="Contoso", quantity="8,000", due_date="1/8/2027", label_size="4.00 X 6.00")
    assert t["kinds"] == ["missing"] and (t["quantity"], t["due_date"], t["label_size"]) == (8000, "2027-01-08", "4 x 6")


def test_match_quantity_and_due_date(jm, cl):
    jid = jm.job(1, qty=1000, ticket="40151")["job"]["id"]
    cl.patch(f"/api/jobs/{jid}", json={"due_date": "1/6/27"})
    assert one(cl, ticket=" 040151 ", quantity="1,000", due_date="2027-01-06")["kinds"] == []
    t = one(cl, ticket="40151", quantity="1500", due_date="2027-01-08")
    assert t["kinds"] == ["quantity", "due"] and t["job"]["id"] == jid and t["job"]["due_iso"] == "2027-01-06" and t["job"]["can_add"]


def test_added_labels_count_and_the_total_with_overage_is_named(jm, cl):
    jid = jm.job(1, qty=1000, ticket="40151")["job"]["id"]                       # 2% overage: 1,020 encoded
    t = one(cl, ticket="40151", quantity="1020")
    assert t["kinds"] == ["quantity"] and "overage" in t["notes"][0]
    assert cl.post(f"/api/jobs/{jid}/additions", json={"quantity": 500, "added_by": "Sam"}).status_code in (200, 201)
    assert one(cl, ticket="40151", quantity="1500")["kinds"] == []
    assert one(cl, ticket="40151", quantity="1000")["kinds"] == []               # added to replace bad ones


def test_cancelled_finished_and_archived_jobs(jm, cl):
    a, b, c = (jm.job(n, ticket=f"4000{n}")["job"]["id"] for n in (1, 2, 3))
    cl.patch(f"/api/jobs/{a}", json={"status": "Cancelled"})
    with jm.db.connect() as conn:
        conn.execute("UPDATE jobs SET status='Complete' WHERE id IN (?,?)", (b, c))
        conn.execute("UPDATE jobs SET archived_at='2026-12-01 08:00:00' WHERE id=?", (c,))
        conn.commit()
    t = one(cl, ticket="40001", quantity="100")
    assert t["kinds"] == ["missing"] and "cancelled" in t["notes"][0]
    assert one(cl, ticket="40002", quantity="100", due_date="2027-01-08")["kinds"] == []      # done: its date no longer matters
    t = one(cl, ticket="40003", quantity="200", due_date="2027-01-08")
    assert t["kinds"] == ["quantity"] and t["job"]["archived"] and not t["job"]["can_add"]


def test_a_ticket_on_several_lines(jm, cl):
    jm.job(1, qty=100, ticket="40151")
    same = compare(cl, [{"ticket": "40151", "quantity": "100"}] * 3)["tickets"]
    assert len(same) == 1 and same[0]["kinds"] == []
    t = compare(cl, [{"ticket": "40151", "quantity": "100"}, {"ticket": "40151", "quantity": "60"}])["tickets"][0]
    assert t["kinds"] == ["check"] and t["quantity"] is None and "100, 60" in t["notes"][0]


def test_what_cannot_be_read_is_never_called_a_match(jm, cl):
    jm.job(1, qty=100, ticket="40151")
    assert one(cl, ticket="40151", quantity="15 M")["kinds"] == ["check"]
    assert one(cl, ticket="40151", quantity="")["kinds"] == ["check"]
    assert one(cl, ticket="40151", quantity="100", due_date="soon")["kinds"] == ["check"]
    assert one(cl, ticket="40151", quantity="100", due_date="")["notes"] == ["No due date in the file"]


def test_lines_without_a_ticket_and_jobs_not_in_the_file(jm, cl):
    jm.job(1, ticket="40001"); jm.job(2, ticket="40002"); jm.job(3, ticket="40003")
    d = compare(cl, [{"ticket": "40001"}, {"ticket": "Total", "quantity": "9"}, {"quantity": "5"}], others=["40002"])
    assert d["skipped"] == 2 and [j["job_ticket"] for j in d["absent"]] == ["40003"]


def test_comparing_changes_no_job_and_takes_no_serials(jm, cl):
    jm.job(1, qty=100, ticket="40151")
    dump = lambda: [tuple(r) for t in ("jobs", "job_rolls", "activity") for r in jm.db.open().execute(f"SELECT * FROM {t}")]
    before, nxt = dump(), jm.SS.next_start(jm.upc(1))
    compare(cl, [{"ticket": "40151", "quantity": "900", "due_date": "2027-01-08"}, {"ticket": "9", "quantity": "5", "upc": jm.upc(1)}],
            remember={"names": {"ticket": "Job No."}})
    assert dump() == before and jm.SS.next_start(jm.upc(1)) == nxt


# ── remembering the columns ──
def test_the_choice_is_kept_for_the_next_file_with_those_headings(cl):
    compare(cl, [], remember={"names": {"ticket": "Ref", "quantity": "Amount", "bad": "x"}, "only": {"heading": "Dept", "text": "RFID"}})
    d = read(cl, xlsx(["Report"], ["Dept", "Amount", "Ref"], ["RFID", 5, 40162])).get_json()
    assert d["known"] and d["header"] == 1 and d["columns"] == {"ticket": 2, "quantity": 1} and d["only"] == {"column": 0, "text": "RFID"}
    assert not read(cl, xlsx(["Amount", "Ref"], [5, 40162])).get_json()["known"]                      # the column it filters on is gone
    assert not read(cl, xlsx(["Dept", "Amount", "Ref", "Amount"], ["RFID", 5, 40162, 6])).get_json()["known"]   # which Amount?


@pytest.mark.parametrize("body", [None, [], {}, {"rows": "x"}, {"rows": [1]}, {"rows": [], "others": "x"}, {"rows": [{}] * 10_001}])
def test_bad_requests_are_refused(cl, body):
    assert cl.post("/api/schedule/compare", json=body).status_code == 400


def test_odd_values_get_an_answer(cl):
    compare(cl, [{"ticket": 40162, "quantity": 5.0, "due_date": ["x"], "upc": None, "title": {"a": 1}}], others=[1, None], given=[{}], remember={"names": [], "only": 3})
