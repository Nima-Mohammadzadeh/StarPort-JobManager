"""launcher.py: the Job Manager window on the host PC. Tried on a small stand-in app in a temporary folder, never a real
install. The window itself opens in tests/update_rehearsal.py on Windows, where run.bat starts it."""
import os
import socket
import subprocess
import sys
import threading
import time

import pytest

import source

APP = '''
import http.server, json, os, sys, threading
print("hello from the app", flush=True)
if os.path.exists("broken"):
    print("[STOP] The database can't be reached"); sys.exit(1)
open(".stop-token", "w").write("secret")
class H(http.server.BaseHTTPRequestHandler):
    def answer(self, code, body):
        self.send_response(code); self.end_headers(); self.wfile.write(json.dumps(body).encode())
    def do_GET(self):
        self.answer(200, {"stamp": "1", "version": "9.9.9"})
    def do_POST(self):
        if self.headers.get("X-Stop-Token") != "secret": return self.answer(403, {})
        if os.path.exists("saving"): return self.answer(409, {})
        self.answer(200, {}); threading.Timer(.2, lambda: os._exit(42)).start()
    def log_message(self, *a): pass
class S(http.server.HTTPServer):
    allow_reuse_address = os.name != "nt"
S(("127.0.0.1", PORT), H).serve_forever()
'''


@pytest.fixture
def L(tmp_path, monkeypatch):
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "local"))
    return source.load("launcher")


@pytest.fixture
def host(L, tmp_path):
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    root = tmp_path / "Job Manager"
    (root / "jobmanager").mkdir(parents=True)
    (root / "jobmanager" / "__init__.py").write_text("")
    (root / "jobmanager" / "address.py").write_text("def lasting(chosen, host, port): return f'http://{chosen}:{port}'\n")
    (root / "config.py").write_text(f"print('noise')\nHOST, PORT, ADDRESS = '127.0.0.1', {port}, 'encoding-pc'\n")
    (root / "app.py").write_text(APP.replace("PORT", str(port)))
    h = L.Host(str(root), L.own_folder(str(root)))
    h.read_settings()
    h.folder = root
    yield h
    if h.child and h.child.poll() is None:
        h.child.kill()
        h.child.wait()


def wait_for(host, what):
    for _ in range(100):
        if host.state()[0] == what:
            return host.state()
        time.sleep(.1)
    pytest.fail(f"{host.state()[0]}, not {what}. {host.log_tail()}")


def test_settings_come_from_the_install(host):
    assert host.address == f"http://encoding-pc:{host.port}" and host.target == "127.0.0.1"


def test_start_stop_and_start_again(host):
    assert host.state()[0] == "stopped"
    assert host.start() is True
    assert wait_for(host, "running")[1]["version"] == "9.9.9"
    assert "hello from the app" in host.log_tail()
    host.stop()
    assert host.state()[0] == "stopped" and host.child.returncode == 42
    assert host.start() is True
    wait_for(host, "running")


def test_never_a_second_copy(host, L):
    host.start()
    first = host.child
    assert host.start() is False                    # still starting
    wait_for(host, "running")
    assert host.start() is False and host.child is first
    other = L.Host(host.root, L.own_folder(host.root))         # the window was closed and opened again
    other.read_settings()
    assert other.start() is False and other.child is None
    assert other.state()[0] == "running"
    other.stop()                                    # and can still stop the app it didn't start
    assert other.state()[0] == "stopped"


def test_app_that_is_saving_is_left_running(host, L):
    host.start()
    wait_for(host, "running")
    (host.folder / "saving").write_text("")
    with pytest.raises(L.update.UpdateError, match="still saving"):
        host.stop()
    assert host.child.poll() is None and host.state()[0] == "running"


def test_stopped_by_the_updater_is_not_a_problem(host, L):
    host.start()
    wait_for(host, "running")
    assert L.update.request_stop(host.root, host.host, host.port)          # what update.bat does
    assert wait_for(host, "updating")


def test_a_failed_start_says_why(host):
    (host.folder / "broken").write_text("")
    host.start()
    wait_for(host, "failed")
    assert "database can't be reached" in host.log_tail()


def test_port_used_by_another_program(host):
    with socket.socket() as s:
        s.bind(("127.0.0.1", host.port))
        s.listen()
        threading.Thread(target=lambda: s.accept()[0].close(), daemon=True).start()
        assert host.state()[0] == "other"


def test_one_window_only(L, tmp_path):
    heard = []
    first, second = L.OneWindow(str(tmp_path)), L.OneWindow(str(tmp_path))
    assert second.tell("show") is False             # none open
    first.listen(lambda word: heard.append(word) or word != "start")
    assert second.tell("show") is True and heard == ["show"]
    assert second.tell("start") is False            # closing for an update: the second one opens
    assert second.tell("delete everything") is False
    first.secret = "something else"
    assert second.tell("show") is False
    first.close()


def test_run_bat_starts_without_the_window_when_it_cant_open(L, monkeypatch, tmp_path, capsys):
    monkeypatch.setitem(sys.modules, "tkinter", None)
    monkeypatch.setattr(L.subprocess, "Popen", lambda *a, **k: pytest.fail("nothing to open"))
    assert L.from_run_bat(L.OneWindow(str(tmp_path))) == 1
    assert "Starting without it" in capsys.readouterr().out


def test_nothing_is_left_in_the_app_folder(host):
    before = set(os.listdir(host.root))
    host.start()
    wait_for(host, "running")
    assert set(os.listdir(host.root)) - before <= {".stop-token", "__pycache__"}


def test_loading_it_does_not_load_the_app():
    code = "import sys, launcher; sys.exit(bool({'app', 'config', 'db', 'tkinter'} & set(sys.modules)))"
    assert subprocess.run([sys.executable, "-c", code], cwd=source.conftest.SRC).returncode == 0


# ── The desktop icon ──────────────────────────────────────────────────────────
def test_the_icon_is_made_once_and_not_put_back(L, monkeypatch, tmp_path):
    calls = []
    monkeypatch.setattr(L, "make_shortcut", lambda root, refresh=False: calls.append(refresh))
    assert L.first_shortcut("root", str(tmp_path)) is True
    assert L.first_shortcut("root", str(tmp_path)) is False
    assert calls == [False, True]                   # after the first time it is only kept up to date


def test_an_icon_that_could_not_be_made_is_tried_again(L, monkeypatch, tmp_path):
    def fail(*a, **k):
        raise L.update.UpdateError("no")
    monkeypatch.setattr(L, "make_shortcut", fail)
    assert L.first_shortcut("root", str(tmp_path)) is False
    monkeypatch.setattr(L, "make_shortcut", lambda *a, **k: None)
    assert L.first_shortcut("root", str(tmp_path)) is True


def shortcut(path, **change):
    """What a .lnk holds, or make one."""
    sets = "".join(f"$s.{k} = '{v}'; " for k, v in change.items())
    code = (f"$s = (New-Object -ComObject WScript.Shell).CreateShortcut('{path}'); {sets}" + ("$s.Save()" if change else
            "$s.TargetPath; $s.Arguments; $s.IconLocation"))
    return subprocess.run(["powershell", "-NoProfile", "-Command", code], capture_output=True, text=True, check=True).stdout.splitlines()


@pytest.mark.skipif(os.name != "nt", reason="Windows shortcuts")
def test_the_real_icon_on_windows(L, monkeypatch, tmp_path):
    desk = tmp_path / "desk top"
    desk.mkdir()
    monkeypatch.setenv("JM_DESKTOP", str(desk))
    icon = desk / "Job Manager.lnk"
    root = str(tmp_path / "Job Manager")
    L.make_shortcut(root, refresh=True)
    assert os.listdir(desk) == []                   # deleted on purpose: not put back
    L.make_shortcut(root)
    L.make_shortcut(root)
    assert os.listdir(desk) == ["Job Manager.lnk"]
    target, args, image = shortcut(icon)
    assert os.path.basename(target).lower() in ("pythonw.exe", "python.exe")
    assert args == '"' + os.path.join(root, "launcher.py") + '"' and "jobmanager.ico" in image
    shortcut(icon, Arguments="--kiosk-printing --app=http://x/")            # someone else's shortcut of that name
    L.make_shortcut(root)
    assert sorted(os.listdir(desk)) == ["Job Manager Host.lnk", "Job Manager.lnk"]
    assert "--kiosk-printing" in shortcut(icon)[1]
