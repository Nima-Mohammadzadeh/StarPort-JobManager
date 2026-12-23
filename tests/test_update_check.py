"""The "Update required" alert: asks what update.bat would offer. GitHub is faked: no network."""
import importlib
import io

import pytest

LOG = "## [Unreleased]\n- later\n## [99.1.0] - x\n### Added\n- **Two** `x`\n## [99.0.0] - x\n- One\n## [1.0.0] - x\n- Old\n"


@pytest.fixture
def uc(jm, monkeypatch):
    m = importlib.import_module("update_check")
    m.asked = []
    m.tags = ["v1.0.0", "99.0.0", "v99.1.0"]

    def fake(url):
        m.asked.append(url)
        if m.tags is None or (m.log is None and url.endswith(".md")):
            raise OSError("offline")
        if url.endswith("CHANGELOG.md"):
            return io.BytesIO(m.log.encode())
        return io.BytesIO(("[" + ",".join('{"name": "%s"}' % t for t in m.tags) + "]").encode())
    m.log = LOG
    monkeypatch.setattr(m.UPDATER, "_open", fake)
    return m


def test_newer_release_reaches_the_main_screen(jm, uc):
    c = jm.app.app.test_client()
    d = c.get("/api/stamp").get_json()
    assert d["update"] is None and d["version"] == jm.app.APP_VERSION
    uc.check(jm.app.APP_VERSION)
    assert c.get("/api/stamp").get_json()["update"] == {"version": "99.1.0", "notes": ["Two x", "One"]}
    assert uc.asked[-1].endswith("/v99.1.0/CHANGELOG.md")
    asked = len(uc.asked)
    uc.check(jm.app.APP_VERSION)
    assert len(uc.asked) == asked + 1                    # the notes are only fetched once


def test_offline_keeps_the_last_answer(uc):
    uc.check("3.0.0")
    uc.tags = None
    uc.check("3.0.0")
    assert uc.available()["version"] == "99.1.0"


def test_alert_shows_without_notes_and_picks_them_up_later(uc):
    uc.log = None
    uc.check("3.0.0")
    assert uc.available() == {"version": "99.1.0", "notes": []}
    uc.log = LOG
    uc.check("3.0.0")
    assert uc.available()["notes"] == ["Two x", "One"]


def test_same_or_older_release_is_no_update(uc):
    uc.check("99.1.0")
    assert uc.available() is None
    uc.check("100.0.0")
    assert uc.available() is None
