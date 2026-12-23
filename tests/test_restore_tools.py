"""Restoring a backup keeps the ribbon count and the suggestions that are here now."""
import os

import pytest


@pytest.fixture
def RB(jm):
    rb = jm.restore()
    rb.app_is_running = lambda: False
    return rb


@pytest.fixture
def api(jm):
    return jm.app.app.test_client()


def _backup(jm):
    r = jm.app.make_backup()
    assert r["success"], r
    return os.path.join(jm.backups, r["file"])


def _count(api, n):
    assert api.post("/api/ribbon/inventory", json={"code": "AWXFH", "width": '2.56"', "on_hand": n, "operator": "Dana"}).status_code == 200


def _state(api):
    inv = api.get("/api/ribbon/inventory").get_json()
    return inv["ribbons"][0]["on_hand"], len(inv["log"]), [s["text"] for s in api.get("/api/suggestions").get_json()["open"]]


def test_what_is_here_now_wins(jm, RB, api):
    _count(api, 5); api.post("/api/suggestions", json={"text": "first"})
    z = _backup(jm)
    _count(api, 9); api.post("/api/suggestions", json={"text": "second"})
    RB.apply_restore(z, keep=False)
    assert _state(api) == (9, 2, ["second", "first"])


def test_a_backup_from_before_these_tools(jm, RB, api):
    z = _backup(jm)
    _count(api, 9); api.post("/api/suggestions", json={"text": "second"})
    RB.apply_restore(z, keep=False)
    assert _state(api) == (9, 1, ["second"])


def test_the_backups_are_used_when_there_is_nothing_here(jm, RB, api):
    _count(api, 5); api.post("/api/suggestions", json={"text": "first"})
    z = _backup(jm)
    with jm.db.connect() as conn:
        for t in ("ribbon_stock", "ribbon_stock_log", "suggestions"):
            conn.execute(f"DROP TABLE {t}")
        conn.commit()
    RB.apply_restore(z, keep=False)
    assert _state(api) == (5, 1, ["first"])
