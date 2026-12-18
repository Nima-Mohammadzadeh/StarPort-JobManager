"""
proof_engine.py — the Proof Library, running inside Job Manager
================================================================
The Proof Library (find a customer's approved proof, new PDFs, proofs on hold, follow-ups, the label
spec builder) used to be its own app on port 8765. It now lives in proof_library/ and runs inside
Job Manager's own process, so operators reach everything at one address:

    http://<job manager>:5050/proofs/

How it is wired:
  * start() runs the Proof Library's own web server on a private loopback port (127.0.0.1, a free
    port picked by Windows). Nothing outside this PC can reach that port.
  * Flask forwards every /proofs/... request to it (forward()), and puts /proofs in front of the
    Proof Library's own links on the way back (_prefix()), so its pages and Job Manager's never clash.
  * job_status() answers "what is this job's proof?" straight from the Proof Library's registry and
    its proofs-on-hold folder, for the job drawer and the job list.

The Proof Library only ever reads the registry workbook; proofs move into it only when an
administrator publishes them in the Proofs tab (Admin sign-in), as before.
"""
import os
import re
import sys
import threading
import http.client

from config import (PROOF_REGISTRY, PROOF_ROOT, PROOF_LIBRARY_MODE, PROOF_ADMIN_PASSWORD, PROOF_LIBRARY_DIR)

PREFIX = "/proofs"
APP_DIR = os.path.join(PROOF_LIBRARY_DIR, "app")

_lock = threading.Lock()
_state = {"server": None, "port": None, "cache": None, "management": None, "error": ""}

# The Proof Library's own top-level paths. Only these get /proofs put in front; anything else is left alone.
# A folder ("api/") matches anything under it; a page or file must end there ("/search", "/search?q=..").
_ROOTS = ("api/", "web/", "pdf/", "proof/", "manage/", "label-spec/", "manage", "label-spec", "label_spec_bridge.js",
          "search", "revision", "health", "logo.png", "favicon.ico", "style.css", "queue.js", "refresh.js", "embed.js")
# A link starts right after a quote, a backtick, "(" (CSS url()) or "=" (unquoted attributes), and then "/<root>".
_LINK = re.compile(r"""(?<=["'`(=])/(?=%s)""" % "|".join(
    re.escape(r) if r.endswith("/") else re.escape(r) + r"""(?:[?#"'`)\s]|$)""" for r in _ROOTS))
_TEXT = ("text/html", "text/javascript", "text/css", "application/json", "application/javascript")


def enabled():
    return _state["server"] is not None


def error():
    return _state["error"]


def _import_library():
    if APP_DIR not in sys.path:
        sys.path.insert(0, APP_DIR)


def start():
    """Start the Proof Library inside this process. Never stops Job Manager: a problem is printed and the
    Proofs tab says what is wrong."""
    if PROOF_LIBRARY_MODE != "builtin":
        _state["error"] = "The Proofs tab is turned off ([proofs] library = off in config.ini)."
        return False
    with _lock:
        if _state["server"] is not None:
            return True
        try:
            if not os.path.isdir(APP_DIR):
                raise FileNotFoundError(f"the Proof Library folder is missing: {APP_DIR}")
            if not os.path.isdir(PROOF_ROOT):
                raise FileNotFoundError(f"the proof folder can't be reached: {PROOF_ROOT}")
            _import_library()
            from web_host import Server, RegistryCache
            from hosted_management import Management, password_record
            book = PROOF_REGISTRY
            cache = RegistryCache(book, __import__("pathlib").Path(PROOF_ROOT))
            cache.snapshot()                                   # fails here (not later) when the registry can't be read
            password = password_record(PROOF_ADMIN_PASSWORD) if PROOF_ADMIN_PASSWORD else None
            management = Management(cache, password, temporary=not PROOF_ADMIN_PASSWORD)
            server = Server(("127.0.0.1", 0), cache, [], management)
            server.label_specs = True
            server.proof_handoff = True
            server.home = "workspace"
            threading.Thread(target=server.serve_forever, daemon=True, name="proof-library").start()
            management.start()
            _state.update(server=server, port=server.server_address[1], cache=cache, management=management, error="")
            import version
            print(f"[PROOFS] Proof Library {version.LABEL} is running inside Job Manager at {PREFIX}/")
            return True
        except Exception as e:                                 # noqa: BLE001 — report it, keep Job Manager running
            _state["error"] = f"The Proofs tab could not start: {e}"
            print(f"[PROOFS] {_state['error']}")
            return False


def stop():
    with _lock:
        server, management = _state["server"], _state["management"]
        _state.update(server=None, port=None, cache=None, management=None)
    if management:
        management.close()
    if server:
        server.shutdown()
        server.server_close()


def _prefix(text):
    return _LINK.sub(PREFIX + "/", text)


def forward(method, path, query, headers, body, host_origin):
    """Send one browser request to the Proof Library and return (status, headers, body) for Flask.
    path is the part after /proofs (always starts with "/"). host_origin is how the browser reached
    Job Manager (e.g. http://10.44.4.15:5050), so the Proof Library's same-origin checks still work."""
    port = _state["port"]
    if not port:
        raise RuntimeError(error() or "The Proofs tab is not running.")
    inner = f"http://127.0.0.1:{port}"
    send = {k: v for k, v in headers.items() if k.lower() in (
        "content-type", "content-length", "cookie", "x-csrf-token", "accept", "if-none-match", "x-requested-with")}
    send["Host"] = f"127.0.0.1:{port}"
    origin = headers.get("Origin")
    if origin:
        # Same page, same Job Manager address: present it as the Proof Library's own origin. Anything else stays
        # foreign and is refused by the Proof Library exactly as before.
        send["Origin"] = inner if origin == host_origin else origin
    conn = http.client.HTTPConnection("127.0.0.1", port, timeout=60)
    try:
        conn.request(method, path + (("?" + query) if query else ""), body=body or None, headers=send)
        r = conn.getresponse()
        data = r.read()
        out = []
        for k, v in r.getheaders():
            kl = k.lower()
            if kl in ("content-length", "connection", "transfer-encoding", "server", "date"):
                continue
            if kl == "set-cookie":
                v = re.sub(r"(?i)\bPath=/", f"Path={PREFIX}/", v)
            elif kl == "location" and v.startswith("/"):
                v = PREFIX + v if not v.startswith(PREFIX + "/") else v
            elif kl == "location" and v.startswith(inner):
                v = PREFIX + v[len(inner):]
            out.append((k, v))
        ctype = (r.getheader("Content-Type") or "").split(";")[0].strip().lower()
        if ctype in _TEXT:
            data = _prefix(data.decode("utf-8")).encode("utf-8")
        return r.status, out, data
    finally:
        conn.close()


# ── Proof status for jobs ───────────────────────────────────────────────────────────────────

def _key(value):
    s = re.sub(r"\D", "", str(value or ""))
    return s.lstrip("0") or "0" if s else ""


def _item_key(value):
    """UPCs compare by digits without leading zeros; item numbers compare case-insensitively."""
    s = str(value or "").strip()
    return ("upc", _key(s)) if s.isdigit() else ("item", s.upper())


def job_status(job_number, ticket=None, upc=None, customer=None, size=None, desc=None):
    """What the Proof Library knows about this job's proof:
         approved  — a reviewed proof is linked to the job (by job number, ticket, UPC or proof ID)
         on_hold   — no reviewed proof yet, but one was sent from the label spec builder and waits for an admin
         missing   — nothing in the Proof Library for this job
         off       — the Proofs tab is not running
       Never raises: a problem comes back as state "error" with a plain message."""
    if not enabled():
        return {"state": "off", "message": error()}
    try:
        _import_library()
        import workspace as ws
        import proof_handoff as ph
        cache = _state["cache"]
        lib, _ = cache.snapshot()
        found = {}
        for number in (job_number, ticket):
            if not number:
                continue
            for p in ws.job(lib, cache.root, str(number))["proofs"]:
                found.setdefault(p["id"], p)
        if not found and upc:
            # Jobs made before the job links file existed: match the job's UPC / item to reviewed proofs directly.
            from registry_source import approved
            want = _item_key(upc)
            for p in lib.records:
                if approved(p) and _item_key(p.item) == want:
                    d = ws.details(p)
                    found.setdefault(p.id, dict(d, id=p.id))
        proofs = [{"id": p["id"], "customer": p.get("customer"), "item": p.get("item"), "size": p.get("size"),
                   "status": p.get("status"), "tone": p.get("tone"),
                   "pdf": (PREFIX + p["pdf"]) if p.get("pdf") else None} for p in found.values()]
        holds = []
        if upc:
            want = _item_key(upc)
            for h in ph.list_jobs(cache.root, status=ph.HOLDING):
                if _item_key(h.get("item")) == want:
                    holds.append({"id": h.get("id"), "customer": h.get("customer"), "item": h.get("item"),
                                  "size": h.get("size"), "created_at": h.get("created_at")})
        state = "approved" if proofs else ("on_hold" if holds else "missing")
        from urllib.parse import urlencode, quote
        link = f"{PREFIX}/?job={quote(str(job_number))}" if job_number else f"{PREFIX}/"
        out = {"state": state, "proofs": proofs, "holds": holds, "link": link}
        if state == "missing":
            # Start a label spec in the builder already filled in from the job.
            prefill = {"pl": "1", "customer": customer, "item": upc, "size": size, "desc": desc, "ref": job_number,
                       "type": "UPC" if str(upc or "").isdigit() else ""}
            out["build"] = f"{PREFIX}/?" + urlencode({"build": urlencode({k: v for k, v in prefill.items() if v})})
        return out
    except Exception as e:                                     # noqa: BLE001
        print(f"[PROOFS] job proof lookup failed: {e!r}")             # details stay in the host window
        return {"state": "error", "message": "The Proof Library could not be read. See the Job Manager window on the host."}
