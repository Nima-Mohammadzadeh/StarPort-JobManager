"""The "Update now" button: the host PC opens update.bat from the app. Popen is faked: nothing runs."""
import os

import pytest


@pytest.fixture
def host(jm, monkeypatch):
    opened = []
    monkeypatch.setattr(jm.app, "SYSTEM", "Windows")
    monkeypatch.setattr(jm.app.subprocess, "Popen", lambda args, **k: opened.append((args, k)))
    with open(os.path.join(jm.root, "update.bat"), "w") as fh:
        fh.write("@echo off\n")
    c = jm.app.app.test_client()

    def post(addr="127.0.0.1", **kw):
        kw.setdefault("json", {})
        return c.post("/api/host/update", environ_base={"REMOTE_ADDR": addr}, **kw)

    def can(addr="127.0.0.1"):
        return c.get("/api/stamp", environ_base={"REMOTE_ADDR": addr}).get_json()["can_update"]
    return jm, post, can, opened


def test_host_pc_opens_the_updater(host):
    jm, post, can, opened = host
    assert can() is True
    assert post().get_json() == {"success": True}
    (args, kw), = opened
    assert args == ["cmd", "/c", r".\update.bat"] and os.path.samefile(kw["cwd"], jm.root)


def test_other_pcs_cannot(host):
    _, post, can, opened = host
    assert can("192.168.1.20") is False
    assert post("192.168.1.20").status_code == 403
    assert opened == []


def test_a_plain_form_post_from_another_web_page_is_refused(host):
    _, post, _, opened = host
    assert post(json=None, data={"a": "1"}).status_code == 403
    assert opened == []


@pytest.mark.parametrize("spoil", ["linux", "nobat"])
def test_only_where_update_bat_can_run(host, monkeypatch, spoil):
    jm, post, can, opened = host
    if spoil == "linux":
        monkeypatch.setattr(jm.app, "SYSTEM", "Linux")
    else:
        os.remove(os.path.join(jm.root, "update.bat"))
    assert can() is False
    assert post().status_code == 400
    assert opened == []
