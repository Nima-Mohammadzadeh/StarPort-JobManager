"""The one address people open Job Manager with: the host PC's name, which stays the same when the network gives
that PC a new IP address."""
import re
import socket

# One name or a dotted one, up to 253 characters. Underscores work in Windows PC names.
_NAME = re.compile(r"(?=.{1,253}\Z)[A-Za-z0-9_]([A-Za-z0-9_-]*[A-Za-z0-9_])?(\.[A-Za-z0-9_]([A-Za-z0-9_-]*[A-Za-z0-9_])?)*")


def lasting(chosen, host, port):
    """'http://<name>:<port>', or '' when other PCs can't reach this one or its name can't be used.
    `chosen` is [server] address in config.ini; blank means this PC's own name."""
    name = (chosen or "").strip()
    if not name:
        if host in ("127.0.0.1", "localhost", "::1"):
            return ""                                   # only this PC can open the app
        name = socket.gethostname()
        if name.lower() == "localhost":
            return ""
    return f"http://{name.lower()}:{port}" if _NAME.fullmatch(name) else ""
