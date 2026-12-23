"""mock_demo/run_mock.py's options: the sandbox answers only this PC unless --lan is asked for.
Only loaded and called here. Nothing starts the sandbox."""
import configparser
import importlib.util
import os

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _run_mock():
    spec = importlib.util.spec_from_file_location("run_mock", os.path.join(ROOT, "mock_demo", "run_mock.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _config(mock, host):
    ini = configparser.ConfigParser()
    ini.read_string(mock.config_text("site", host))
    return ini


def test_only_this_pc_by_default():
    mock = _run_mock()
    for argv in ([], ["--reset"], ["--LAN-party"]):
        assert mock.options(argv)["host"] == "127.0.0.1", argv
    assert mock.options(["--reset"])["reset"] and not mock.options([])["reset"]


def test_lan_changes_only_the_host():
    mock = _run_mock()
    got = mock.options(["--lan"])
    assert got == {"host": "0.0.0.0", "reset": False}
    here, lan = _config(mock, "127.0.0.1"), _config(mock, got["host"])
    assert lan.get("server", "host") == "0.0.0.0" and here.get("server", "host") == "127.0.0.1"
    lan.set("server", "host", "127.0.0.1")
    assert {s: dict(lan[s]) for s in lan.sections()} == {s: dict(here[s]) for s in here.sections()}


def test_printing_is_off_either_way():
    mock = _run_mock()
    for host in ("127.0.0.1", "0.0.0.0"):
        ini = _config(mock, host)
        assert ini.get("proofs", "auto_print") == "0" and ini.get("proofs", "print_command") == "rem"
        assert ini.get("printing", "roll_sheet") == "off"


def test_lan_message_says_who_can_open_it():
    mock = _run_mock()
    lines = mock.lan_message(["10.0.0.7", "192.168.1.4"], 5051)
    assert lines == ["Anyone on the network can now open this demo.",
                     "On a device open: http://10.0.0.7:5051/rewind",
                     "On a device open: http://192.168.1.4:5051/rewind"]
    assert mock.lan_message([], 5051)[1] == "No network address was found. Use this PC's IP address and port 5051."
    assert all(not ip.startswith("127.") for ip in mock.lan_addresses())
