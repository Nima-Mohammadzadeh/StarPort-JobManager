"""Tests and the demo sandbox must never reach a real printer."""
import os
import re
import subprocess

import pytest

import conftest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def test_a_test_install_has_printing_off(jm):
    from jobmanager.proofs import proofs
    from jobmanager.output import rollprint
    assert rollprint.ROLL_SHEET_PRINT == "off" and not rollprint.host_prints() and proofs.PROOF_AUTO_PRINT is False
    meta = jm.app.app.test_client().get("/api/meta").get_json()
    assert meta["roll_print_off"] is True and meta["roll_print_host"] is False


def test_a_new_job_queues_no_roll_sheet(jm, monkeypatch):
    from jobmanager.output import rollprint
    queued = []
    monkeypatch.setattr(rollprint, "submit", lambda *a: queued.append(a))
    res = jm.job(1, qty=200)
    assert res["rolls"] and queued == [] and "roll_sheet_printing" not in res


@pytest.mark.parametrize("cmd", [["C:\\x\\SumatraPDF.exe", "-print-to-default", "-silent", "a.pdf"],
                                 ["C:\\x\\Acrobat.exe", "/t", "a.pdf"], ["lp", "a.pdf"],
                                 '"C:\\x\\SumatraPDF.exe" -print-to-default "a.pdf"'])
def test_print_commands_are_blocked(cmd):
    with pytest.raises(RuntimeError):
        subprocess.Popen(cmd)
    assert conftest.BLOCKED_PRINTS == [cmd]
    conftest.BLOCKED_PRINTS.clear()


def test_the_real_print_code_is_blocked_too(jm, monkeypatch):
    from jobmanager.proofs import proofs
    monkeypatch.setattr(proofs, "_find_pdf_printer", lambda: None)
    assert "Tests must not print" in proofs.print_pdf("a.pdf")
    assert conftest.BLOCKED_PRINTS
    conftest.BLOCKED_PRINTS.clear()


def test_the_sandbox_config_never_prints():
    src = open(os.path.join(ROOT, "mock_demo", "run_mock.py"), encoding="utf-8").read()
    for line in ("auto_print = 0", "print_command = rem", "roll_sheet = off"):
        assert re.search(rf"^{re.escape(line)}$", src, re.M), line


def test_the_browser_does_not_print_when_it_is_off():
    html = open(os.path.join(ROOT, "templates", "index.html"), encoding="utf-8").read()
    body = html.split("function printRollSheets(jobs) {")[1].split("\n}")[0]
    assert "META.roll_print_off" in body.split("PRINT_Q.push")[0]
