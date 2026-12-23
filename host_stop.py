"""
host_stop.py: let the updater on the host PC stop the app without cutting off a save
===================================================================================
Saves and background work are counted. Once a stop is asked for, no new ones start,
and the app exits only when the running ones have finished.
"""
import os
import secrets
import socket
import sys
import threading
import time
from contextlib import contextmanager

TOKEN_FILE = ".stop-token"      # in the app folder, new at every start; update.py reads it
EXIT_CODE = 42                  # run.bat closes its window on this one


class Gate:
    def __init__(self):
        self._cond = threading.Condition()
        self._running = 0
        self.stopping = False

    def enter(self):
        """Count a piece of work in. False when the app is stopping, and it must not run."""
        with self._cond:
            if self.stopping:
                return False
            self._running += 1
            return True

    def leave(self):
        with self._cond:
            self._running -= 1
            self._cond.notify_all()

    @contextmanager
    def work(self):
        ok = self.enter()
        try:
            yield ok
        finally:
            if ok:
                self.leave()

    def stop(self, timeout, idle=lambda: True):
        """Wait for the running work. If it takes too long, carry on as before and return False.
        One stop at a time: a second one is refused, so it can't undo the first by giving up."""
        deadline = time.time() + timeout
        with self._cond:
            if self.stopping:
                return False
            self.stopping = True
            while self._running or not idle():
                if time.time() >= deadline:
                    self.stopping = False
                    return False
                self._cond.wait(0.1)
            return True


GATE = Gate()
SERVER = None                   # the waitress server, so unsent answers and downloads can be seen


def sent():
    """True when every answer and download has left this PC."""
    channels = getattr(SERVER, "_map", None) or getattr(SERVER, "map", None) or {}
    return not any(getattr(c, "total_outbufs_len", 0) for c in list(channels.values()))
_token = None


def write_token(folder, host=None, port=None):
    """A new token for this run. Left alone when the app already answers on the port (run.bat opened twice)."""
    global _token
    if port:
        try:
            socket.create_connection(("127.0.0.1" if host in ("0.0.0.0", "") else host, port), timeout=1).close()
            return None
        except OSError:
            pass
    _token = secrets.token_hex(16)
    with open(os.path.join(folder, TOKEN_FILE), "w", encoding="utf-8") as fh:
        fh.write(_token)
    return _token


def token_matches(given):
    return bool(_token) and secrets.compare_digest(_token.encode(), (given or "").encode())


def exit_soon(delay=0.5, limit=60):
    """End the process once the answers still being sent, such as a download, have gone out."""
    def end():
        deadline = time.time() + limit
        while not sent() and time.time() < deadline:
            time.sleep(0.1)
        sys.stdout.flush()
        os._exit(EXIT_CODE)
    threading.Timer(delay, end).start()
