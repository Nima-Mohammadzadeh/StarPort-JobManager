"""What the customer asked to have changed on a proof (proof_asks.py, /api/proofs/<id>/asks)."""
import pytest

from test_proof_builder import NOW, PDF, file, lib, refused, save, spec  # noqa: F401  (lib is a fixture)

WHO = {"X-Operator": "Dana"}


def add(L, pid, text):
    out = L.add_asks(L.conn, pid, text, "Dana", NOW)
    L.conn.commit()
    return out


def bodies(L, pid):
    return [(a["body"], bool(a["done_at"]), a["filed_n"]) for a in L.get(L.conn, pid)["asks"]]


def tick(L, pid, base, *done, s=None):
    r = L.save_draft(L.conn, pid, s or spec(), base, "Sam", NOW, ticks={str(i): True for i in done})
    L.conn.commit()
    return r


@pytest.fixture
def sent(lib):  # noqa: F811
    """A proof whose first version is with the customer."""
    a = save(lib, spec())
    file(lib, a)
    lib.pid, lib.v1 = a["proof_id"], a["version_id"]
    return lib


def test_each_line_is_a_change_without_its_bullet(sent):
    got = add(sent, sent.pid, "- Make the logo bigger\r\n\r\n  2) UPC ends in 4,  not 9\n• 3 mm gap on top\n> * Move the size\n12 labels a row\n1.5 in wide\n-\n")
    assert [a["body"] for a in got] == ["Make the logo bigger", "UPC ends in 4, not 9", "3 mm gap on top", "Move the size", "12 labels a row", "1.5 in wide"]
    assert {(a["n"], a["added_by"], a["added_at"]) for a in got} == {(1, "Dana", "2026-12-21 09:00:00")}


def test_pasting_the_same_email_again_adds_only_what_is_new(sent):
    add(sent, sent.pid, "Logo bigger\nlogo bigger")
    assert [a["body"] for a in add(sent, sent.pid, "LOGO BIGGER\nNew price")] == ["Logo bigger", "New price"]


def test_what_can_not_be_added_is_refused_whole(sent):
    assert "one line each" in str(refused(sent, sent.add_asks, sent.conn, sent.pid, " \n- \n", "Dana", NOW))
    assert "too long" in str(refused(sent, sent.add_asks, sent.conn, sent.pid, "ok\n" + "x" * 501, "Dana", NOW))
    assert "more than 50" in str(refused(sent, sent.add_asks, sent.conn, sent.pid, "\n".join(map(str, range(51))), "Dana", NOW))
    assert refused(sent, sent.add_asks, sent.conn, 999, "x", "Dana", NOW).code == 404
    assert bodies(sent, sent.pid) == []
    b = save(sent, spec(upc="", item="New", desc="New"))
    assert "not been sent" in str(refused(sent, sent.add_asks, sent.conn, b["proof_id"], "x", "Dana", NOW))


def test_done_lines_close_with_the_pdf_and_open_ones_stay(sent):
    one, two = add(sent, sent.pid, "One\nTwo")
    d = tick(sent, sent.pid, None, one["id"])
    assert [(a["body"], a["done_by"]) for a in d["asks"]] == [("One", "Sam"), ("Two", None)]
    file(sent, d)
    assert bodies(sent, sent.pid) == [("One", True, 2), ("Two", False, None)]
    late = tick(sent, sent.pid, None, one["id"], two["id"])          # an old screen can't touch the closed one
    assert [a["body"] for a in late["asks"]] == ["Two"]
    file(sent, late)
    assert bodies(sent, sent.pid) == [("One", True, 2), ("Two", True, 3)]


def test_a_tick_can_be_taken_back_and_keeps_who_did_it(sent):
    one, = add(sent, sent.pid, "One")
    d = tick(sent, sent.pid, None, one["id"])
    d = sent.save_draft(sent.conn, sent.pid, spec(), d["spec"], "Lee", NOW, ticks={str(one["id"]): True})
    assert d["asks"][0]["done_by"] == "Sam"
    d = sent.save_draft(sent.conn, sent.pid, spec(), d["spec"], "Lee", NOW, ticks={str(one["id"]): False})
    assert (d["asks"][0]["done_at"], d["asks"][0]["done_by"]) == (None, None)


def test_ticks_go_back_when_their_draft_is_deleted_or_replaced(sent):
    one, = add(sent, sent.pid, "One")
    d = tick(sent, sent.pid, None, one["id"])
    sent.delete_draft(sent.conn, d["version_id"], None, "Dana", NOW)
    assert bodies(sent, sent.pid) == [("One", False, None)]
    tick(sent, sent.pid, None, one["id"])
    sent.add_version(sent.conn, sent.pid, PDF, "Dana", NOW)
    assert bodies(sent, sent.pid) == [("One", False, None)]


def test_approving_a_later_version_settles_the_list_and_undo_brings_it_back(sent):
    one, two = add(sent, sent.pid, "One\nTwo")
    d = tick(sent, sent.pid, None, one["id"])
    file(sent, d)
    sent.approve(sent.conn, d["version_id"], "2026-12-21", "Kim", "Email", "Dana", NOW)
    assert bodies(sent, sent.pid) == [("One", True, 2), ("Two", False, 2)]
    sent.unapprove(sent.conn, d["version_id"], "Dana", NOW)
    assert bodies(sent, sent.pid) == [("One", True, 2), ("Two", False, None)]


def test_approving_the_version_the_changes_are_about_keeps_them(sent):
    add(sent, sent.pid, "Next time: new logo")
    sent.approve(sent.conn, sent.v1, "2026-12-21", "Kim", "Email", "Dana", NOW)
    assert bodies(sent, sent.pid) == [("Next time: new logo", False, None)]


def test_over_the_api(jm, sent):
    c, url = jm.app.app.test_client(), f"/api/proofs/{sent.pid}/asks"
    stamp = c.get("/api/stamp").get_json()["stamp"]
    one, two = c.post(url, json={"text": "One\nTwo"}, headers=WHO).get_json()["asks"]
    assert c.get("/api/stamp").get_json()["stamp"] != stamp                      # other PCs see it
    assert c.get("/api/proofs/todo").get_json()["awaiting"][0]["asks"] == [{"body": "One", "done": False}, {"body": "Two", "done": False}]
    for bad in ([], {"x": True}, {str(one["id"]): 1}, {"٣": True}, "1"):
        assert c.post("/api/proofs/drafts", json={"proof_id": sent.pid, "spec": spec(), "base": None, "asks": bad}, headers=WHO).status_code == 400
    d = c.post("/api/proofs/drafts", json={"proof_id": sent.pid, "spec": spec(), "base": None, "asks": {str(one["id"]): True}}, headers=WHO).get_json()
    assert [bool(a["done_at"]) for a in d["asks"]] == [True, False]
    assert [a["body"] for a in c.delete(f"/api/proofs/asks/{two['id']}", headers=WHO).get_json()["asks"]] == ["One"]
    assert c.delete(f"/api/proofs/asks/{two['id']}", headers=WHO).status_code == 404
    file(sent, d)
    assert c.delete(f"/api/proofs/asks/{one['id']}", headers=WHO).status_code == 409
    assert c.get(url).get_json() == {"asks": []}
    assert [e["detail"] for e in c.get(f"/api/proofs/{sent.pid}").get_json()["log"] if e["kind"] == "asks"] == [
        "Took off the list: Two", "The customer asked for 2 changes"]


def test_deleting_a_proof_takes_its_list_with_it(sent):
    b = save(sent, spec(upc="", item="New", desc="New"))
    sent.conn.execute("INSERT INTO proof_asks (proof_id, version_id, body, added_at) VALUES (?, ?, 'x', 'x')", (b["proof_id"], b["version_id"]))
    assert sent.delete_draft(sent.conn, b["version_id"], None, "Dana", NOW)["proof_deleted"]
    assert not sent.conn.execute("SELECT 1 FROM proof_asks").fetchone()
