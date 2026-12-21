"""
Creating a job: a list of steps, each one undone in one place if a later step fails (job_build.py).
"""
import os
import shutil
from types import SimpleNamespace

from config import PROOF_AUTO_PRINT, Z_DRIVE_BASE
from generators import DATA_SHEETS, SEQ_SHEET_KEYS, db_file_split, generate_qc_sheet, production_qty, qc_file_name, sheet_customer, sheet_size_error, validate_upc
from checklist_generator import generate_checklist_html
from job_build import Build, Stop, refuse
import db as DB
import proofs as PROOFS
import ribbon as RIBBON
import rollprint as ROLLPRINT
import serial_registry as R
import serial_store as SS
import sheet_serials as SHEETS_SEQ
from services.common import parse_int, actor, clean_po, log_activity, now_str
from services.encoding import NUMBERS_RECORDED, write_data_files, reserve_numbers, plan_rolls
from services.job_proof import link_proof, proof_sets_status
from services.jobs import discard_job, insert_rolls, clean_material, clean_ribbon_name, find_duplicate, job_folder_parts, next_job_number
from services.template_library import copy_template
from safe import explain


def create_job(data: dict) -> tuple[dict, int]:
    """Returns (result, http_status). Used by single and batch creation.

    Job types
      standard  UPC + serials: encoding database, serial-tracked rolls, QC sheet.
      special   no UPC / not our normal process: folder, checklist, template, notes and
                (if quantity and labels per roll are given) rolls tracked by quantity.
                No UPC serials are given out. Optional data_sheet (see DATA_SHEETS in generators.py):
                "go2_rand" (customer GO2 only) random EPC sheet; "cdo_seq" (customer CDO only)
                sequential serial + 8-hex EPC sheet, numbers from sheet_serials.py.

    The work is a list of steps. Each step that takes something (job number, folder, numbers)
    tells the Build how to put it back, so a failure anywhere is undone in one place (job_build.py)."""
    build = Build()
    try:
        s = _read_new_job(data)                 # checks only; takes nothing
        _check_before_taking_anything(s)
        _reserve_job_number(build, s)
        _make_job_folder(build, s)              # BEFORE any serials are taken
        _take_new_job_numbers(build, s)
        s.rolls = plan_rolls(s.kind, s.upc, s.start_serial, s.total_qty, s.lpr)
        _write_new_job_files(build, s)
        _copy_job_template(build, s)
        _copy_proof(build, s)
        result = _save_new_job(build, s)
        _print_proof(s, result)
        link_proof(s, result)
        proof_sets_status(s, result)
        _print_roll_sheet(s, result)
        return result
    except Stop as stop:
        return stop.answer
    except Exception:
        build.rollback("job creation failed unexpectedly")
        raise


def _read_new_job(data) -> SimpleNamespace:
    """Read and check what was entered. Raises a refusal; nothing has been taken yet."""
    g = lambda k: (str(data.get(k) or "")).strip() or None
    s = SimpleNamespace(
        customer=g("customer"), title=g("title"), ticket=g("job_ticket"),
        upc=g("upc"), label_size=g("label_size"), inlay=g("inlay_type"),
        part=g("part_number"), po=g("po_number"), notes=g("notes"), due=g("due_date"),
        ribbon=(g("ribbon") or "")[:40] or None,
        material=clean_material(g("material")), ribbon_color=clean_ribbon_name(g("ribbon_color")))
    s.created_by = (g("created_by") or actor() or "")[:40] or None
    s.job_type = (g("job_type") or ("standard" if s.upc else "special")).lower()
    if s.job_type not in ("standard", "special"):
        raise refuse("Job type must be standard or special", 400)

    if not s.customer:
        raise refuse("Customer is required", 400)
    s.customer = sheet_customer(s.customer) or s.customer     # go2 / Go2 / cdo / Cdo are one customer each (folders, grouping)
    if not s.title:
        raise refuse("Item / title is required", 400)
    if s.job_type == "standard" and not s.upc:
        raise refuse("A standard job needs a UPC. Choose Special for jobs without one.", 400)
    s.data_sheet = g("data_sheet")
    if s.data_sheet:
        cfg = DATA_SHEETS.get(s.data_sheet)
        if not cfg:
            raise refuse("Unknown data sheet.", 400)
        if cfg.get("retired"):
            raise refuse(f"The {cfg['customer']} data sheet has been retired. Turn it back on in Tools > Customer data sheets.", 400)
        if s.job_type != "special" or s.customer != cfg["customer"]:
            raise refuse(f"The {cfg['customer']} data sheet is only for special (no UPC) jobs for customer {cfg['customer']}.", 400)
    if s.job_type == "special":
        s.upc = None                        # special jobs never take serials
    upc, data_sheet = s.upc, s.data_sheet
    try:
        s.quantity = parse_int(data.get("quantity"), "Quantity", required=(s.job_type == "standard" or bool(data_sheet)))
        s.lpr      = parse_int(data.get("lpr"), "Labels per roll")
        s.qty_db   = parse_int(data.get("qty_db"), "Qty per DB file") if (upc or data_sheet) else None
        s.start_override = parse_int(data.get("start_serial"), "Start serial") if upc else None
        s.offline_start  = parse_int(data.get("offline_start"), "Start serial") if (upc and data.get("offline_confirm")) else None
        s.overage  = float(data.get("overage_pct") or 0)
        if not 0 <= s.overage <= 100:
            raise ValueError("Overage must be between 0 and 100")
    except ValueError as e:
        raise refuse(explain(e), 400)
    if upc:
        v = validate_upc(upc)
        if not v["valid"]:
            raise refuse(v["error"], 400, corrected_upc=v.get("corrected_upc"))
    # How the serials are chosen. The form always says; callers that don't (batch, scripts) get the
    # old behaviour: automatic unless a start serial is given.
    serial_mode = (g("serial_mode") or "").lower() or None
    if serial_mode not in (None, "auto", "manual"):
        raise refuse("Serial mode must be auto or manual", 400)
    if upc and serial_mode == "manual" and not s.start_override:
        raise refuse("You chose to specify the start serial. Enter it, or choose Automatic.", 400)
    if upc and serial_mode == "auto" and s.start_override:
        raise refuse("Automatic serials were chosen, but a start serial was also given. Remove one.", 400)
    s.manual_start = bool(upc and s.start_override)

    s.total_qty = production_qty(s.quantity, s.overage) if s.quantity else None
    if data_sheet:
        too_big = sheet_size_error(s.total_qty, s.qty_db)
        if too_big:
            raise refuse(too_big, 400)
    s.template_id = data.get("template_id")
    s.kind = "standard" if upc else data_sheet          # what gets encoded: "standard", a data sheet, or None
    return s


def _check_before_taking_anything(s):
    """Pre-flight: if the shared job folders can't be reached, nothing is reserved,
    allocated or written. (A job without its folder and files helps no one.)"""
    if not os.path.isdir(Z_DRIVE_BASE):
        raise refuse(f"The job folders aren't reachable from the host PC ({Z_DRIVE_BASE}). "
                     "Nothing was created. Check that the drive or share is connected.", 503)
    if s.upc:
        nxt = SS.next_start(s.upc)
        if s.start_override:
            # A start the person typed may sit anywhere, as long as none of its range was used before.
            rc = SS.range_conflicts(s.upc, s.start_override, s.total_qty)
            if not rc["ok"]:
                raise refuse(str(R.SerialOverlap(rc["start"], rc["end"], rc["conflicts"])), 400,
                             conflicts=rc["conflicts"], next_start=nxt)
        if (s.start_override or s.offline_start or nxt) + s.total_qty - 1 > SS.MAX_SERIAL:
            raise refuse("That range runs past the largest serial an EPC can hold.", 400)


def _reserve_job_number(build, s):
    """Reserve the job number (short lock). Undo: drop the row and give the number back."""
    with DB.connect() as conn:
        try:
            conn.execute("BEGIN IMMEDIATE")
            # No duplicate jobs. Checked inside the same lock that reserves the job number, so
            # two people entering the same ticket at the same moment can't both get through.
            dup = find_duplicate(conn, s.ticket, s.customer, s.title, s.upc, s.quantity)
            if dup:
                conn.rollback()
                raise Stop(dup, 409)
            job_number = next_job_number(conn)
            ts = now_str()
            # The ticket, UPC and quantity go in with the reservation so a second request that
            # arrives while this one is still being built can see it and be refused.
            cur = conn.execute(
                "INSERT INTO jobs (job_number, job_ticket, title, customer, upc, quantity, status, created_at, updated_at,"
                " data_sheet) VALUES (?, ?, ?, ?, ?, ?, 'Pending', ?, ?, ?)",
                (job_number, s.ticket, s.title, s.customer, s.upc, s.quantity, ts, ts, s.data_sheet))
            job_id = cur.lastrowid
            conn.commit()
        except Stop:
            raise
        except Exception as e:
            conn.rollback()
            raise refuse(f"Could not reserve a job number: {explain(e)}", 500)
    s.job_number, s.job_id = job_number, job_id
    # Undo drops the row. The number itself is given back only if no serial or sheet number was
    # recorded under it: those records name the job number, so reusing it would make two jobs share one.
    build.took("job number", undo=lambda why: discard_job(job_id, give_back=not build.has(NUMBERS_RECORDED)))


def _make_job_folder(build, s):
    """<customer>\\<label size>\\<date> - <ticket>\\{Data,Print,Proof}. Undo: remove it, if this job made it."""
    job_dir = os.path.join(Z_DRIVE_BASE, *job_folder_parts(s.customer, s.label_size, s.po, s.ticket, s.job_number))
    try:
        if os.path.isdir(job_dir) and os.listdir(job_dir):
            job_dir = f"{job_dir} - {s.job_number}"       # never mix two jobs in one folder
    except OSError:
        pass
    s.job_dir = job_dir
    if not os.path.exists(job_dir):
        build.took("folder", undo=lambda why: shutil.rmtree(job_dir, ignore_errors=True))
    try:
        for sub in ("", "Data", "Print", "Proof"):
            os.makedirs(os.path.join(job_dir, sub), exist_ok=True)
    except Exception as e:
        raise build.stop(f"The job folder couldn't be created, so nothing was created: {explain(e)}", 500)


def _take_new_job_numbers(build, s):
    s.alloc = s.seq_alloc = None
    base = f"+{s.overage:g}%" if s.overage > 0 else "base"
    if s.kind == "standard":
        note = base + (f"; start serial specified by {s.created_by or 'operator'}" if s.manual_start else "")
        try:
            s.alloc = reserve_numbers(build, "standard", s.upc, s.job_number, s.total_qty, note, s.created_by,
                                       min_start=None if s.manual_start else s.start_override,
                                       exact_start=s.start_override if s.manual_start else None,
                                       offline_start=s.offline_start)
        except SS.SerialsOffline as e:
            raise build.stop(f"{explain(e)} Nothing was created.", 423, serial_offline=True, **e.info)
        except ValueError as e:
            raise build.stop(explain(e), 400)
        except Exception as e:
            raise build.stop(f"Serial allocation failed, job not created: {explain(e)}", 500)
        if s.alloc["offline"]:
            build.warn("Created while the serial registry was offline. The range is saved in the app "
                       "database and will be written to the registry when it is back.")
        if not s.alloc["journaled"] and SS.journal_path():
            build.warn("The serial journal (backup folder) couldn't be written. The range is still "
                       "saved in the registry and the app database.")
    elif s.kind in SEQ_SHEET_KEYS:
        try:
            s.seq_alloc = reserve_numbers(build, s.kind, None, s.job_number, s.total_qty, base, s.created_by)
        except SHEETS_SEQ.SheetSerialError as e:
            raise build.stop(f"{explain(e)} Nothing was created.", 400)
        except Exception as e:
            raise build.stop(f"{DATA_SHEETS[s.kind]['customer']} serial allocation failed, job not created: {explain(e)}", 500)
    s.start_serial = s.alloc["start"] if s.alloc else (s.seq_alloc["start"] if s.seq_alloc else None)


def _write_new_job_files(build, s):
    """Data files, checklist and QC sheet. A data sheet that can't be written abandons the job;
    the rest are reported as warnings."""
    job = {"job_number": s.job_number, "customer": s.customer, "title": s.title,
           "job_ticket": s.ticket, "po_number": s.po, "po_clean": clean_po(s.po),
           "part_number": s.part, "inlay_type": s.inlay, "ribbon": s.ribbon, "label_size": s.label_size,
           "due_date": s.due, "upc": s.upc, "quantity": s.quantity, "lpr": s.lpr,
           "qty_db": s.qty_db, "start_serial": s.start_serial, "overage_pct": s.overage,
           "material": s.material, "ribbon_color": s.ribbon_color}
    if s.kind == "standard":
        try:
            write_data_files("standard", s.job_dir, s.upc, None, s.start_serial, s.total_qty, s.qty_db)
        except Exception as e:
            build.warn(f"Encoding database not written: {explain(e)}")
    elif s.kind:
        try:
            write_data_files(s.kind, s.job_dir, None, s.ticket or s.job_number, s.start_serial, s.total_qty, s.qty_db)
        except Exception as e:
            # Nothing is half-written (the generator removes its own files). Any sequential
            # numbers already taken stay used (marked VOID), so they can never repeat.
            raise build.stop(f"The {DATA_SHEETS[s.kind]['customer']} data sheet could not be written, "
                             f"so nothing was created: {explain(e)}", 500, because=f"sheet not written for {s.job_number}")
    r = generate_checklist_html(s.job_dir, job)
    if not r.get("success"):
        build.warn(f"Checklist not written: {r.get('error')}")
    if s.rolls:
        r = generate_qc_sheet(s.job_dir, job, s.rolls)
        if not r.get("success"):
            build.warn(f"QC sheet not written: {r.get('error')}")


def _copy_job_template(build, s):
    s.template_path = None
    if s.template_id:
        res = copy_template(int(s.template_id), s.job_dir, s.job_number)
        if res.get("error"):
            build.warn(f"Template not copied: {res['error']}")
        s.template_path = res.get("dest_path")


def _copy_proof(build, s):
    """Standard (UPC) jobs: copy the customer's approved proof from the proof library into the job's Proof folder.
    Never stops the job: anything wrong becomes a warning. Printing waits until the job is saved."""
    s.proof = None
    if s.kind == "standard" and s.upc:
        s.proof = PROOFS.attach(s.upc, s.customer, s.job_dir, print_it=False)
        for w in s.proof["warnings"]:
            build.warn(w)
        if s.proof["found"]:
            clash = RIBBON.proof_mismatch(s.proof.get("color"), s.ribbon_color)
            if clash:
                build.warn(f"Ribbon: {clash}")


def _print_proof(s, result):
    """After the job is saved (201): print the copied proof on this PC's default printer."""
    body, code = result
    p = getattr(s, "proof", None)
    if code != 201 or not (p and p["found"]):
        return                                  # no proof: the answer is exactly what it was before proofs existed
    body["proof"] = {"proof_id": p["proof_id"], "file": p["file"], "printed": False}
    if not p["file"] or not PROOF_AUTO_PRINT:
        return
    err = PROOFS.print_pdf(p["file"])
    if err:
        body["warnings"].append(err)
    else:
        body["proof"]["printed"] = True
    try:
        with DB.connect() as conn:
            log_activity(conn, "proof", s.job_id, f"Proof {p['proof_id']} copied to the job"
                         + (" and sent to the printer" if body["proof"]["printed"] else ""), s.created_by)
            conn.commit()
    except Exception:
        pass


def _print_roll_sheet(s, result):
    """Host PC prints the new job's roll tracking sheet (queued; the job never waits for the printer)."""
    body, code = result
    if code != 201 or not s.rolls or not ROLLPRINT.host_prints():
        return
    html = os.path.join(s.job_dir, qc_file_name({**body["job"], "po_clean": clean_po(body["job"].get("po_number"))}))
    if not os.path.isfile(html):
        body["warnings"].append("The roll sheet file is missing, so it was not printed.")
        return
    job_id, who, label = s.job_id, s.created_by, s.ticket or s.job_number

    def note(message, failed):
        try:
            with DB.connect() as conn:
                log_activity(conn, "print_failed" if failed else "print", job_id, message, who)
                conn.commit()
        except Exception:
            pass
    ROLLPRINT.submit(html, s.job_dir, label, note)
    body["roll_sheet_printing"] = "host"


def _save_new_job(build, s):
    # From here nothing is undone: the folder and files exist and any numbers are recorded under
    # this job number, so the reserved row has to stay even if filling it in fails.
    build.keep()
    with DB.connect() as conn:
        try:
            conn.execute("""UPDATE jobs SET job_ticket=?, po_number=?, part_number=?, due_date=?,
                notes=?, upc=?, quantity=?, lpr=?, qty_db=?, start_serial=?, overage_pct=?,
                label_size=?, inlay_type=?, ribbon=?, folder_path=?, template_path=?, job_type=?, created_by=?,
                material=?, ribbon_color=?, updated_at=? WHERE id=?""",
                (s.ticket, s.po, s.part, s.due, s.notes, s.upc, s.quantity, s.lpr, s.qty_db, s.start_serial, s.overage,
                 s.label_size, s.inlay, s.ribbon, s.job_dir, s.template_path, s.job_type, s.created_by,
                 s.material, s.ribbon_color, now_str(), s.job_id))
            insert_rolls(conn, s.job_id, s.rolls)
            log_activity(conn, "created", s.job_id,
                         f"Created {s.job_number} for {s.customer}"
                         + (f", ticket {s.ticket}" if s.ticket else "")
                         + (f" (special, {DATA_SHEETS[s.data_sheet]['customer']} data sheet)" if s.data_sheet
                            else " (special, no serials)" if s.job_type == "special" else "")
                         + (f" — {s.total_qty:,} labels in {len(s.rolls)} rolls" if s.rolls else "")
                         + (f"; serials {s.alloc['start']:,}–{s.alloc['end']:,} ({'specified by user' if s.manual_start else 'automatic'})"
                            if s.alloc else ""), s.created_by)
            conn.commit()
            saved = RIBBON.with_ribbon(dict(conn.execute("SELECT * FROM jobs WHERE id=?", (s.job_id,)).fetchone()))
        except Exception as e:
            conn.rollback()
            raise refuse(f"Files were created but the job record could not be saved: {explain(e)}. "
                         f"Serials {s.start_serial} onward are recorded under {s.job_number}.", 500)

    return {"success": True, "job": saved, "job_number": s.job_number,
            "folder_path": s.job_dir, "serial_alloc": s.alloc or s.seq_alloc,
            "db_split": db_file_split(s.total_qty, s.qty_db) if s.upc else [],
            "rolls": len(s.rolls), "warnings": build.warnings}, 201
