"""Proofs carry the RFID tag lock: Locked / Unlocked (Permanent or Non-permanent) plus the kill and access passwords."""
import os
import sys
from types import SimpleNamespace

import pytest

SRC = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
APP = os.path.join(SRC, "proof_library", "app")
if APP not in sys.path:
    sys.path.insert(0, APP)

import label_specs  # noqa: E402
import proof_handoff  # noqa: E402
import workspace  # noqa: E402

FIELDS = ("Tag Lock", "Kill Password", "Access Password")


def _proof(**extra):
    values = {"Customer": "AB&R", "UPC or Item Number": "087818100634", "Label Size": "4 x 2 in", "Item Type": "UPC", **extra}
    return label_specs.fill_template(values)


def test_template_has_the_tag_lock_fields():
    from pypdf import PdfReader
    names = PdfReader(str(label_specs.TEMPLATE)).get_fields()
    for f in FIELDS:
        assert f in names
        assert f in label_specs.TEMPLATE_FIELDS
        assert f in proof_handoff.CARRY             # a replacement proof keeps the same lock settings


def test_builder_writes_the_lock_and_passwords_onto_the_proof(tmp_path):
    pdf, filled = _proof(**{"Tag Lock": "locked - permanent", "Kill Password": "0x1a2b 3c4d", "Access Password": "00000000"})
    assert set(FIELDS) <= set(filled)
    path = tmp_path / "p.pdf"
    path.write_bytes(pdf)
    values = proof_handoff.form_values(path)
    assert values["Tag Lock"] == "Locked - Permanent"
    assert values["Kill Password"] == "1A2B3C4D"
    assert values["Access Password"] == "00000000"


@pytest.mark.parametrize("value", ["1234", "GGGGGGGG", "123456789"])
def test_a_password_that_is_not_8_hex_digits_is_refused(value):
    with pytest.raises(ValueError, match="8 hex digits"):
        _proof(**{"Access Password": value})


def test_an_unknown_lock_state_is_left_off():
    _, filled = _proof(**{"Tag Lock": "Sort of locked"})
    assert "Tag Lock" not in filled


def test_proof_details_show_the_lock_from_the_pdf(tmp_path, monkeypatch):
    import proof_lookup
    path = tmp_path / "p.pdf"
    path.write_bytes(_proof(**{"Tag Lock": "Unlocked - Non-permanent", "Kill Password": "DEADBEEF"})[0])
    monkeypatch.setattr(proof_lookup, "resolve_pdf", lambda p, lib, root: (path, False))
    lock = workspace.tag_lock(object(), tmp_path, SimpleNamespace(id="PF-0000000000000001"))
    assert lock == {"lock": "Unlocked - Non-permanent", "kill": "DEADBEEF", "access": ""}
    assert workspace.lock_rows(lock) == [("Tag lock", "Unlocked - Non-permanent"), ("Kill password", "DEADBEEF")]


def test_a_proof_without_lock_fields_says_so():
    assert workspace.tag_lock(None, None, SimpleNamespace(id="x")) == {"lock": "", "kill": "", "access": ""}
    assert workspace.lock_rows({}) == [("Tag lock", "Not on the proof")]


def test_build_a_proof_and_find_a_proof_offer_it():
    js = open(os.path.join(APP, "web", "label-spec", "label_spec_bridge.js"), encoding="utf-8").read()
    for s in label_specs.LOCK_STATES:
        assert f'"{s}"' in js
    assert '"Kill Password": "pl-kill"' in js and '"Access Password": "pl-access"' in js
    find = open(os.path.join(APP, "web", "js", "find.js"), encoding="utf-8").read()
    assert "'Tag lock'" in find and "'Kill password'" in find and "'Access password'" in find
