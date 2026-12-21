"""
Templates API: matching, browsing and changing the Master Templates files.
"""
import io
import os
import re
import shutil
import zipfile
from datetime import datetime

from flask import Blueprint, abort, jsonify, request, send_file

import db as DB
from routes.common import err, json_body
from services.common import now_str
from services.template_library import TPL_OTHER, TPL_RESERVED, clean_template_folder, clean_template_name, customer_key, path_inside, same_path, tpl_customer, tpl_family, tpl_get, tpl_log, tpl_newer_map, tpl_public, tpl_register, tpl_rel_dir, tpl_restat, tpl_root, tpl_save_upload, tpl_stat_update, tpl_used_counts, tpl_versions, unique_path, sync_templates
from services.template_pictures import PIC_EXTS, PIC_MAX, auto_preview, folder_pic, pic_index, thumb_for, thumb_ids, thumb_save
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
    customer = a.get("customer")
    sort = a.get("sort") if a.get("sort") in ("name", "modified", "size", "used") else "name"
    desc = a.get("dir") == "desc"
    sql, params = "SELECT * FROM btw_templates WHERE active=1", []
    for w in re.split(r"[\s\-_]+", q):
        if w:
            sql += " AND (name || ' ' || file_path) LIKE ?"; params.append(f"%{w}%")
    root = tpl_root()
    with DB.connect() as conn:
        rows = [dict(r) for r in conn.execute(sql, params)]
        every = [dict(r) for r in conn.execute("SELECT id, name, file_path, file_mtime FROM btw_templates WHERE active=1")]
        total = len(every)
        used = tpl_used_counts(conn)
    thumbs = thumb_ids()
    newer = tpl_newer_map(every, root)
    pics = pic_index()
    items = [tpl_public(r, root, thumbs, used, pics) for r in rows]
    if customer is not None and customer != "":
        ck = customer_key(customer)
        items = [t for t in items if customer_key(t["customer"]) == ck]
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
    with DB.connect() as conn:
        for t in items:
            tpl_restat(conn, t)
            t["newer"] = newer.get(t["id"])
        conn.commit()
    return jsonify({"templates": items, "total": total, "matched": matched, "page": page, "pages": pages, "per": per})


@bp.route("/api/templates/customers")
def api_template_customers():
    """The customer list for the Templates page: name, how many templates, newest file date,
    and how many of them have a newer version under the same customer."""
    root = tpl_root()
    with DB.connect() as conn:
        rows = [dict(r) for r in conn.execute("SELECT id, name, file_path, file_mtime FROM btw_templates WHERE active=1")]
    newer = tpl_newer_map(rows, root)
    by, names = {}, {}
    for r in rows:
        c = tpl_customer(r["name"], tpl_rel_dir(root, r["file_path"]))
        k = customer_key(c)
        names.setdefault(k, {}).setdefault(c, 0)
        names[k][c] += 1
        b = by.setdefault(k, {"count": 0, "latest": "", "older": 0, "folders": {}})
        b["count"] += 1
        f = tpl_rel_dir(root, r["file_path"])
        b["folders"][f] = b["folders"].get(f, 0) + 1
        b["latest"] = max(b["latest"], r.get("file_mtime") or "")
        b["older"] += r["id"] in newer
    out = [{"name": max(names[k].items(), key=lambda kv: (kv[1], kv[0]))[0], "count": b["count"],
            "latest": b["latest"] or None, "older": b["older"],
            "folder": max(b["folders"].items(), key=lambda kv: (kv[1], kv[0] == ""))[0]}   # where "Add template" saves
           for k, b in by.items()]
    out.sort(key=lambda c: (c["name"] == TPL_OTHER, c["name"].casefold()))
    return jsonify({"root": root, "root_ok": os.path.isdir(root), "total": len(rows), "customers": out})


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
    pics = pic_index()
    if not thumb_for(tid) and not folder_pic(row, pics):
        auto_preview(tid, row["file_path"])                 # look inside the .btw once, then cached
    t = tpl_public(row, root, thumb_ids(), used, pics)
    with DB.connect() as conn:
        tpl_restat(conn, t)
        every = [dict(r) for r in conn.execute("SELECT id, name, file_path, file_mtime FROM btw_templates WHERE active=1")]
        conn.commit()
    for r in every:                                          # compare with the fresh date of this one
        if r["id"] == tid:
            r["file_mtime"] = t["modified"]
    t["newer"] = tpl_newer_map(every, root).get(tid)
    fam = tpl_family(t["name"], t["folder"])
    t["family"] = sorted(({"id": r["id"], "name": r["name"], "modified": r.get("file_mtime"),
                           "folder": tpl_rel_dir(root, r["file_path"])}
                          for r in every if r["id"] != tid and fam and tpl_family(r["name"], tpl_rel_dir(root, r["file_path"])) == fam),
                         key=lambda r: r["modified"] or "", reverse=True)
    up = thumb_for(tid) or folder_pic(row, pics)
    t["picture_file"] = os.path.basename(up) if up and t["preview"] == "folder" else None
    t["preview_date"] = (datetime.fromtimestamp(os.path.getmtime(up)).strftime("%Y-%m-%d %H:%M")
                         if up and os.path.exists(up) else None)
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
    pic_index(force=True)
    r = sync_templates()
    return jsonify(r) if r["success"] else err(r["error"])


@bp.route("/api/templates/<int:tid>/thumbnail")
def api_thumb_get(tid):
    p = thumb_for(tid)
    row = None if p else tpl_get(tid)
    if not p and row:
        p = folder_pic(row)
    if not p and row and request.args.get("auto") != "0":
        p = auto_preview(tid, row["file_path"])
    return send_file(p, max_age=0) if p else abort(404)


@bp.route("/api/templates/<int:tid>/thumbnail", methods=["POST"])
def api_thumb_put(tid):
    f = request.files.get("file")
    if not f or not f.filename:
        return err("Choose an image")
    ext = os.path.splitext(f.filename)[1].lower()
    if ext not in PIC_EXTS:
        return err("Use a PNG, JPG, GIF, WEBP or BMP image")
    data = f.read()
    if len(data) > PIC_MAX:
        return err("Image is larger than 5 MB")
    with DB.connect() as conn:
        thumb_save(conn, tid, data, ext)
        conn.commit()
    return jsonify({"success": True})


@bp.route("/api/templates/thumbnails/import", methods=["POST"])
def api_thumb_import():
    """Preview pictures for many templates at once, from a zip. A picture belongs to the template
    whose file name is the same once the extension is dropped ("Acme - 0123.png" -> "Acme - 0123.btw"),
    ignoring upper/lower case and any folders inside the zip. With apply=0 nothing is written: it
    only reports what would match. Templates that already have a picture are skipped unless
    replace=1."""
    f = request.files.get("file")
    if not f or not f.filename:
        return err("Choose a .zip file")
    apply_ = request.form.get("apply") == "1"
    replace = request.form.get("replace") == "1"
    try:
        z = zipfile.ZipFile(f.stream if hasattr(f.stream, "seek") else io.BytesIO(f.read()))
    except (zipfile.BadZipFile, OSError):
        return err("That isn't a zip file")
    with DB.connect() as conn:
        rows = [dict(r) for r in conn.execute("SELECT id, name, file_path FROM btw_templates WHERE active=1")]
    by_name = {}
    for r in rows:
        stem = os.path.splitext(os.path.basename(r["file_path"]))[0]
        by_name.setdefault(stem.casefold(), []).append(r)
        if r["name"].casefold() != stem.casefold():
            by_name.setdefault(r["name"].casefold(), []).append(r)
    thumbs = thumb_ids()
    matched, unmatched, skipped, bad, seen = [], [], [], [], set()
    for info in z.infolist():
        if info.is_dir():
            continue
        base = re.split(r"[\\/]", info.filename)[-1]
        if not base or base.startswith(".") or info.filename.startswith("__MACOSX/"):
            continue
        stem, ext = os.path.splitext(base)
        ext = ext.lower()
        if ext not in PIC_EXTS:
            if base.lower() not in ("thumbs.db", "desktop.ini"):
                bad.append({"file": info.filename, "why": "not a picture"})
            continue
        stem = re.sub(r"\.btw$", "", stem.strip(), flags=re.I)        # "Acme - 0123.btw.png" works too
        hits = by_name.get(stem.casefold(), [])
        if not hits:
            unmatched.append(info.filename)
            continue
        if info.file_size > PIC_MAX:
            bad.append({"file": info.filename, "why": "larger than 5 MB"})
            continue
        for r in hits:
            if r["id"] in seen:
                continue
            seen.add(r["id"])
            has = thumbs.get(str(r["id"])) == "uploaded"
            item = {"file": info.filename, "id": r["id"], "template": r["name"], "had_picture": has}
            if has and not replace:
                skipped.append(item)
                continue
            matched.append(item)
            if apply_:
                with DB.connect() as conn:
                    thumb_save(conn, r["id"], z.read(info), ext)
                    conn.commit()
    if apply_ and matched:
        with DB.connect() as conn:
            tpl_log(conn, f"Preview pictures imported from {f.filename}: {len(matched)} templates")
            conn.commit()
    without = sum(1 for r in rows if thumbs.get(str(r["id"])) != "uploaded" and r["id"] not in {m["id"] for m in matched})
    return jsonify({"success": True, "applied": apply_, "matched": matched, "skipped": skipped,
                    "unmatched": sorted(unmatched, key=str.lower), "bad": bad,
                    "templates": len(rows), "no_uploaded_picture": without})


@bp.route("/api/templates/<int:tid>/thumbnail", methods=["DELETE"])
def api_thumb_delete(tid):
    """Drop an uploaded preview, so the picture saved inside the .btw is shown again."""
    old = thumb_for(tid)
    if old:
        try:
            os.remove(old)
        except OSError:
            return err("The preview picture couldn't be removed. Try again.")
    with DB.connect() as conn:
        conn.execute("UPDATE btw_templates SET thumbnail_path=NULL, updated_at=? WHERE id=?", (now_str(), tid))
        conn.commit()
    return jsonify({"success": True})
