"""
Tools > Suggestions box and hub API.
"""
import re
from datetime import datetime

from flask import Blueprint, jsonify, request

import db as DB
from routes.common import err
from services.common import actor, now_str
from services.settings import get_setting
from services.suggestions import SUGGEST_NAME_MAX, SUGGEST_TEXT_MAX, suggestions_list, suggestions_table


bp = Blueprint("suggestions", __name__)


@bp.route("/api/suggestions")
def api_suggestions():
    with DB.connect() as conn:
        return jsonify(suggestions_list(conn))


@bp.route("/api/suggestions", methods=["POST"])
def api_suggestion_add():
    data = request.get_json(silent=True) or {}
    text = str(data.get("text") or "").replace("\r\n", "\n").strip()
    name = re.sub(r"\s+", " ", str(data.get("name") or "")).strip()[:SUGGEST_NAME_MAX] or None
    if not text:
        return err("Type a suggestion first.")
    if len(text) > SUGGEST_TEXT_MAX:
        return err(f"Keep it under {SUGGEST_TEXT_MAX:,} characters.")
    with DB.connect() as conn:
        suggestions_table(conn)
        cur = conn.execute("INSERT INTO suggestions (text, name, created_at) VALUES (?,?,?)", (text, name, now_str()))
        conn.commit()
        n = conn.execute("SELECT COUNT(*) FROM suggestions WHERE cleared_at IS NULL AND completed_at IS NULL").fetchone()[0]
    return jsonify({"success": True, "id": cur.lastrowid, "open_count": n})


@bp.route("/api/suggestions/clear", methods=["POST"])
def api_suggestions_clear():
    """Clear the suggestions named in ids, or every open one with all=true. restore=true puts them back."""
    data = request.get_json(silent=True) or {}
    restore = bool(data.get("restore"))
    try:
        ids = [int(i) for i in (data.get("ids") or [])]
    except (TypeError, ValueError):
        return err("Bad suggestion id.")
    if not ids and not data.get("all"):
        return err("Nothing picked to clear.")
    with DB.connect() as conn:
        suggestions_table(conn)
        if restore:
            sql, args = "UPDATE suggestions SET cleared_at=NULL, cleared_by=NULL WHERE cleared_at IS NOT NULL", []
        else:
            sql, args = ("UPDATE suggestions SET cleared_at=?, cleared_by=? WHERE cleared_at IS NULL AND completed_at IS NULL",
                         [now_str(), actor()])
        if ids:
            sql += f" AND id IN ({','.join('?' * len(ids))})"
            args += ids
        changed = conn.execute(sql, args).rowcount
        conn.commit()
        out = suggestions_list(conn)
    return jsonify({"success": True, "changed": changed, **out})


@bp.route("/api/suggestions/<int:sid>/complete", methods=["POST"])
def api_suggestion_complete(sid):
    """Mark one suggestion done: by (who worked on it) and on (date, YYYY-MM-DD, default today).
    reopen=true takes a completed one back to the open list."""
    data = request.get_json(silent=True) or {}
    names = [n.strip() for n in get_setting("encoders", "").split("\n") if n.strip()]
    with DB.connect() as conn:
        suggestions_table(conn)
        row = conn.execute("SELECT * FROM suggestions WHERE id=?", (sid,)).fetchone()
        if not row:
            return err("That suggestion no longer exists.", 404)
        if data.get("reopen"):
            conn.execute("UPDATE suggestions SET completed_on=NULL, completed_by=NULL, completed_at=NULL WHERE id=?", (sid,))
        else:
            if row["cleared_at"] or row["completed_at"]:
                return err("That suggestion is no longer open.", 409, **suggestions_list(conn))
            by = re.sub(r"\s+", " ", str(data.get("by") or "")).strip()[:SUGGEST_NAME_MAX]
            if not by:
                return err("Pick who worked on it.")
            match = next((n for n in names if n.lower() == by.lower()), None)
            if names and not match:
                return err(f"{by} is not on the operator list.", names=names)
            on = str(data.get("on") or "").strip() or datetime.now().strftime("%Y-%m-%d")
            try:
                day = datetime.strptime(on, "%Y-%m-%d")
            except ValueError:
                return err("Pick the date it was taken care of.")
            if day.date() > datetime.now().date():
                return err("The date can't be in the future.")
            conn.execute("UPDATE suggestions SET completed_on=?, completed_by=?, completed_at=? WHERE id=?",
                         (day.strftime("%Y-%m-%d"), match or by, now_str(), sid))
        conn.commit()
        return jsonify({"success": True, **suggestions_list(conn)})
