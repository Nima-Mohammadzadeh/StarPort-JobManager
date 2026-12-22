"""
update_check.py: tells the main screen when a newer release is out
==================================================================
Asks GitHub what update.bat would offer (update.py: the highest tagged release), so the alert and the
updater always agree. It only looks: nothing is downloaded to disk or installed. The host PC asks on its own
thread, so a slow or missing internet connection never holds up a page; the last answer is kept.
"""
import http.client
import threading

import update as UPDATER

CHECK_SECONDS = 30 * 60        # GitHub allows 60 questions an hour from one network
RAW = f"https://raw.githubusercontent.com/{UPDATER.REPO}"

_found = {"tag": None, "update": None}


def available():
    """{version, notes} of a newer release, or None. Never waits for the network."""
    return _found["update"]


def _notes(tag, have, new):
    """What's new as a list of sentences. An alert without them is still worth showing."""
    try:
        with UPDATER._open(f"{RAW}/{tag}/CHANGELOG.md") as r:
            text = UPDATER.changes_between(r.read().decode("utf-8", "replace"), have, new)
    except (OSError, http.client.HTTPException):
        return None
    return [ln[2:].strip().replace("**", "").replace("`", "") for ln in text.splitlines() if ln.startswith("- ")]


def check(have):
    try:
        tag, new = UPDATER.latest_release()
    except UPDATER.UpdateError:
        return                                   # offline: keep the last answer
    if UPDATER.parse_version(new) <= UPDATER.parse_version(have):
        _found.update(tag=tag, update=None)
    elif tag != _found["tag"]:
        notes = _notes(tag, have, new)
        _found.update(tag=tag if notes is not None else None,      # no notes yet: ask for them again next time
                      update={"version": new, "notes": notes or []})


def start(have):
    def run():
        while True:
            try:
                check(have)
            except Exception as e:               # an odd answer must not end the checks
                print(f"  [UPD] could not check for a new release: {e}")
            pause.wait(CHECK_SECONDS)
    pause = threading.Event()
    threading.Thread(target=run, daemon=True, name="update-check").start()
