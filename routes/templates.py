"""
Templates API: matching, browsing and changing the Master Templates files.
"""
import os
import re
import shutil
from datetime import datetime

from flask import Blueprint, abort, jsonify, request, send_file

from config import THUMBNAIL_DIR
import db as DB
from routes.common import err, json_body
from services.common import now_str
from services.template_library import TPL_RESERVED, clean_template_folder, clean_template_name, path_inside, same_path, thumb_for, thumb_ids, tpl_get, tpl_log, tpl_public, tpl_register, tpl_rel_dir, tpl_root, tpl_save_upload, tpl_stat_update, tpl_used_counts, tpl_versions, unique_path, sync_templates
from services.template_match import match_templates_fresh
from safe import explain, inside


bp = Blueprint("templates", __name__)


@bp.route("/api/templates/match")
def api_templates_match():
    a = request.args
    return jsonify(match_templates_fresh(a.get("upc", ""), a.get("customer", ""),
                                         a.get("label_size", ""), a.get("part_number", "")))


@bp.route("/api/templates")
def api_templates():
    """List templates. With no `per` it returns the first 40 matches (the job-picker's shape);
    with `per` it pages. `folder` limits to a folder and its subfolders ('.' = top level only)."""
    a = request.args
    q = a.get("q", "").strip()
    folder = a.get("folder")
    sort = a.get("sort") if a.get("sort") in ("name", "modified", "size", "used") else "name"
    desc = a.get("dir") == "desc"
    sql, params = "SELECT * FROM btw_templates WHERE active=1", []
    for w in re.split(r"[\s\-_]+", q):
        if w:
            sql += " AND (name || ' ' || file_path) LIKE ?"; params.append(f"%{w}%")
    root = tpl_root()
    with DB.connect() as conn:
        rows = [dict(r) for r in conn.execute(sql, params)]
        total = conn.execute("SELECT COUNT(*) FROM btw_templates WHERE active=1").fetchone()[0]
        used = tpl_used_counts(conn)
    thumbs = thumb_ids()
    items = [tpl_public(r, root, thumbs, used) for r in rows]
    if folder is not None:
        if folder == ".":
            items = [t for t in items if t["folder"] == ""]
        else:
            f = folder.strip("/")
            items = [t for t in items if t["folder"] == f or t["folder"].startswith(f + "/")]
    keys = {"name": lambda t: t["name"].lower(), "modified": lambda t: t["modified"] or "",
            "size": lambda t: t["size"] or 0, "used": lambda t: t["used"]}
    items.sort(key=keys["name"])                          # ties fall back to name order
    if sort != "name" or desc:
        items.sort(key=keys[sort], reverse=desc)
    matched = len(items)
    try:
        per = max(1, min(200, int(a.get("per") or 0))) if a.get("per") else 40
        page = max(1, int(a.get("page") or 1))
    except ValueError:
        per, page = 40, 1
    pages = max(1, -(-matched // per))
    page = min(page, pages)
    items = items[(page - 1) * per: page * per]
    for t in items:
        t["missing"] = not os.path.isfile(t["file_path"])
    return jsonify({"templates": items, "total": total, "matched": matched, "page": page, "pages": pages, "per": per})


@bp.route("/api/templates/folders")
def api_template_folders():
    root = tpl_root()
    with DB.connect() as conn:
        paths = [r["file_path"] for r in conn.execute("SELECT file_path FROM btw_templates WHERE active=1")]
    direct = {}
    for p in paths:
        d = tpl_rel_dir(root, p)
        direct[d] = direct.get(d, 0) + 1
    dirs = {d for d in direct if d}

    def scan(base, rel, depth):
        if depth > 4:
            return
        try:
            with os.scandir(base) as it:
                for e in it:
                    if e.is_dir() and e.name not in TPL_RESERVED:
                        r = f"{rel}/{e.name}" if rel else e.name
                        dirs.add(r); scan(e.path, r, depth + 1)
        except OSError:
            pass
    root_ok = os.path.isdir(root)
    if root_ok:
        scan(root, "", 1)
    for d in list(dirs):                                  # every ancestor of a folder is a folder too
        parts = d.split("/")
        for i in range(1, len(parts)):
            dirs.add("/".join(parts[:i]))
    out = []
    for d in sorted(dirs, key=str.lower):
        n = sum(c for k, c in direct.items() if k == d or k.startswith(d + "/"))
        out.append({"path": d, "name": d.split("/")[-1], "depth": d.count("/"), "count": n})
    return jsonify({"root": root, "root_ok": root_ok, "total": len(paths), "top": direct.get("", 0), "folders": out})


@bp.route("/api/templates/<int:tid>")
def api_template_detail(tid):
    row = tpl_get(tid)
    if not row:
        return err("Template not found", 404)
    root = tpl_root()
    with DB.connect() as conn:
        used = tpl_used_counts(conn)
        base = os.path.basename(row["file_path"])
        jobs = [dict(r) for r in conn.execute(
            """SELECT id, job_number, job_ticket, customer, status FROM jobs
           WHERE template_path IS NOT NULL AND lower(template_path) LIKE ? ORDER BY id DESC LIMIT 8""",
            (f"%- {base.lower()}",))]
    t = tpl_public(row, root, thumb_ids(), used)
    t["missing"] = not os.path.isfile(row["file_path"])
    t["jobs"] = jobs
    t["versions"] = tpl_versions(root, os.path.splitext(base)[0])
    return jsonify(t)


@bp.route("/api/templates/<int:tid>/rename", methods=["POST"])
def api_template_rename(tid):
    row = tpl_get(tid)
    if not row:
        return err("Template not found", 404)
    stem, bad = clean_template_name(json_body().get("name"))
    if bad:
        return err(bad)
    old = row["file_path"]
    new = inside(os.path.dirname(old), stem + ".btw")
    if same_path(new) == same_path(old):
        return jsonify({"success": True})
    if os.path.exists(new):
        return err(f'A template called "{stem}" is already in that folder')
    if not os.path.isfile(old):
        return err("The file isn't on disk any more. Rescan Master Templates.")
    try:
        os.rename(old, new)
        root = tpl_root()
        old_stem = os.path.splitext(os.path.basename(old))[0]
        for v in tpl_versions(root, old_stem):           # keep the version history with the template
            vdir = os.path.join(root, "_Previous versions")
            os.rename(inside(vdir, v["file"]), inside(vdir, stem + v["file"][len(old_stem):]))
    except OSError as e:
        return err(explain(e))
    with DB.connect() as conn:
        conn.execute("UPDATE btw_templates SET name=?, file_path=?, updated_at=? WHERE id=?", (stem, new, now_str(), tid))
        tpl_log(conn, f'Template renamed: "{os.path.basename(old)}" to "{stem}.btw"')
        conn.commit()
    return jsonify({"success": True})


@bp.route("/api/templates/<int:tid>/move", methods=["POST"])
def api_template_move(tid):
    row = tpl_get(tid)
    if not row:
        return err("Template not found", 404)
    root = tpl_root()
    parts, bad = clean_template_folder(json_body().get("folder"))
    if bad:
        return err(bad)
    dest_dir = os.path.join(root, *parts)
    old = row["file_path"]
    new = os.path.join(dest_dir, os.path.basename(old))
    if not path_inside(root, new):
        return err("That folder is outside Master Templates")
    if same_path(new) == same_path(old):
        return jsonify({"success": True})
    if os.path.exists(new):
        return err("A template with that name is already in that folder")
    if not os.path.isfile(old):
        return err("The file isn't on disk any more. Rescan Master Templates.")
    try:
        os.makedirs(dest_dir, exist_ok=True)
        shutil.move(old, new)
    except OSError as e:
        return err(explain(e))
    with DB.connect() as conn:
        conn.execute("UPDATE btw_templates SET file_path=?, updated_at=? WHERE id=?", (new, now_str(), tid))
        tpl_log(conn, f'Template "{os.path.basename(old)}" moved to {"/".join(parts) or "the top level"}')
        conn.commit()
    return jsonify({"success": True})


@bp.route("/api/templates/<int:tid>/duplicate", methods=["POST"])
def api_template_duplicate(tid):
    row = tpl_get(tid)
    if not row or not os.path.isfile(row["file_path"]):
        return err("Template file not found", 404)
    stem, bad = clean_template_name(json_body().get("name") or
                            os.path.splitext(os.path.basename(row["file_path"]))[0] + " copy")
    if bad:
        return err(bad)
    new = inside(os.path.dirname(row["file_path"]), stem + ".btw")
    if os.path.exists(new):
        return err(f'A template called "{stem}" is already in that folder')
    try:
        shutil.copy2(row["file_path"], new)
    except OSError as e:
        return err(explain(e))
    with DB.connect() as conn:
        nid = tpl_register(conn, new)
        tpl_log(conn, f'Template "{os.path.basename(row["file_path"])}" duplicated as "{stem}.btw"')
        conn.commit()
    return jsonify({"success": True, "id": nid})


@bp.route("/api/templates/<int:tid>/replace", methods=["POST"])
def api_template_replace(tid):
    row = tpl_get(tid)
    if not row:
        return err("Template not found", 404)
    f = request.files.get("file")
    if not f or not f.filename or not f.filename.lower().endswith(".btw"):
        return err("Choose a BarTender .btw file")
    path, root = row["file_path"], tpl_root()
    if os.path.isfile(path):                              # keep the file being replaced
        vdir = os.path.join(root, "_Previous versions")
        stem = os.path.splitext(os.path.basename(path))[0]
        try:
            os.makedirs(vdir, exist_ok=True)
            shutil.copy2(path, unique_path(os.path.join(
                vdir, f"{stem} (replaced {datetime.now().strftime('%Y-%m-%d %H%M%S')}).btw")))
        except OSError as e:
            return err(f"Couldn't keep the old version, so nothing was changed: {explain(e)}")
    bad = tpl_save_upload(f, path)
    if bad:
        return err(bad)
    with DB.connect() as conn:
        conn.execute("UPDATE btw_templates SET updated_at=? WHERE id=?", (now_str(), tid))
        tpl_stat_update(conn, path)
        tpl_log(conn, f'Template "{os.path.basename(path)}" replaced with a new file (the old one is kept in _Previous versions)')
        conn.commit()
    return jsonify({"success": True})


@bp.route("/api/templates/<int:tid>/remove", methods=["POST"])
def api_template_remove(tid):
    """Take a template out of the library by moving the file to _Removed. It can be moved back by hand."""
    row = tpl_get(tid)
    if not row:
        return err("Template not found", 404)
    root, path = tpl_root(), row["file_path"]
    if os.path.isfile(path):
        try:
            os.makedirs(os.path.join(root, "_Removed"), exist_ok=True)
            shutil.move(path, unique_path(os.path.join(root, "_Removed", os.path.basename(path))))
        except OSError as e:
            return err(explain(e))
    with DB.connect() as conn:
        conn.execute("UPDATE btw_templates SET active=0, updated_at=? WHERE id=?", (now_str(), tid))
        tpl_log(conn, f'Template "{os.path.basename(path)}" removed (the file is in _Removed)')
        conn.commit()
    return jsonify({"success": True})


@bp.route("/api/templates/<int:tid>/download")
def api_template_download(tid):
    row = tpl_get(tid)
    if not row or not os.path.isfile(row["file_path"]):
        return err("Template file not found", 404)
    return send_file(row["file_path"], as_attachment=True, download_name=os.path.basename(row["file_path"]))


@bp.route("/api/templates/<int:tid>/versions/<path:fname>")
def api_template_version_download(tid, fname):
    row = tpl_get(tid)
    root = tpl_root()
    vdir = os.path.join(root, "_Previous versions")
    stem = os.path.splitext(os.path.basename(row["file_path"]))[0] if row else None
    kept = next((v["file"] for v in tpl_versions(root, stem) if v["file"] == fname), None) if row else None
    if not kept:                                         # only a file that is listed for this template
        return err("Version not found", 404)
    p = os.path.join(vdir, kept)
    return send_file(p, as_attachment=True, download_name=os.path.basename(p))


@bp.route("/api/templates/folders", methods=["POST"])
def api_template_folder_create():
    d = json_body()
    parts, bad = clean_template_folder(f"{d.get('parent') or ''}/{d.get('name') or ''}")
    if bad or not parts:
        return err(bad or "Type a folder name")
    root = tpl_root()
    if not os.path.isdir(root):
        return err("The Master Templates folder isn't reachable")
    path = inside(root, *parts)
    if os.path.exists(path):
        return err("That folder already exists")
    try:
        os.makedirs(path)
    except OSError as e:
        return err(explain(e))
    return jsonify({"success": True, "path": "/".join(parts)})


@bp.route("/api/templates/upload", methods=["POST"])
def api_template_upload():
    f = request.files.get("file")
    if not f or not f.filename or not f.filename.lower().endswith(".btw"):
        return err("Choose a BarTender .btw file")
    root = tpl_root()
    parts, bad = clean_template_folder(request.form.get("folder"))
    if bad:
        return err(bad)
    stem, bad = clean_template_name(os.path.basename(f.filename))
    if bad:
        return err(bad)
    dest_dir = os.path.join(root, *parts)
    dest = inside(dest_dir, stem + ".btw")
    if os.path.exists(dest):
        return err(f'"{stem}.btw" is already in that folder. Use Replace file on it instead.')
    try:
        os.makedirs(dest_dir, exist_ok=True)
    except OSError as e:
        return err(explain(e))
    bad = tpl_save_upload(f, dest)
    if bad:
        return err(bad)
    with DB.connect() as conn:
        nid = tpl_register(conn, dest)
        tpl_log(conn, f'Template "{stem}.btw" added to {"/".join(parts) or "the top level"}')
        conn.commit()
    return jsonify({"success": True, "id": nid})


@bp.route("/api/templates/sync", methods=["POST"])
def api_templates_sync():
    r = sync_templates()
    return jsonify(r) if r["success"] else err(r["error"])


@bp.route("/api/templates/<int:tid>/thumbnail")
def api_thumb_get(tid):
    p = thumb_for(tid)
    return send_file(p, max_age=0) if p else abort(404)


@bp.route("/api/templates/<int:tid>/thumbnail", methods=["POST"])
def api_thumb_put(tid):
    f = request.files.get("file")
    if not f or not f.filename:
        return err("Choose an image")
    ext = os.path.splitext(f.filename)[1].lower()
    if ext not in (".png", ".jpg", ".jpeg", ".gif", ".webp"):
        return err("Use a PNG, JPG, GIF or WEBP image")
    data = f.read()
    if len(data) > 5 * 1024 * 1024:
        return err("Image is larger than 5 MB")
    old = thumb_for(tid)
    if old:
        os.remove(old)
    os.makedirs(THUMBNAIL_DIR, exist_ok=True)
    path = inside(THUMBNAIL_DIR, f"{tid}{ext}")
    with open(path, "wb") as fh:
        fh.write(data)
    with DB.connect() as conn:
        conn.execute("UPDATE btw_templates SET thumbnail_path=?, updated_at=? WHERE id=?", (path, now_str(), tid))
        conn.commit()
    return jsonify({"success": True})
