"""The address that stays the same: the host PC's name, not the IP address the network gives it."""
import pytest

import source


@pytest.fixture
def address(monkeypatch):
    mod = source.load("jobmanager.address")
    monkeypatch.setattr(mod.socket, "gethostname", lambda: "ENCODING-PC")
    return mod


def test_blank_uses_the_pc_name(address):
    assert address.lasting("", "0.0.0.0", 5050) == "http://encoding-pc:5050"


def test_a_name_from_it_wins(address):
    assert address.lasting("jobmanager.example.com", "0.0.0.0", 5050) == "http://jobmanager.example.com:5050"


@pytest.mark.parametrize("bad", ["http://jobs", "jobs:5050", "a b", "x';calc;'", "jobs/", "-jobs", "a..b", "jobs\n"[:4] + "\nx"])
def test_anything_but_a_name_is_not_used(address, bad):
    assert address.lasting(bad, "0.0.0.0", 5050) == ""


def test_nothing_to_share_when_only_this_pc_can_open_it(address, monkeypatch):
    assert address.lasting("", "127.0.0.1", 5050) == ""
    monkeypatch.setattr(address.socket, "gethostname", lambda: "localhost")
    assert address.lasting("", "0.0.0.0", 5050) == ""


def test_settings_page_is_told_the_address(jm, monkeypatch):
    monkeypatch.setattr(jm.app.APPADDR, "lasting", lambda *a: "http://encoding-pc:5050")
    assert jm.app.app.test_client().get("/api/meta").get_json()["address"] == "http://encoding-pc:5050"
