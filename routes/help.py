"""
Help screen API: pages (help_pages.py), team tips, photos and page feedback (help_store.py).
"""
from flask import Blueprint, Response, abort, jsonify, render_template, request, send_file

import help_pages as HELP
import help_store as HELP_STORE
from routes.common import err, json_body
from services.common import app_version
from safe import explain


bp = Blueprint("help", __name__)


@bp.route("/api/help")
def api_help():
    return jsonify({**HELP.load(), "tips": HELP_STORE.list_tips()})


@bp.route("/help/m")
def help_mobile():
    """Help sized for the Zebra handhelds and rewind tablets (opened from their "?" button)."""
    return render_template("help_mobile.html", version=app_version())


def _help_call(fn, *args):
    try:
        out = fn(*args)
    except HELP_STORE.HelpError as e:
        return err(explain(e))
    return jsonify({"success": True, **(out if isinstance(out, dict) else {"id": out} if out is not None else {})})


def _hb():
    return json_body()


@bp.route("/api/help/tips", methods=["POST"])
def api_help_tip_new():
    d = _hb()
    return _help_call(HELP_STORE.save_tip, None, d.get("title"), d.get("body"), d.get("page_id"), d.get("name"))


@bp.route("/api/help/tips/<int:tip_id>", methods=["POST"])
def api_help_tip_save(tip_id):
    d = _hb()
    return _help_call(HELP_STORE.save_tip, tip_id, d.get("title"), d.get("body"), d.get("page_id"), d.get("name"))


@bp.route("/api/help/tips/<int:tip_id>/remove", methods=["POST"])
def api_help_tip_remove(tip_id):
    return _help_call(HELP_STORE.remove_tip, tip_id, _hb().get("name"))


@bp.route("/api/help/tips/<int:tip_id>/put-back", methods=["POST"])
def api_help_tip_put_back(tip_id):
    return _help_call(HELP_STORE.put_back_tip, tip_id, _hb().get("name"))


@bp.route("/api/help/tips/removed")
def api_help_tips_removed():
    return jsonify({"tips": HELP_STORE.removed_tips()})


@bp.route("/api/help/tips/<int:tip_id>/history")
def api_help_tip_history(tip_id):
    return jsonify({"versions": HELP_STORE.tip_history(tip_id)})


@bp.route("/api/help/tips/<int:tip_id>/restore", methods=["POST"])
def api_help_tip_restore(tip_id):
    d = _hb()
    try:
        hid = int(d.get("history_id"))
    except (TypeError, ValueError):
        return err("Which version?")
    return _help_call(HELP_STORE.restore_version, tip_id, hid, d.get("name"))


@bp.route("/api/help/photos", methods=["POST"])
def api_help_photo():
    f = request.files.get("file")
    return _help_call(HELP_STORE.add_image, f.read(HELP_STORE.IMAGE_MAX + 1) if f else b"", request.form.get("name"))


@bp.route("/help/upload/<int:image_id>")
def help_upload(image_id):
    img = HELP_STORE.get_image(image_id)
    if not img:
        abort(404)
    resp = Response(img[1], mimetype=img[0])
    resp.headers["Cache-Control"] = "max-age=86400"
    resp.headers["X-Content-Type-Options"] = "nosniff"
    return resp


@bp.route("/api/help/feedback")
def api_help_feedback():
    return jsonify({"pages": HELP_STORE.feedback_summary()})


@bp.route("/api/help/feedback", methods=["POST"])
def api_help_feedback_add():
    d = _hb()
    return _help_call(HELP_STORE.add_feedback, d.get("page_id"), bool(d.get("helpful")), d.get("note"), d.get("name"))


@bp.route("/api/help/feedback/done", methods=["POST"])
def api_help_feedback_done():
    d = _hb()
    return _help_call(HELP_STORE.feedback_done, str(d.get("page_id") or ""), d.get("name"))


@bp.route("/help/img/<name>")
def help_image(name):
    path = HELP.image_path(name)
    if not path:
        abort(404)
    return send_file(path, max_age=3600)


@bp.route("/help/work-instructions.pdf")
def help_pdf():
    path = HELP.pdf_path()
    if not path:
        abort(404)
    return send_file(path, mimetype="application/pdf", download_name=HELP.PDF_NAME)
