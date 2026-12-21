"""
Batch add API: check the rows, then create them.
"""
from flask import Blueprint, jsonify, request

from routes.common import err
from services.batch import prepare_batch
from services.job_create import create_job
from safe import explain


bp = Blueprint("batch", __name__)


def _batch_rows(body):
    rows = (body.get("jobs") if isinstance(body, dict) else None) or []
    if not isinstance(rows, list) or not rows:
        raise ValueError("No rows to create")
    if len(rows) > 100:
        raise ValueError("Create at most 100 jobs at a time")
    return rows


@bp.route("/api/jobs/batch/check", methods=["POST"])
def api_batch_check():
    """What Create would do with each row, without taking anything."""
    try:
        rows = _batch_rows(request.get_json(silent=True))
    except ValueError as e:
        return err(explain(e))
    prep = prepare_batch(rows)
    for p in prep:
        p["filled"].pop("stock", None)
    return jsonify({"rows": [{k: v for k, v in p.items() if k != "job"} for p in prep],
                    "errors": sum(bool(p["errors"]) for p in prep),
                    "missing": sum(bool(p["missing"]) and not p["errors"] for p in prep)})


@bp.route("/api/jobs/batch", methods=["POST"])
def api_batch_create():
    try:
        rows = _batch_rows(request.get_json(silent=True))
    except ValueError as e:
        return err(explain(e))
    results = []
    for p in prepare_batch(rows):
        i, row = p["row"], p["job"]
        if p["errors"]:
            results.append({"row": i, "ok": False, "job_number": None, "job_id": None, "rolls": 0, "template": None,
                            "error": "; ".join(p["errors"]), "duplicate_of": None, "warnings": []})
            continue
        try:
            res, code = create_job(row)
        except Exception as e:
            res, code = {"error": explain(e)}, 500
        made = code == 201
        results.append({"row": i, "ok": made, "job_number": res.get("job_number"),
                        "job_id": (res.get("job") or {}).get("id") if made else None,
                        "rolls": res.get("rolls", 0) if made else 0,
                        "template": (p["template"] or {}).get("name") if made and (res.get("job") or {}).get("template_path") else None,
                        "data_sheet": p["data_sheet"] if made else None,
                        "filled": {k: v for k, v in p["filled"].items() if k != "stock"} if made else {},
                        "missing": p["missing"] if made else [],
                        "error": res.get("error"), "duplicate_of": res.get("duplicate_of"),
                        "warnings": res.get("warnings", [])})
    ok = sum(r["ok"] for r in results)
    return jsonify({"results": results, "created": ok, "failed": len(results) - ok})
