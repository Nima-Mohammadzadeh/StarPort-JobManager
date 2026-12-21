"""
The Proofs tab: the Proof Library running inside Job Manager (proof_engine.py), and each job's proof status.
"""
from html import escape
from urllib.parse import quote

from flask import Blueprint, Response, jsonify, redirect, request

from config import PROOF_HOLD_JOBS, PROOF_LIBRARY_URL
import db as DB
import proof_engine as PROOF_ENGINE
import proofs as PROOFS
from routes.common import err
from services.job_proof import proof_check, release_proof_holds
from services.jobs import load_job


bp = Blueprint("proof_library", __name__)


@bp.route("/api/proof-check")
def api_proof_check():
    """For the New job form: the proof status for this UPC / customer, and the status the job would start in."""
    a = request.args
    upc = (a.get("upc") or "").strip()
    if not upc:
        return jsonify({"state": "none"})
    c = proof_check(None, (a.get("ticket") or "").strip() or None, upc, a.get("customer"), a.get("label_size"), a.get("title"))
    c["starts"] = ("On Hold" if c["state"] in ("on_hold", "missing") else "Pending") if PROOF_HOLD_JOBS else "Pending"
    return jsonify(c)


@bp.route("/jobs/<int:job_id>/proof-library")
def open_in_proof_library(job_id):
    """The job's "Open proof in Proof Library" button: make sure the job is in the Proof Library's job list (jobs made
    before the link existed, or while Z:\\Proofs was offline), then open the Proof Library at that job."""
    if not PROOF_LIBRARY_URL and not PROOF_ENGINE.enabled():
        return err(PROOF_ENGINE.error() or "The Proofs tab is not running.", 404)
    with DB.connect() as conn:
        job = load_job(conn, job_id)
    if not job:
        return err("Job not found", 404)
    proof_id = None
    if job.get("upc"):
        try:
            hit = PROOFS.find(job["upc"], job["customer"])["proof"]
            proof_id = hit["id"] if hit else None
        except Exception:
            pass                                  # registry unreadable: link by UPC, the Proof Library still finds it
    PROOFS.link_job(job["job_number"], job.get("job_ticket"), proof_id, job.get("upc"), job["customer"], job.get("label_size"))
    base = PROOF_ENGINE.PREFIX if PROOF_ENGINE.enabled() else PROOF_LIBRARY_URL   # the built-in Proofs tab wins
    return redirect(f"{base}/?job={quote(job['job_number'])}")


@bp.route("/api/jobs/<int:job_id>/proof")
def api_job_proof(job_id):
    """The job's proof, live from the Proofs tab: approved / on_hold / missing / off (see proof_engine.job_status).
    A job held for its proof moves to Pending here as soon as the proof is approved ("released": true)."""
    with DB.connect() as conn:
        job = load_job(conn, job_id)
    if not job:
        return err("Job not found", 404)
    released = False
    if job["status"] == "On Hold":
        try:
            released = bool(release_proof_holds(job_id))
        except Exception:                                    # noqa: BLE001
            pass
    d = PROOF_ENGINE.job_status(job["job_number"], job.get("job_ticket"), job.get("upc"), job.get("customer"),
                                job.get("label_size"), job.get("title"))
    d["released"] = released
    if d.get("link"):
        d["link"] = f"/jobs/{job_id}/proof-library"     # adds the job to the job list first, then opens the Proofs tab at it
    return jsonify(d)


_PROOF_METHODS = ["GET", "POST", "PUT", "DELETE", "HEAD"]


@bp.route("/proofs")
def proofs_home():
    return redirect("/proofs/" + (("?" + request.query_string.decode()) if request.query_string else ""))


@bp.route("/proofs/", defaults={"sub": ""}, methods=_PROOF_METHODS)
@bp.route("/proofs/<path:sub>", methods=_PROOF_METHODS)
def proofs_forward(sub):
    if not PROOF_ENGINE.enabled():
        msg = escape(PROOF_ENGINE.error() or "The Proofs tab is not running.")
        return Response(f"<!doctype html><title>Proofs</title><body style='font-family:sans-serif;padding:2em'>"
                        f"<h2>Proofs are unavailable</h2><p>{msg}</p><p>Fix it on the Job Manager PC, then restart "
                        f"Job Manager.</p><p><a href='/'>Back to Job Manager</a></p>", 503, mimetype="text/html")
    try:
        status, headers, body = PROOF_ENGINE.forward(
            request.method, "/" + quote(sub, safe="/-_.~%"), request.query_string.decode("latin-1"),
            request.headers, request.get_data(cache=False), request.host_url.rstrip("/"))
    except Exception as e:                                   # noqa: BLE001
        print(f"[PROOFS] {request.method} /proofs/{sub} failed: {e!r}")
        return err("The Proofs tab did not answer. See the Job Manager window on the host.", 502)
    resp = Response(body, status=status)
    for k, v in headers:
        if k.lower() == "content-type":
            resp.headers["Content-Type"] = v
        else:
            resp.headers.add(k, v)
    return resp
