"""
compress.py — smaller answers for the pages
===========================================
The Jobs page is about 600 KB and the job lists 100 KB or more each. A browser that says it takes gzip
(they all do) gets them packed to about a fifth, which matters most on the handhelds' Wi-Fi.

Only answers the app builds in memory are packed: pages and JSON. Files it hands over as they are
(downloads, PDFs, pictures, the scripts in static/) are left alone, so ranges and "not changed" answers
keep working, and so are answers too small to gain anything.
"""
import gzip

from flask import request

MIN_BYTES = 1024
LEVEL = 5                       # most of the saving for about a third of the work of the best level
TYPES = frozenset({"text/html", "application/json", "text/plain", "image/svg+xml"})


def pack(resp):
    """The answer, gzip-compressed when that is safe and worth it. Used as Flask's after_request step."""
    if (resp.direct_passthrough or resp.is_streamed or resp.status_code != 200 or resp.mimetype not in TYPES
            or "Content-Encoding" in resp.headers or "Content-Disposition" in resp.headers):
        return resp
    resp.vary.add("Accept-Encoding")            # a cache between must not hand the packed answer to one that can't read it
    if not request.accept_encodings.quality("gzip"):
        return resp
    data = resp.get_data()
    if len(data) < MIN_BYTES:
        return resp
    resp.set_data(gzip.compress(data, LEVEL, mtime=0))
    resp.headers["Content-Encoding"] = "gzip"
    return resp


def install(app):
    app.after_request(pack)
