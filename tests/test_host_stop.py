"""The updater can ask the running app to stop without cutting off a save."""
import threading
import time

import pytest

SAVE = ("/api/settings", {"encoders": "Sam"})


@pytest.fixture
def web(jm, monkeypatch):
    import host_stop
    exits = []
    monkeypatch.setattr(host_stop, "exit_soon", lambda: exits.append(1))
    token = host_stop.write_token(jm.root)
    c = jm.app.app.test_client()

    def stop(token=token, addr="127.0.0.1"):
        return c.post("/api/host/stop", headers={"X-Stop-Token": token}, environ_base={"REMOTE_ADDR": addr})

    class Web:
        pass
    w = Web()
    w.c, w.stop, w.exits, w.gate, w.app = c, stop, exits, host_stop.GATE, jm.app
    return w


def test_stops_when_nothing_is_running(web):
    assert web.stop().status_code == 200
    assert web.exits == [1]


def test_saves_are_refused_while_stopping_and_reading_still_works(web):
    web.stop()
    r = web.c.post(SAVE[0], json=SAVE[1])
    assert r.status_code == 503
    assert r.get_json()["error"] == "Job Manager is updating. Try again in a few minutes."
    assert web.c.get("/api/serials/health").status_code == 200


@pytest.mark.parametrize("token,addr", [("wrong", "127.0.0.1"), ("", "127.0.0.1"), (None, "192.168.1.20")])
def test_only_the_host_pc_with_the_token_can_ask(web, token, addr):
    r = web.stop(addr=addr) if token is None else web.stop(token=token, addr=addr)
    assert r.status_code == 403
    assert web.exits == []
    assert web.c.post(SAVE[0], json=SAVE[1]).status_code == 200


def test_waits_for_a_save_in_progress(web):
    assert web.gate.enter()
    threading.Timer(0.3, web.gate.leave).start()
    started = time.time()
    assert web.stop().status_code == 200
    assert time.time() - started >= 0.3


@pytest.mark.parametrize("busy", ["save", "background", "backup", "roll sheet"])
def test_gives_up_and_carries_on_when_still_busy(web, monkeypatch, busy):
    monkeypatch.setattr(web.app, "STOP_WAIT_SECONDS", 0.2)
    if busy == "save":
        web.gate.enter()
    elif busy == "background":
        held = web.gate.work()
        held.__enter__()                          # kept, or it would close itself
    elif busy == "backup":
        web.app._backup_lock.acquire()
    else:
        monkeypatch.setattr(web.app.ROLLPRINT, "idle", lambda: False)
    r = web.stop()
    assert r.status_code == 409
    assert web.exits == []
    assert web.gate.enter()                      # saving works again


def test_background_work_does_not_start_while_stopping(web):
    web.stop()
    with web.gate.work() as ok:
        assert not ok


def test_a_second_stop_cannot_reopen_saving(web):
    """Two update windows: the one that gives up must not let saves in while the other is still closing the app."""
    web.gate.enter()                                                        # a long save
    results = []
    first = threading.Thread(target=lambda: results.append(web.gate.stop(2)))
    first.start()
    time.sleep(0.2)
    assert web.gate.stop(0.1) is False                                      # refused, and changes nothing
    assert not web.gate.enter()
    web.gate.leave()
    first.join()
    assert results == [True] and web.gate.stopping


def test_a_second_copy_of_the_app_keeps_the_running_apps_token(tmp_path):
    import socket
    import host_stop
    with socket.socket() as running:
        running.bind(("127.0.0.1", 0))
        running.listen()
        (tmp_path / host_stop.TOKEN_FILE).write_text("first")
        host_stop.write_token(str(tmp_path), "0.0.0.0", running.getsockname()[1])
    assert (tmp_path / host_stop.TOKEN_FILE).read_text() == "first"
