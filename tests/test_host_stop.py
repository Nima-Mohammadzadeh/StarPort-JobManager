"""The updater can ask the running app to stop without cutting off a save."""
import threading
import time

import pytest

import source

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
    done = []

    def finish():
        done.append("saved")
        web.gate.leave()
    threading.Timer(0.3, finish).start()
    assert web.stop().status_code == 200
    assert done == ["saved"]                     # it answered only after the save finished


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
    host_stop = source.load("host_stop")
    with socket.socket() as running:
        running.bind(("127.0.0.1", 0))
        running.listen()
        (tmp_path / host_stop.TOKEN_FILE).write_text("first")
        host_stop.write_token(str(tmp_path), "0.0.0.0", running.getsockname()[1])
    assert (tmp_path / host_stop.TOKEN_FILE).read_text() == "first"


def test_a_download_still_being_sent_counts_as_unfinished(monkeypatch):
    import socket
    host_stop = source.load("host_stop")
    from waitress.server import create_server
    size = 30_000_000

    def big(environ, start_response):
        start_response("200 OK", [("Content-Length", str(size))])
        return [b"x" * size]
    server = create_server(big, host="127.0.0.1", port=0)
    monkeypatch.setattr(host_stop, "SERVER", server)
    threading.Thread(target=server.run, daemon=True).start()
    client = socket.create_connection(("127.0.0.1", server.effective_port), timeout=10)
    try:
        client.sendall(b"GET / HTTP/1.1\r\nHost: x\r\n\r\n")
        got = len(client.recv(1000))                  # started, and the rest is still waiting to go
        time.sleep(0.5)
        assert not host_stop.sent()
        while got < size:
            got += len(client.recv(1_000_000))
        deadline = time.time() + 5
        while not host_stop.sent() and time.time() < deadline:
            time.sleep(0.05)
        assert host_stop.sent()
    finally:
        client.close()
        server.close()


def test_stop_waits_for_downloads(web, monkeypatch):
    import host_stop
    monkeypatch.setattr(web.app, "STOP_WAIT_SECONDS", 0.2)
    monkeypatch.setattr(host_stop, "sent", lambda: False)
    assert web.stop().status_code == 409
    assert web.exits == []
