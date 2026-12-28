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


# ── From another PC, with the password in config.ini ──────────────────────────
PASSWORD = "Test 50%^ #!@ pass"      # made up; %, # and spaces must survive config.ini
OTHER = "192.168.1.20"


@pytest.fixture
def remote(host, monkeypatch):
    jm, post, can, opened = host
    with open(jm.app.CONFIG_INI, encoding="utf-8") as fh:
        ini = fh.read()
    assert "[updates]" in ini
    with open(jm.app.CONFIG_INI, "w", encoding="utf-8") as fh:
        fh.write(ini.replace("[updates]", f"[updates]\npassword = {PASSWORD}"))
    monkeypatch.setattr(jm.app.UPDATES, "available", lambda: {"version": "99.0.0", "notes": []})

    def send(password=PASSWORD):
        return post(OTHER, json={"password": password})
    return jm, post, can, opened, send


def test_another_pc_with_the_password_updates_without_asking_on_the_host(remote):
    jm, _, can, opened, send = remote
    assert can(OTHER) == "password"
    assert send().get_json() == {"success": True}
    (args, _), = opened
    assert args == ["cmd", "/c", r".\update.bat", "confirmed"]


@pytest.mark.parametrize("given", ["", "test 50%^ #!@ pass", PASSWORD + "x", None, 5])
def test_wrong_password_is_refused(remote, given):
    *_, opened, send = remote
    assert send(given).status_code == 403
    assert opened == []


def test_five_wrong_passwords_lock_other_pcs_out_for_a_while(remote, monkeypatch):
    jm, post, _, opened, send = remote
    now = [1000.0]
    monkeypatch.setattr(jm.app.time, "monotonic", lambda: now[0])
    for _ in range(5):
        assert send("wrong").status_code == 403
    assert send().status_code == 429 and opened == []
    assert post().status_code == 200                      # the host PC itself is never locked out
    now[0] += 301
    assert send().status_code == 200


def test_a_second_click_does_not_open_a_second_update(remote):
    *_, opened, send = remote
    assert send().status_code == 200
    assert send().status_code == 409
    assert len(opened) == 1


def test_nothing_to_install_opens_nothing(remote, monkeypatch):
    jm, *_, opened, send = remote
    monkeypatch.setattr(jm.app.UPDATES, "available", lambda: None)
    assert send().status_code == 409 and opened == []
