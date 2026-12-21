"""
Response helpers shared by every route module.
"""
import gzip

from flask import jsonify, request


# Pages, JSON and the app's own /static files go out gzip-compressed when the browser accepts it: the
# main page is about 380 KB and shrinks to about 100 KB, static/js/app.js from 275 KB to about 60 KB.
# Other files (job files, downloads) and small answers go out as they are.
GZIP_MIN_BYTES = 1024
GZIP_TYPES = ("text/html", "application/json", "text/css", "application/javascript", "text/javascript",
              "image/svg+xml")
_static_gz = {}             # (path, etag) -> compressed bytes; static files only change on a restart
STATIC_GZ_KEEP = 64


def _static_body(resp):
    """The compressed body of a /static file, compressed once per file version."""
    key = (request.path, resp.get_etag()[0] or resp.headers.get("Last-Modified"))
    resp.direct_passthrough = False          # send_file streams the file; read it so it can be compressed
    body = resp.get_data()
    if len(body) < GZIP_MIN_BYTES:
        return None
    gz = _static_gz.get(key)
    if gz is None:
        if len(_static_gz) >= STATIC_GZ_KEEP:
            _static_gz.clear()
        gz = _static_gz[key] = gzip.compress(body, compresslevel=6)
    return gz


def gzip_response(resp):
    """after_request hook: app.py registers it for every route."""
    if (resp.status_code < 200 or resp.status_code in (204, 206, 304)
            or "Content-Encoding" in resp.headers or resp.mimetype not in GZIP_TYPES
            or "gzip" not in request.headers.get("Accept-Encoding", "").lower()):
        return resp
    if resp.direct_passthrough:
        if not request.path.startswith("/static/"):
            return resp
        gz = _static_body(resp)
        if gz is None:
            return resp
        tag, _ = resp.get_etag()
        if tag:
            resp.set_etag(tag, weak=True)    # same file, other encoding; keeps 304s working
    else:
        body = resp.get_data()
        if len(body) < GZIP_MIN_BYTES:
            return resp
        gz = gzip.compress(body, compresslevel=6)
    resp.set_data(gz)
    resp.headers["Content-Encoding"] = "gzip"
    resp.vary.add("Accept-Encoding")
    return resp


def json_body():
    """The request's JSON object. Anything else (nothing, a list, broken JSON) counts as empty, so the
    route answers with its own "what is missing" message instead of a server error."""
    data = request.get_json(silent=True)
    return data if isinstance(data, dict) else {}


def text_of(data, key):
    """data[key] as trimmed text; a number is fine, anything else that isn't text counts as blank."""
    v = data.get(key)
    if isinstance(v, bool) or not isinstance(v, (str, int, float)):
        return ""
    return str(v).strip()


def err(msg, code=400, **extra):
    return jsonify({"error": msg, **extra}), code


def reply(result):
    """JSON for a service's (body, http status) answer."""
    body, code = result
    return jsonify(body), code
