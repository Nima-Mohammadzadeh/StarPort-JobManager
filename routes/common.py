"""
Response helpers shared by every route module.
"""
import gzip

from flask import jsonify, request


# Pages and JSON go out gzip-compressed when the browser accepts it: the main page is about 380 KB and
# shrinks to about 100 KB, a big job list to a tenth. Files (send_file) and small answers go out as they are.
GZIP_MIN_BYTES = 1024


GZIP_TYPES = ("text/html", "application/json", "text/css", "application/javascript", "image/svg+xml")


def gzip_response(resp):
    """after_request hook: app.py registers it for every route."""
    if (resp.direct_passthrough or resp.status_code < 200 or resp.status_code in (204, 206, 304)
            or "Content-Encoding" in resp.headers or resp.mimetype not in GZIP_TYPES
            or "gzip" not in request.headers.get("Accept-Encoding", "").lower()):
        return resp
    body = resp.get_data()
    if len(body) < GZIP_MIN_BYTES:
        return resp
    resp.set_data(gzip.compress(body, compresslevel=6))
    resp.headers["Content-Encoding"] = "gzip"
    resp.vary.add("Accept-Encoding")
    return resp


def err(msg, code=400, **extra):
    return jsonify({"error": msg, **extra}), code


def reply(result):
    """JSON for a service's (body, http status) answer."""
    body, code = result
    return jsonify(body), code
