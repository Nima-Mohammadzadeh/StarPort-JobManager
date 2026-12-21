# Proofs Library (Stage 1) Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** a Proofs screen under Jobs where the team finds, previews, adds, versions and approves proofs, starting
from a one-time import of the Excel registry.

**Architecture:** a new module, `proof_library.py`, owns three new tables (`proofs`, `proof_versions`,
`proof_log`) and all the rules: versions, states, filing PDFs, import and export. `app.py` adds thin routes under
`/api/proofs`. `templates/index.html` gets a Proofs view (a paged list like Archive) and a proof pane. The job
lookup in `proofs.py` is not touched in this stage.

**Scope of this stage:** a proof is added by uploading a PDF, and a new version the same way. The spec's **New
proof** and **Revise** buttons open the builder, which is stage 2; here they are **Add proof** and **Add
version**. Drafts can't be made yet, but the list and pane already show them correctly.

**Tech Stack:** Python 3 and Flask, SQLite with versioned migrations (`migrations.py`), `openpyxl`, vanilla JS in
`templates/index.html`, pytest, and `node --test` for page logic.

**Spec:** `docs/superpowers/specs/2026-12-21-proofs-design.md` (sections "What a proof is" and "Stage 1").

## Global Constraints

- **No new Python packages.**
- **Database changes:** one new step `(6, ...)` appended to `MIGRATIONS`. Never edit a shipped step.
- **States** are stored as `draft`, `awaiting`, `approved`, `superseded` and shown as Draft, Awaiting approval,
  Approved, Superseded.
- **Kinds** are stored as `upc`, `item`, `review` and map to the workbook's `UPC`, `Non-UPC`, `Review`.
- **PF numbers:** imported versions keep theirs. A new one is `"PF-" + secrets.token_hex(8).upper()`, unique in
  `proof_versions.pf_number`.
- **Filing a PDF:** `<folder>/<name> - <PF number> - <YYYY-MM-DD>.pdf`, where `<name>` is
  `generators.safe_folder_name(customer)`. `<folder>` is the folder holding the newest live (not superseded) PDF
  of that customer (ignoring case) when that folder exists on disk, else `<PROOF_ROOT>/<name>`.
- **Superseded files:** only a PDF Job Manager filed (`source != 'registry'`) moves, to
  `<PROOF_ROOT>/_Superseded_Proofs/<PF number>/`. If the move fails, the file stays and a `file` log line says why.
- **Never write to the registry workbook. Never move, rename or delete a PDF whose version has
  `source = 'registry'`.**
- **Only paths saved in `proof_versions.pdf_path` are ever served.** Routes take a version id, never a path.
- **`Z:` may be unreachable.** Every failure is a plain message. Nothing here runs when a job is made.
- **Time and people:** timestamps are `%Y-%m-%d %H:%M:%S` local time. Library functions take `now` (a `datetime`)
  and `who` as arguments; routes pass `datetime.now()` and `actor()`.
- **Every change writes a `proof_log` line.** Other PCs refresh off that table through `/api/stamp`.
- **Changelog:** one line under `## [Unreleased]` → `### Added`. No version bump.
- **Commits:** subject `Area: imperative summary`, 60 characters or fewer. Work on branch
  `claude/nifty-tesla-aulnfd`.

## Review Focus

- **The registry workbook is missing, unreachable or not a workbook** at import: a plain message naming the path,
  and nothing imported. Task 4 has `test_import_missing_or_bad_workbook`.
- **A registry row with odd cells** (width as text, a date cell, a blank customer, a PF number repeated in the
  sheet): the import finishes and lists the row under problems. Task 4 has `test_import_odd_rows`.
- **A proof's PDF can't be read** when someone opens it (drive offline, file moved): the pane says so and shows the
  path; the PDF route answers 404 with that message. Task 5 has `test_pdf_missing_file`.
- **Acting on a version that is no longer current** (approve a superseded version, or approve the same version from
  two PCs): 409 with a plain message and no second supersede. Task 3 has `test_approve_stale_version`.
- **An upload that isn't a PDF, or a customer name Windows can't use as a folder** (`AB&R`, `A/B Co.`): the first is
  refused, the second is filed under a safe folder name. Task 2 has `test_upload_rejects_non_pdf` and
  `test_folder_name_is_safe`.

---

### Task 1: Tables, proofs folder setting

**Files:**
- Modify: `migrations.py`: add `_v6_proofs`, append `(6, "proofs library: proofs, versions, log", _v6_proofs)`.
- Modify: `config.py`: add `PROOF_ROOT`.
- Modify: `tests/conftest.py`: add `"proof_library"` to `APP_MODULES`, after `"attention"`.
- Modify: `tests/test_attention.py:10`: change `== jm.migrations.LATEST == 5` to `== jm.migrations.LATEST >= 5`.
- Create: `proof_library.py` with only the module docstring and `from config import PROOF_ROOT, PROOF_REGISTRY`.
- Test: `tests/test_proof_library.py` (new).

**Interfaces:**
- Produces: `config.PROOF_ROOT`: `[proofs] folder` from `config.ini` if set, else the folder two levels above
  `PROOF_REGISTRY` (`Z:\Proofs`).
- Produces these tables:

```sql
proofs(id INTEGER PRIMARY KEY AUTOINCREMENT, customer TEXT NOT NULL, kind TEXT NOT NULL, item TEXT NOT NULL,
       description TEXT, client_item_code TEXT, label_size TEXT, width REAL, height REAL, inlay TEXT,
       created_at TEXT NOT NULL, updated_at TEXT NOT NULL)
proof_versions(id INTEGER PRIMARY KEY AUTOINCREMENT, proof_id INTEGER NOT NULL REFERENCES proofs(id) ON DELETE CASCADE,
       n INTEGER NOT NULL, pf_number TEXT NOT NULL UNIQUE, state TEXT NOT NULL, source TEXT NOT NULL,
       pdf_path TEXT, sha256 TEXT, spec TEXT, proof_date TEXT, notes TEXT,
       approved_by TEXT, approved_on TEXT, approval_ref TEXT,
       made_by TEXT, created_at TEXT NOT NULL, superseded_at TEXT, UNIQUE(proof_id, n))
proof_log(id INTEGER PRIMARY KEY AUTOINCREMENT, ts TEXT NOT NULL, proof_id INTEGER, version_id INTEGER,
       kind TEXT NOT NULL, actor TEXT, detail TEXT)
```
  `source` is `registry`, `upload` or `builder`. `spec` stays NULL until stage 2. Index `proofs(customer)` and
  `proof_versions(proof_id)`.

- [ ] **Step 1: Write the failing test**

```python
"""Proofs library (proof_library.py)."""


def test_migration_adds_proof_tables(jm):
    conn = jm.app.get_db()
    cols = lambda t: [r[1] for r in conn.execute(f"PRAGMA table_info({t})")]
    assert cols("proofs") == ["id", "customer", "kind", "item", "description", "client_item_code", "label_size",
                              "width", "height", "inlay", "created_at", "updated_at"]
    assert cols("proof_versions") == ["id", "proof_id", "n", "pf_number", "state", "source", "pdf_path", "sha256",
                                      "spec", "proof_date", "notes", "approved_by", "approved_on", "approval_ref",
                                      "made_by", "created_at", "superseded_at"]
    assert cols("proof_log") == ["id", "ts", "proof_id", "version_id", "kind", "actor", "detail"]
    assert conn.execute("PRAGMA user_version").fetchone()[0] == jm.migrations.LATEST == 6


def test_proof_root_defaults_beside_the_registry(jm):
    import os
    assert jm.config.PROOF_ROOT == os.path.dirname(os.path.dirname(jm.config.PROOF_REGISTRY))
```

- [ ] **Step 2: Run it.** `python3 -m pytest tests/test_proof_library.py -q` → Expected: 2 failed (`no such table`,
  `no attribute PROOF_ROOT`).
- [ ] **Step 3: Implement** `_v6_proofs(conn)` with `CREATE TABLE IF NOT EXISTS` for the three tables and the two
  indexes, the `MIGRATIONS` entry, `PROOF_ROOT` in `config.py`, the conftest and test_attention edits, and the
  empty `proof_library.py`.
- [ ] **Step 4: Run it.** Same command → Expected: 2 passed. Then `python3 -m pytest tests/test_migrations.py
  tests/test_attention.py -q` → Expected: all passed.
- [ ] **Step 5: Commit.** `git commit -m "Proofs: add tables and proofs folder setting"`

---

### Task 2: Add proofs and versions, search, log

**Files:**
- Modify: `proof_library.py`
- Test: `tests/test_proof_library.py`

**Interfaces:**
- Consumes: the Task 1 tables and `PROOF_ROOT`.
- Produces, all in `proof_library.py` (the caller commits):

```python
class ProofError(Exception):            # .code is 400, 404 or 409; str(e) is the message for the person
STATE_LABEL = {"draft": "Draft", "awaiting": "Awaiting approval", "approved": "Approved", "superseded": "Superseded"}
FIELDS = ("customer", "kind", "item", "description", "client_item_code", "label_size", "width", "height", "inlay")

def log(conn, kind, now, proof_id=None, version_id=None, who=None, detail="") -> None
def new_pf_number(conn) -> str
def add_proof(conn, fields: dict, pdf: bytes, who, now, note="") -> dict      # {"proof_id", "version_id", "pf_number"}
def add_version(conn, proof_id: int, pdf: bytes, who, now, note="") -> dict   # same keys
def update_proof(conn, proof_id: int, fields: dict, who, now) -> None
def get(conn, proof_id: int) -> dict | None    # {"proof": {...}, "versions": [newest first], "log": [newest first]}
def search(conn, q="", state="", customer="", label_size="", kind="", sort="customer", desc=False,
           page=1, per=50) -> dict             # {"proofs", "total", "page", "pages", "per", "customers", "sizes"}
def open_count(conn) -> int                    # proofs with a draft or awaiting version
```
- Rules these functions pin:
  - `add_proof` needs `customer` and `item`. `kind` defaults to `upc` when `item` is 12 or 13 digits, else `item`.
    The same customer and item (ignoring case) again raises `ProofError(409)`:
    "This customer already has a proof for that item. Add a version to it instead."
  - `pdf` must start with `b"%PDF"`, else `ProofError(400)`: "That file is not a PDF."
  - The file is written per Global Constraints, with `sha256` saved. The new version is `awaiting`, `source`
    `upload`, `n` one more than the proof's highest, `proof_date` today.
  - `add_version` supersedes every older version of that proof that is `draft` or `awaiting` (sets `superseded_at`,
    moves the file per Global Constraints). An `approved` version is left alone.
  - Each proof row from `get` and `search` carries: `approved_n`, `approved_version_id`, `pending_n`,
    `pending_state` (the newest `draft` or `awaiting` version above the approved one, else NULL), `current_pf`,
    `versions` (count). Each version from `get` carries `file_ok` (`os.path.isfile(pdf_path)`).
  - `search`: every word of `q` must match one of customer, item, description, client item code or any of the
    proof's PF numbers (`LIKE`, with `%` and `_` in the word escaped). `state` is `draft`, `awaiting` or `approved`
    and matches a proof that has a live version in that state. `customer` and `label_size` match exactly, ignoring case. `sort` is
    one of `customer`, `item`, `size`, `updated`; ties break on `customer, item`, both ignoring case. `per` is clamped to 10..200.
  - Log kinds written here: `created`, `version`, `superseded`, `edited`, `file`.

- [ ] **Step 1: Write the failing tests**

```python
import os
from datetime import datetime

import pytest

NOW = datetime(2026, 12, 21, 9, 0)
PDF = b"%PDF-1.4 demo proof"


@pytest.fixture
def lib(jm, tmp_path, monkeypatch):
    import proof_library as L
    monkeypatch.setattr(L, "PROOF_ROOT", str(tmp_path / "Proofs"))
    L.conn = jm.app.get_db()
    yield L
    L.conn.close()


def _add(L, customer="Central", item="719195001340", pdf=PDF, **f):
    r = L.add_proof(L.conn, {"customer": customer, "item": item, **f}, pdf, "Dana", NOW)
    L.conn.commit()
    return r


def test_add_proof_files_the_pdf_and_logs(lib):
    r = _add(lib, description="3D PRO FINCH", label_size="1.764 x 0.718", inlay="EOS-241")
    d = lib.get(lib.conn, r["proof_id"])
    v = d["versions"][0]
    assert d["proof"]["kind"] == "upc" and d["proof"]["pending_state"] == "awaiting" and d["proof"]["approved_n"] is None
    assert (v["n"], v["state"], v["source"], v["made_by"]) == (1, "awaiting", "upload", "Dana")
    assert r["pf_number"].startswith("PF-") and len(r["pf_number"]) == 19
    assert v["pdf_path"] == os.path.join(lib.PROOF_ROOT, "Central", f"Central - {r['pf_number']} - 2026-12-21.pdf")
    assert open(v["pdf_path"], "rb").read() == PDF and v["file_ok"] and len(v["sha256"]) == 64
    assert [l["kind"] for l in d["log"]] == ["created"]


def test_item_name_makes_a_non_upc_proof(lib):
    r = _add(lib, customer="AB&R", item="Stock 3x1")
    assert lib.get(lib.conn, r["proof_id"])["proof"]["kind"] == "item"


def test_same_customer_and_item_twice_is_refused(lib):
    _add(lib)
    with pytest.raises(lib.ProofError) as e:
        _add(lib, customer="central")
    assert e.value.code == 409


def test_upload_rejects_non_pdf(lib):
    with pytest.raises(lib.ProofError) as e:
        _add(lib, pdf=b"PK\x03\x04 a spreadsheet")
    assert e.value.code == 400 and "not a PDF" in str(e.value)
    assert lib.search(lib.conn)["total"] == 0


def test_folder_name_is_safe(lib):
    r = _add(lib, customer='A/B: Co.', item="Tray tag")
    p = lib.get(lib.conn, r["proof_id"])["versions"][0]["pdf_path"]
    assert os.path.dirname(p) == os.path.join(lib.PROOF_ROOT, "A-B- Co") and os.path.isfile(p)
    assert os.path.basename(p) == f"A-B- Co - {r['pf_number']} - 2026-12-21.pdf"


def test_new_version_supersedes_an_unapproved_one_and_moves_its_file(lib):
    r1 = _add(lib)
    old = lib.get(lib.conn, r1["proof_id"])["versions"][0]["pdf_path"]
    r2 = lib.add_version(lib.conn, r1["proof_id"], PDF + b" v2", "Sam", NOW, note="logo moved"); lib.conn.commit()
    vs = lib.get(lib.conn, r1["proof_id"])["versions"]
    assert [(v["n"], v["state"]) for v in vs] == [(2, "awaiting"), (1, "superseded")]
    assert not os.path.exists(old)
    assert vs[1]["pdf_path"] == os.path.join(lib.PROOF_ROOT, "_Superseded_Proofs", r1["pf_number"], os.path.basename(old))
    assert vs[1]["file_ok"] and vs[0]["notes"] == "logo moved" and r2["pf_number"] != r1["pf_number"]


def test_second_proof_reuses_the_customers_folder(lib):
    r = _add(lib, customer="Central", item="Tray tag")
    old = lib.get(lib.conn, r["proof_id"])["versions"][0]["pdf_path"]
    moved = os.path.join(lib.PROOF_ROOT, "CENTRAL GARDEN", os.path.basename(old))
    os.makedirs(os.path.dirname(moved)); os.replace(old, moved)
    lib.conn.execute("UPDATE proof_versions SET pdf_path=?", (moved,)); lib.conn.commit()
    r2 = _add(lib, customer="central", item="Bin tag")
    assert os.path.dirname(lib.get(lib.conn, r2["proof_id"])["versions"][0]["pdf_path"]) == os.path.dirname(moved)


def test_search_words_filters_and_paging(lib):
    _add(lib, description="3D PRO FINCH", label_size="1.764 x 0.718")
    _add(lib, customer="Jakes Lures", item="052702100021", label_size="2.91 x 0.47")
    x = _add(lib, customer="AB&R", item="Stock 3x1", label_size="3.00 x 1.00")
    s = lambda **k: [p["item"] for p in lib.search(lib.conn, **k)["proofs"]]
    assert s() == ["Stock 3x1", "719195001340", "052702100021"]            # customer A to Z
    assert s(q="finch central") == ["719195001340"] and s(q="finch jakes") == []
    assert s(q=x["pf_number"][-6:]) == ["Stock 3x1"]
    assert s(q="100%") == [] and s(q="_") == []
    assert s(kind="item") == ["Stock 3x1"] and s(customer="jakes lures") == ["052702100021"]
    assert s(label_size="2.91 x 0.47") == ["052702100021"] and s(state="awaiting") == s() and s(state="approved") == []
    d = lib.search(lib.conn, per=10, page=9)
    assert (d["total"], d["page"], d["pages"]) == (3, 1, 1)
    assert d["customers"] == ["AB&R", "Central", "Jakes Lures"] and "3.00 x 1.00" in d["sizes"]
    assert lib.open_count(lib.conn) == 3


def test_update_proof_logs_what_changed(lib):
    r = _add(lib)
    lib.update_proof(lib.conn, r["proof_id"], {"inlay": "EOS-241", "description": "Finch 5LB"}, "Sam", NOW)
    d = lib.get(lib.conn, r["proof_id"])
    assert d["proof"]["inlay"] == "EOS-241" and d["log"][0]["kind"] == "edited" and "inlay" in d["log"][0]["detail"]
```

- [ ] **Step 2: Run them.** `python3 -m pytest tests/test_proof_library.py -q` → Expected: the 9 new tests fail
  with `AttributeError` on `proof_library`.
- [ ] **Step 3: Implement** the Interfaces block in `proof_library.py`. Write the PDF to `<name>.part` and
  `os.replace` it, as `proofs.copy_into` does. If two versions would get the same file name, the PF number makes
  it unique, so no extra suffix is needed.
- [ ] **Step 4: Run them.** Same command → Expected: 11 passed.
- [ ] **Step 5: Commit.** `git commit -m "Proofs: add proofs, versions, search and log"`

---

### Task 3: Approve and undo

**Files:**
- Modify: `proof_library.py`
- Test: `tests/test_proof_library.py`

**Interfaces:**
- Consumes: Task 2's `add_proof`, `add_version`, `get`, `log`.
- Produces:

```python
def approve(conn, version_id: int, on: str, by: str, reference: str, who, now) -> None
def unapprove(conn, version_id: int, who, now) -> None
```
- Rules:
  - `approve` needs `on` as `YYYY-MM-DD`, and non-empty `by` and `reference`. Missing ones raise `ProofError(400)`
    with "Enter the approval date", "Enter who approved it" or "Enter a reference (email subject or ticket)".
  - Only an `awaiting` version can be approved. Any other state raises `ProofError(409)`: "This version is
    {label} now. Reload the proof." An unknown id raises `ProofError(404)`.
  - Approving supersedes every other live version of that proof with a lower `n` (the old approved one included)
    and moves their files per Global Constraints. The `approved` log line's `detail` is JSON:
    `{"on", "by", "reference", "superseded": [{"id", "state", "pdf_path"}]}` with each one's state and path from
    before.
  - `unapprove` works only on an `approved` version (else 409, same message). It sets it back to `awaiting`, clears
    the three approval columns, and restores each version listed in that approval's log line to its earlier state
    and path, moving the file back when it is where the approval put it. It writes an `unapproved` log line.

- [ ] **Step 1: Write the failing tests**

```python
def _approve(L, vid, on="2026-12-21", by="Kim (CS)", ref="RE: Finch proof"):
    L.approve(L.conn, vid, on, by, ref, "Dana", NOW); L.conn.commit()


def test_approve_saves_who_when_and_reference(lib):
    r = _add(lib)
    _approve(lib, r["version_id"])
    d = lib.get(lib.conn, r["proof_id"]); v = d["versions"][0]
    assert (v["state"], v["approved_on"], v["approved_by"], v["approval_ref"]) == ("approved", "2026-12-21", "Kim (CS)", "RE: Finch proof")
    assert d["proof"]["approved_n"] == 1 and d["proof"]["pending_state"] is None and lib.open_count(lib.conn) == 0
    assert d["log"][0]["kind"] == "approved" and d["log"][0]["actor"] == "Dana"


def test_approve_needs_all_three(lib):
    r = _add(lib)
    for args, word in ((("", "Kim", "ref"), "date"), (("2026-12-21", " ", "ref"), "who"), (("2026-12-21", "Kim", ""), "reference")):
        with pytest.raises(lib.ProofError) as e:
            lib.approve(lib.conn, r["version_id"], *args, "Dana", NOW)
        assert e.value.code == 400 and word in str(e.value)


def test_approved_version_stays_until_the_next_is_approved(lib):
    r1 = _add(lib); _approve(lib, r1["version_id"])
    r2 = lib.add_version(lib.conn, r1["proof_id"], PDF + b" v2", "Sam", NOW); lib.conn.commit()
    d = lib.get(lib.conn, r1["proof_id"])
    assert [(v["n"], v["state"]) for v in d["versions"]] == [(2, "awaiting"), (1, "approved")]
    assert (d["proof"]["approved_n"], d["proof"]["pending_n"], d["proof"]["pending_state"]) == (1, 2, "awaiting")
    assert lib.search(lib.conn, state="approved")["total"] == 1 == lib.search(lib.conn, state="awaiting")["total"]
    _approve(lib, r2["version_id"])
    vs = lib.get(lib.conn, r1["proof_id"])["versions"]
    assert [(v["n"], v["state"]) for v in vs] == [(2, "approved"), (1, "superseded")]
    assert "_Superseded_Proofs" in vs[1]["pdf_path"] and vs[1]["file_ok"]


def test_unapprove_brings_back_the_version_it_replaced(lib):
    r1 = _add(lib); _approve(lib, r1["version_id"])
    before = lib.get(lib.conn, r1["proof_id"])["versions"][0]["pdf_path"]
    r2 = lib.add_version(lib.conn, r1["proof_id"], PDF + b" v2", "Sam", NOW); lib.conn.commit()
    _approve(lib, r2["version_id"])
    lib.unapprove(lib.conn, r2["version_id"], "Dana", NOW); lib.conn.commit()
    d = lib.get(lib.conn, r1["proof_id"]); vs = d["versions"]
    assert [(v["n"], v["state"]) for v in vs] == [(2, "awaiting"), (1, "approved")]
    assert vs[1]["pdf_path"] == before and vs[1]["file_ok"] and vs[0]["approved_by"] is None
    assert d["log"][0]["kind"] == "unapproved"


def test_approve_stale_version(lib):
    r1 = _add(lib)
    lib.add_version(lib.conn, r1["proof_id"], PDF + b" v2", "Sam", NOW); lib.conn.commit()
    with pytest.raises(lib.ProofError) as e:
        _approve(lib, r1["version_id"])                       # v1 is superseded now
    assert e.value.code == 409 and "Superseded" in str(e.value)
    r = _add(lib, item="Other"); _approve(lib, r["version_id"])
    with pytest.raises(lib.ProofError) as e:
        _approve(lib, r["version_id"])                        # a second PC approving the same version
    assert e.value.code == 409
    assert [l["kind"] for l in lib.get(lib.conn, r["proof_id"])["log"]].count("approved") == 1
    with pytest.raises(lib.ProofError) as e:
        _approve(lib, 99999)
    assert e.value.code == 404
```

- [ ] **Step 2: Run them.** `python3 -m pytest tests/test_proof_library.py -q -k "approve"` → Expected: 5 failed,
  `AttributeError: approve`.
- [ ] **Step 3: Implement** `approve` and `unapprove`.
- [ ] **Step 4: Run the file.** `python3 -m pytest tests/test_proof_library.py -q` → Expected: 16 passed.
- [ ] **Step 5: Commit.** `git commit -m "Proofs: approve and undo with superseding"`

---

### Task 4: Import the old registry, export

**Files:**
- Modify: `proof_library.py`
- Create: `tests/proof_books.py`: the workbook builders below (`HDR`, `REV`, `row`, `rev`, `book`), shared with
  Task 5.
- Test: `tests/test_proof_import.py` (new)

**Interfaces:**
- Consumes: the tables, `log`, `ProofError`.
- Produces:

```python
EXPORT_HEADER = ["Proof ID", "Customer", "UPC / Non-UPC", "UPC / Item Number", "Label Size", "Width", "Height",
                 "Units", "Date Last Modified", "PDF Path", "Source Path", "Source Type", "PDF SHA-256",
                 "Extraction Quality", "Review Status", "Notes", "Conversion Status", "Last Scanned",
                 "Duplicate Status", "Item Description"]

def import_registry(conn, path: str, who, now) -> dict   # {"added", "skipped", "revisions", "problems": [str]}
def export_workbook(conn, who, now) -> bytes             # an .xlsx with one sheet, "Proof Registry"
```
- Import rules:
  - Sheet "Proof Registry": the header row is the first row holding both "Proof ID" and "UPC / Item Number" (it is
    row 4 in the real file). Columns are found by header text, so a missing optional column is fine. A row counts
    when its Proof ID starts with `PF-`.
  - Each such row becomes one proof with one version: `n` 1, `state` `approved`, `source` `registry`, `pf_number`,
    `pdf_path`, `sha256`, `proof_date` from "Date Last Modified" (a date cell becomes `YYYY-MM-DD`), `notes`.
    The proof takes customer, kind, item, label size, width and height (numbers or number text; anything else
    NULL) and "Item Description".
  - A note of the form `Customer approval record: {"date": "...", "reference": "..."}` also fills `approved_on`
    and `approval_ref`.
  - A PF number already in `proof_versions` is skipped and counted in `skipped`. So is a second row with a PF
    number seen earlier in the same sheet, which is also listed in `problems`.
  - A row with no customer or no item is not imported and is listed in `problems` as
    `"<PF number>: no customer"` or `"<PF number>: no item"`.
  - If the customer and item (ignoring case) already belong to a proof, the row is not imported and is listed in
    `problems` as `"<PF number>: <customer> already has a proof for <item>"`.
  - Sheet "Proof Revisions" (optional): each row is an older version of the proof that holds the PF number in its
    "Replacement Proof ID". Follow the chain when the replacement is itself a revisions row. It becomes a
    `superseded` version with `pdf_path` from "Archived PDF Path" and `superseded_at` from "Superseded At". After
    the import, each touched proof's versions are renumbered so `n` follows age: revisions oldest first, then the
    current one. A revision whose chain reaches no known proof is listed in `problems`.
  - Nothing is committed if the workbook can't be read: a missing file raises `ProofError(400)` "The proof
    registry was not found at {path}."; anything else unreadable raises `ProofError(400)` "The proof registry at
    {path} could not be read: {reason}". No "Proof Registry" sheet is the second kind.
  - One `imported` log line with the counts. The workbook is opened `read_only=True` and never saved.
- Export rules: one row per proof, for its approved version, or its newest live version when none is approved.
  `EXPORT_HEADER` is row 4, with rows 1 to 3 as in the old file (a title in A1, two blank rows), so the old
  importer and this one can both read it. "UPC / Non-UPC" maps back from `kind`. "Review Status" is the state's
  label. "Source Path" repeats the PDF path, "Source Type" is `PDF`, "Units" is `in`. Columns Job Manager doesn't
  keep are blank. One `exported` log line with the row count.

- [ ] **Step 1: Write the failing tests**

```python
# tests/proof_books.py
"""Small registry workbooks for the proofs tests."""
from openpyxl import Workbook

HDR = ["Proof ID", "Customer", "UPC / Non-UPC", "UPC / Item Number", "Label Size", "Width", "Height", "Units",
       "Date Last Modified", "PDF Path", "Source Path", "Source Type", "PDF SHA-256", "Extraction Quality",
       "Review Status", "Notes", "Conversion Status", "Last Scanned", "Duplicate Status", "Item Description"]
REV = HDR + ["Size Source", "Superseded At", "Replacement Proof ID", "Previous Actual PDF Path", "Archived PDF Path"]


def row(pf, cust="Central", item="719195001340", kind="UPC", size="1.764 x 0.718", w=1.764, h=0.718,
        date="2026-11-25", notes=None, desc=None):
    p = rf"Z:\Proofs\{cust}\{cust} - {pf} - {date}.pdf"
    return [pf, cust, kind, item, size, w, h, "in", date, p, p, "PDF", "ab" * 32, "Low", "Reviewed", notes,
            "PDF Ready", "2026-11-13 12:25:36", "Unique", desc]


def rev(pf, replaced_by, at="2026-11-23 11:32:21", **k):
    r = row(pf, **k)
    return r + [None, at, replaced_by, r[9], rf"Z:\Proofs\_Superseded_Proofs\{pf}_x\old.pdf"]


def book(path, rows, revs=None):
    wb = Workbook(); ws = wb.active; ws.title = "Proof Registry"
    ws.append(["PROOF REGISTRY"]); ws.append([]); ws.append([]); ws.append(HDR)
    for r in rows:
        ws.append(r)
    if revs is not None:
        w2 = wb.create_sheet("Proof Revisions"); w2.append(REV)
        for r in revs:
            w2.append(r)
    wb.save(path)
    return str(path)
```

```python
# tests/test_proof_import.py
"""Proofs library: the one-time import of the Excel registry, and the export."""
import io
from datetime import datetime

import pytest
from openpyxl import Workbook, load_workbook

from proof_books import book, row, rev

NOW = datetime(2026, 12, 21, 9, 0)


@pytest.fixture
def lib(jm):
    import proof_library as L
    L.conn = jm.app.get_db()
    yield L
    L.conn.close()


def test_import_master_rows(lib, tmp_path):
    p = book(tmp_path / "r.xlsx", [
        row("PF-AAAAAAAAAAAAAAAA", notes='Customer approval record: {"date":"2026-11-25","reference":"1"}', desc="Finch 5LB"),
        row("PF-BBBBBBBBBBBBBBBB", cust="AB&R", item="Stock 3x1", kind="Non-UPC", size="3.00 x 1.00", w="3.00", h="1.00"),
        row("PF-CCCCCCCCCCCCCCCC", cust="Abetech", item="4x2 SSCC", kind="Review")])
    r = lib.import_registry(lib.conn, p, "Dana", NOW); lib.conn.commit()
    assert (r["added"], r["skipped"], r["revisions"], r["problems"]) == (3, 0, 0, [])
    d = lib.search(lib.conn)
    assert [(x["customer"], x["kind"], x["approved_n"]) for x in d["proofs"]] == [("AB&R", "item", 1), ("Abetech", "review", 1), ("Central", "upc", 1)]
    c = lib.get(lib.conn, d["proofs"][2]["id"])
    v = c["versions"][0]
    assert (v["pf_number"], v["state"], v["source"], v["proof_date"]) == ("PF-AAAAAAAAAAAAAAAA", "approved", "registry", "2026-11-25")
    assert (v["approved_on"], v["approval_ref"]) == ("2026-11-25", "1") and c["proof"]["description"] == "Finch 5LB"
    assert lib.get(lib.conn, d["proofs"][0]["id"])["proof"]["width"] == 3.0
    assert lib.open_count(lib.conn) == 0
    assert tuple(lib.conn.execute("SELECT kind, actor FROM proof_log ORDER BY id DESC").fetchone()) == ("imported", "Dana")


def test_import_twice_adds_nothing(lib, tmp_path):
    p = book(tmp_path / "r.xlsx", [row("PF-AAAAAAAAAAAAAAAA")])
    lib.import_registry(lib.conn, p, "Dana", NOW); lib.conn.commit()
    p = book(tmp_path / "r.xlsx", [row("PF-AAAAAAAAAAAAAAAA"), row("PF-DDDDDDDDDDDDDDDD", item="719195001357")])
    r = lib.import_registry(lib.conn, p, "Dana", NOW); lib.conn.commit()
    assert (r["added"], r["skipped"]) == (1, 1) and lib.search(lib.conn)["total"] == 2


def test_import_revisions_and_chains(lib, tmp_path):
    p = book(tmp_path / "r.xlsx", [row("PF-CURRENT000000000")],
             [rev("PF-OLDER00000000000", "PF-MIDDLE0000000000", at="2026-10-01 09:00:00"),
              rev("PF-MIDDLE0000000000", "PF-CURRENT000000000", at="2026-11-01 09:00:00"),
              rev("PF-ORPHAN0000000000", "PF-NOWHERE000000000", item="000000000000")])
    r = lib.import_registry(lib.conn, p, "Dana", NOW); lib.conn.commit()
    assert (r["added"], r["revisions"]) == (1, 2) and len(r["problems"]) == 1 and "PF-ORPHAN0000000000" in r["problems"][0]
    vs = lib.get(lib.conn, lib.search(lib.conn)["proofs"][0]["id"])["versions"]
    assert [(v["n"], v["pf_number"], v["state"]) for v in vs] == [
        (3, "PF-CURRENT000000000", "approved"), (2, "PF-MIDDLE0000000000", "superseded"), (1, "PF-OLDER00000000000", "superseded")]
    assert "_Superseded_Proofs" in vs[2]["pdf_path"] and vs[2]["superseded_at"] == "2026-10-01 09:00:00"


def test_import_odd_rows(lib, tmp_path):
    from datetime import date
    p = book(tmp_path / "r.xlsx", [
        row("PF-DATE000000000000", date=date(2026, 3, 7), w="wide", h=None),
        row("PF-NOCUST0000000000", cust=None), row("PF-NOITEM0000000000", item=None),
        row("PF-DATE000000000000", item="999"), ["not a proof row"], row("XX-1", item="111")])
    r = lib.import_registry(lib.conn, p, "Dana", NOW); lib.conn.commit()
    assert r["added"] == 1 and r["skipped"] == 1 and len(r["problems"]) == 3
    assert any("no customer" in x for x in r["problems"]) and any("no item" in x for x in r["problems"])
    d = lib.get(lib.conn, lib.search(lib.conn)["proofs"][0]["id"])
    assert d["versions"][0]["proof_date"] == "2026-03-07" and d["proof"]["width"] is None


def test_import_missing_or_bad_workbook(lib, tmp_path):
    with pytest.raises(lib.ProofError) as e:
        lib.import_registry(lib.conn, str(tmp_path / "nope.xlsx"), "Dana", NOW)
    assert e.value.code == 400 and "nope.xlsx" in str(e.value) and "not found" in str(e.value)
    bad = tmp_path / "bad.xlsx"; bad.write_bytes(b"this is not a workbook")
    wrong = tmp_path / "wrong.xlsx"; wb = Workbook(); wb.active.title = "Other"; wb.save(wrong)
    for f in (bad, wrong):
        with pytest.raises(lib.ProofError) as e:
            lib.import_registry(lib.conn, str(f), "Dana", NOW)
        assert e.value.code == 400 and "could not be read" in str(e.value)
    assert lib.search(lib.conn)["total"] == 0 and lib.conn.execute("SELECT COUNT(*) FROM proof_log").fetchone()[0] == 0


def test_export_round_trips_through_the_importer(lib, tmp_path):
    p = book(tmp_path / "r.xlsx", [row("PF-AAAAAAAAAAAAAAAA", desc="Finch 5LB"),
                                   row("PF-BBBBBBBBBBBBBBBB", cust="AB&R", item="Stock 3x1", kind="Non-UPC")])
    lib.import_registry(lib.conn, p, "Dana", NOW); lib.conn.commit()
    data = lib.export_workbook(lib.conn, "Dana", NOW); lib.conn.commit()
    ws = load_workbook(io.BytesIO(data))["Proof Registry"]
    rows = list(ws.iter_rows(values_only=True))
    assert list(rows[3]) == lib.EXPORT_HEADER and len(rows) == 6
    ab = next(r for r in rows[4:] if r[1] == "AB&R")
    assert (ab[0], ab[2], ab[3], ab[7], ab[11], ab[14]) == ("PF-BBBBBBBBBBBBBBBB", "Non-UPC", "Stock 3x1", "in", "PDF", "Approved")
    assert next(r for r in rows[4:] if r[1] == "Central")[19] == "Finch 5LB"
    assert lib.conn.execute("SELECT kind FROM proof_log ORDER BY id DESC").fetchone()[0] == "exported"
    out = tmp_path / "out.xlsx"; out.write_bytes(data)
    assert lib.import_registry(lib.conn, str(out), "Dana", NOW)["skipped"] == 2
```

- [ ] **Step 2: Run them.** `python3 -m pytest tests/test_proof_import.py -q` → Expected: 6 failed,
  `AttributeError: import_registry` or `export_workbook`.
- [ ] **Step 3: Implement** `import_registry`, `export_workbook` and `EXPORT_HEADER`. Read the whole workbook into
  memory first, close it, then write to the database, so a read error can't leave half an import.
- [ ] **Step 4: Run them.** Same command → Expected: 6 passed.
- [ ] **Step 5: Check it against the real registry.** If
  `/tmp/claude-0/s/006779586390/scratchpad/upload_proof/reg.xlsx` exists, run:
  `python3 -c "import sys,sqlite3,datetime; import migrations, proof_library as L; c=sqlite3.connect(':memory:'); c.row_factory=sqlite3.Row; migrations.run(c, log=lambda *a: None); r=L.import_registry(c,sys.argv[1],'check',datetime.datetime.now()); print(r['added'],r['skipped'],r['revisions'],r['problems'][:5])" /tmp/claude-0/s/006779586390/scratchpad/upload_proof/reg.xlsx`
  Expected: `872 0 23 []` (872 master rows and 23 revisions, one of which was replaced by another revision). If a
  number differs, read the problems, find out why, and fix the importer or record a ruling. If the file is gone,
  skip this step and say so in the ledger. The workbook holds customer data: do not copy it into the repo.
- [ ] **Step 6: Commit.** `git commit -m "Proofs: import the Excel registry and export it"`

---

### Task 5: API routes and the change marker

**Files:**
- Modify: `app.py`: `import proof_library as PLIB`, the routes below, and `/api/stamp`.
- Test: `tests/test_proof_api.py` (new)

**Interfaces:**
- Consumes: everything Tasks 2 to 4 produce; `proofs.print_pdf(path) -> str | None` (an error message or None);
  `err()`, `actor()`, `DB.connect()`, `SYSTEM` from `app.py`.
- Produces these routes. Each catches `ProofError` and answers `err(str(e), e.code)`. Each one that changes
  something commits.

| Route | Does | Answers |
|---|---|---|
| `GET /api/proofs` | `search`, args `q state customer label_size kind sort dir page per` | the `search` dict plus `"open": open_count` |
| `GET /api/proofs/<int:pid>` | `get` | the `get` dict, or 404 "Proof not found" |
| `POST /api/proofs` | multipart: `file` and the `FIELDS`, optional `note` → `add_proof` | 201 and its dict |
| `POST /api/proofs/<int:pid>/versions` | multipart: `file`, optional `note` → `add_version` | 201 and its dict |
| `PATCH /api/proofs/<int:pid>` | JSON of `FIELDS` → `update_proof` | `{"success": true}` |
| `POST /api/proofs/versions/<int:vid>/approve` | JSON `{on, by, reference}` → `approve` | `{"success": true}` |
| `POST /api/proofs/versions/<int:vid>/unapprove` | `unapprove` | `{"success": true}` |
| `GET /api/proofs/versions/<int:vid>/pdf` | `send_file(pdf_path, mimetype="application/pdf", max_age=0)`, shown in the browser, not downloaded | the PDF, or 404 `{"error": "This PDF can't be read right now.", "path": ...}` |
| `POST /api/proofs/versions/<int:vid>/print` | `PROOFS.print_pdf(pdf_path)` | `{"success": true}`, or 400 with the message |
| `POST /api/proofs/versions/<int:vid>/open-folder` | as `api_open_folder`: host PC only (else 403), opens the PDF's folder | `{"success": true}` |
| `POST /api/proofs/import` | `import_registry(conn, PLIB.PROOF_REGISTRY, ...)` | its dict |
| `GET /api/proofs/import` | nothing changes | `{"path": PLIB.PROOF_REGISTRY, "found": bool}` |
| `GET /api/proofs/export` | `export_workbook` | download `Proof Registry <YYYY-MM-DD>.xlsx` |

- `/api/stamp`: add a sixth part to the stamp string, `(SELECT IFNULL(MAX(id), 0) FROM proof_log)`, and a key
  `"proofs_open": PLIB.open_count(conn)` to the JSON.

- [ ] **Step 1: Write the failing tests**

```python
"""Proofs library: the /api/proofs routes."""
import io
import os

import pytest

PDF = b"%PDF-1.4 demo proof"


@pytest.fixture
def api(jm, tmp_path, monkeypatch):
    import proof_library as L
    monkeypatch.setattr(L, "PROOF_ROOT", str(tmp_path / "Proofs"))
    c = jm.app.app.test_client()
    c.H = {"X-Operator": "Dana"}
    return c


def add(c, customer="Central", item="719195001340", pdf=PDF, **f):
    data = {"customer": customer, "item": item, **f, "file": (io.BytesIO(pdf), "proof.pdf")}
    return c.post("/api/proofs", data=data, headers=c.H, content_type="multipart/form-data")


def test_upload_list_and_detail(api):
    r = add(api, description="Finch", label_size="1.764 x 0.718")
    assert r.status_code == 201
    pid = r.get_json()["proof_id"]
    d = api.get("/api/proofs?q=finch").get_json()
    assert d["total"] == 1 and d["open"] == 1 and d["proofs"][0]["id"] == pid
    g = api.get(f"/api/proofs/{pid}").get_json()
    assert g["versions"][0]["made_by"] == "Dana" and g["versions"][0]["file_ok"] is True
    assert api.get("/api/proofs/999").status_code == 404
    assert add(api).status_code == 409 and add(api, item="X", pdf=b"nope").status_code == 400


def test_pdf_is_served_inline_by_version_id_only(api):
    vid = add(api).get_json()["version_id"]
    r = api.get(f"/api/proofs/versions/{vid}/pdf")
    assert r.status_code == 200 and r.data == PDF and r.mimetype == "application/pdf"
    assert "attachment" not in r.headers.get("Content-Disposition", "")
    assert api.get("/api/proofs/versions/999/pdf").status_code == 404


def test_pdf_missing_file(api):
    r = add(api).get_json()
    path = api.get(f"/api/proofs/{r['proof_id']}").get_json()["versions"][0]["pdf_path"]
    os.remove(path)
    g = api.get(f"/api/proofs/versions/{r['version_id']}/pdf")
    assert g.status_code == 404 and g.get_json() == {"error": "This PDF can't be read right now.", "path": path}
    assert api.get(f"/api/proofs/{r['proof_id']}").get_json()["versions"][0]["file_ok"] is False


def test_approve_unapprove_and_new_version(api):
    r = add(api).get_json()
    a = lambda vid, **b: api.post(f"/api/proofs/versions/{vid}/approve", json=b, headers=api.H)
    assert a(r["version_id"], on="2026-12-21", by="Kim").status_code == 400
    assert a(r["version_id"], on="2026-12-21", by="Kim", reference="RE: Finch").status_code == 200
    assert a(r["version_id"], on="2026-12-21", by="Kim", reference="RE: Finch").status_code == 409
    v2 = api.post(f"/api/proofs/{r['proof_id']}/versions", headers=api.H, content_type="multipart/form-data",
                  data={"note": "logo moved", "file": (io.BytesIO(PDF + b"2"), "v2.pdf")})
    assert v2.status_code == 201
    p = api.get(f"/api/proofs/{r['proof_id']}").get_json()["proof"]
    assert (p["approved_n"], p["pending_n"]) == (1, 2)
    assert api.post(f"/api/proofs/versions/{r['version_id']}/unapprove", headers=api.H).status_code == 200
    assert api.patch(f"/api/proofs/{r['proof_id']}", json={"inlay": "EOS-241"}, headers=api.H).status_code == 200


def test_print_uses_the_host_printer_and_reports_errors(api, monkeypatch):
    import proofs
    vid = add(api).get_json()["version_id"]
    sent = []
    monkeypatch.setattr(proofs, "print_pdf", lambda p: sent.append(p))
    assert api.post(f"/api/proofs/versions/{vid}/print", headers=api.H).status_code == 200 and len(sent) == 1
    monkeypatch.setattr(proofs, "print_pdf", lambda p: "No PDF program is set up to print.")
    r = api.post(f"/api/proofs/versions/{vid}/print", headers=api.H)
    assert r.status_code == 400 and "No PDF program" in r.get_json()["error"]


def test_import_and_export_routes(api, tmp_path, monkeypatch):
    import proof_library as L
    from openpyxl import load_workbook
    from proof_books import book, row
    path = book(tmp_path / "r.xlsx", [row("PF-AAAAAAAAAAAAAAAA"), row("PF-BBBBBBBBBBBBBBBB", cust="AB&R", item="Stock 3x1", kind="Non-UPC")])
    monkeypatch.setattr(L, "PROOF_REGISTRY", path)
    assert api.get("/api/proofs/import").get_json() == {"path": path, "found": True}
    assert api.post("/api/proofs/import", headers=api.H).get_json()["added"] == 2
    again = api.post("/api/proofs/import", headers=api.H).get_json()
    assert (again["added"], again["skipped"]) == (0, 2)
    x = api.get("/api/proofs/export", headers=api.H)
    cd = x.headers["Content-Disposition"]
    assert x.status_code == 200 and "Proof Registry" in cd and ".xlsx" in cd
    assert load_workbook(io.BytesIO(x.data))["Proof Registry"].max_row == 6
    monkeypatch.setattr(L, "PROOF_REGISTRY", str(tmp_path / "gone.xlsx"))
    assert api.get("/api/proofs/import").get_json()["found"] is False
    r = api.post("/api/proofs/import", headers=api.H)
    assert r.status_code == 400 and "not found" in r.get_json()["error"]


def test_stamp_moves_when_a_proof_changes(api):
    s1 = api.get("/api/stamp").get_json()
    add(api)
    s2 = api.get("/api/stamp").get_json()
    assert s1["stamp"] != s2["stamp"] and (s1["proofs_open"], s2["proofs_open"]) == (0, 1)
```

- [ ] **Step 2: Run them.** `python3 -m pytest tests/test_proof_api.py -q` → Expected: 7 failed (404s and a
  missing key).
- [ ] **Step 3: Implement** the routes, grouped under a `# Proofs library` banner in `app.py`, and the stamp
  change. Read `PLIB.PROOF_REGISTRY` at call time, not a copy imported into `app.py`, so the tests can point it at
  a temp file.
- [ ] **Step 4: Run them.** `python3 -m pytest tests/test_proof_api.py tests/test_proof_import.py
  tests/test_proof_library.py -q` → Expected: 29 passed.
- [ ] **Step 5: Commit.** `git commit -m "Proofs: API routes and change marker"`

---

### Task 6: Proofs screen: sidebar item, list, filters

**Files:**
- Modify: `templates/index.html`
- Test: `tests/proofs_screen_test.js` (new), `tests/test_roll_tracker.py` (add `test_proofs_screen_node_tests`,
  copying `test_job_pane_node_tests`).

**Interfaces:**
- Consumes: `GET /api/proofs`, `proofs_open` from `/api/stamp`, and the page's `api()`, `esc()`, `toast()`,
  `fillSelect()`, `day()`, `showView()`, `poll()`.
- Produces, between new markers `/* proofs-logic:start */` and `/* proofs-logic:end */`:

```js
function proofStateText(p)   // p has approved_n, pending_n, pending_state, versions
function proofStateClass(p)  // 'ok' | 'wait' | 'draft'
```
  | approved_n | pending | versions | Text |
  |---|---|---|---|
  | 1 | none | 1 | `Approved` |
  | 2 | none | 3 | `Approved (v2)` |
  | 2 | v3 awaiting | 3 | `Approved (v2), v3 awaiting approval` |
  | 2 | v3 draft | 3 | `Approved (v2), v3 in draft` |
  | none | v1 awaiting | 1 | `Awaiting approval` |
  | none | v2 awaiting | 2 | `Awaiting approval (v2)` |
  | none | v1 draft | 1 | `Draft` |
  | none | none | any | `Superseded` |

  `proofStateClass` is `wait` when anything is awaiting, else `draft` when there is a draft, else `ok`.
- Produces for Task 7: `openProof(id)` is called by a row click; `loadProofs()` reloads the list and keeps the page.
- Markup and behaviour:
  - Sidebar: a button `data-view="proofs"` straight after the Jobs button, label "Proofs", with
    `<span class="nav-badge" id="proofs-count" hidden>`. `VIEW_TITLES.proofs = 'Proofs'`, and `showView` calls
    `loadProofs()`.
  - `<section class="view" id="v-proofs">`, built like `#v-archive`: an `h1` "Proofs"; a search box `#q-proofs`
    with the placeholder "Customer, UPC, item, description, proof number…"; selects State (All, Draft, Awaiting
    approval, Approved), Customer, Size and Type (All, UPC, Non-UPC, To review); a "Clear filters" button; and on
    the right the buttons **Import old registry**, **Export** and **Add proof** (the last is the primary button).
  - The table: Customer, Item / UPC, Description, Size, Inlay, State, Updated. State is a pill with
    `proofStateText` and `proofStateClass`. Column headers sort, as in Archive. A pager like Archive's, 50 a page.
  - Empty states: with filters, "No proofs match these filters." and a Clear filters button. With none at all, "No
    proofs yet. Import the old registry or add one." with those two buttons.
  - Search runs 250 ms after typing stops. A newer request cancels the display of an older one (the `AR_REQ`
    pattern).
  - **Export** is a link to `/api/proofs/export`. **Import old registry** and **Add proof** call `proofImport()`
    and `proofAdd()`, which Task 7 defines; until then they are stubs that do nothing.
  - `poll()`: set `#proofs-count` from `proofs_open` on every poll (hidden at 0, title "N proofs are in draft or
    awaiting approval"), and when the stamp changed and the Proofs view is showing, call `loadProofs()`.

- [ ] **Step 1: Write the failing node test** `tests/proofs_screen_test.js`, extracting the block the way
  `tests/jobs_screen_test.js` does, with one `assert.strictEqual` per row of the table above and three for
  `proofStateClass` (`wait`, `draft`, `ok`).
- [ ] **Step 2: Run it.** `node --test tests/proofs_screen_test.js` → Expected: fails, "proofs-logic markers not
  found".
- [ ] **Step 3: Implement** the two functions, then the markup, styles and list code. Reuse Archive's classes
  (`bar`, `search`, `inline-sel`, `tablewrap`, `jobs`, `pager`, `pill`); add only what is new.
- [ ] **Step 4: Run it.** `node --test tests/proofs_screen_test.js` → Expected: all pass. Then
  `python3 -m pytest tests/test_roll_tracker.py -q` → Expected: all passed.
- [ ] **Step 5: Look at it.** Start the sandbox per the `encoding-floor-sandbox` skill
  (`python3 mock_demo/run_mock.py --reset`, port 5051). Add three proofs through `POST /api/proofs` with `curl`.
  With Playwright at 1455 and 390 wide, light and dark: the sidebar shows Proofs under Jobs with a count of 3; the
  list shows three rows; typing a customer name filters to one; the State filter "Approved" shows the empty state;
  the console has no errors. Save a 1455-wide screenshot at `deviceScaleFactor: 2` to
  `/tmp/claude-0/s/006779586390/scratchpad/shots/proofs-list.png` and send it to the user.
- [ ] **Step 6: Commit.** `git commit -m "Proofs: add the Proofs screen and list"`

---

### Task 7: Proof pane and dialogs

**Files:**
- Modify: `templates/index.html`

**Interfaces:**
- Consumes: Task 5's routes; Task 6's `loadProofs()` and `proofStateText()`; the page's `openOv()`, `closeOv()`,
  `askName()`, `operator()`, `copyText()`, `localIso()`.
- Produces: `openProof(id)`, `closeProof()`, `proofAdd()`, `proofImport()`.
- Behaviour:
  - **Pane.** `<aside class="job-pane" id="proof-pane">`, opened and closed like the job pane (same dim backdrop,
    Esc closes, focus returns to the row). `showView` and opening a job close it. From top to bottom:
    1. Title: customer, then item. Under it the state pill and the current PF number.
    2. Buttons for the version on show: **Open PDF** (new tab), **Print**, **Open folder** (on another PC it
       copies the path and says so, as the job pane does), **Add version**, and **Mark approved** when that version
       is Awaiting approval or **Undo approval** when it is Approved.
    3. The PDF in an `<iframe title="Proof PDF">`, about 420 px tall. When `file_ok` is false, no iframe: the text
       "This PDF can't be read right now." and the path, which copies on click.
    4. Details: description, client item code, size, inlay, type, with an **Edit** button.
    5. Versions, newest first: `v3 · PF-… · Awaiting approval · 12/21 · Dana`, with the note under it and, for an
       approved one, "Approved 12/21 by Kim (CS) · RE: Finch proof". A version with `source` `registry` reads
       "From the old registry" in place of who made it. Clicking a version shows its PDF and makes it
       the one the buttons act on. The pane opens on the newest version that isn't superseded.
    6. Log, newest first: time, who, and a sentence per kind (`created` "Proof added", `version` "Version added",
       `approved` "Approved", `unapproved` "Approval undone", `superseded` "Superseded", `edited` "Details
       changed", `imported` "Imported from the old registry", `file` the detail text).
  - **Mark approved** opens a dialog with Date (today), Approved by, and Reference (placeholder "Email subject or
    ticket number"). The server's 400 messages show inside the dialog. On success the pane and list reload.
  - **Undo approval** asks "Undo the approval of v2? The version it replaced becomes the approved one again." with
    Undo and Cancel.
  - **Add proof** opens a dialog: Customer (a text box with the known customers as suggestions), UPC or item,
    Description, Client item code, Width and Height in inches, Inlay (suggestions: EOS-241-M830, EOS-261-M830,
    EOS-261-M730, EOS-430, EOS-300-M730, EOS-450-M730), Note, and the PDF file. Width and height are sent as
    `width`, `height` and `label_size` `"<w> x <h>"`. A 409 shows its message in the dialog. On success the new
    proof's pane opens.
  - **Add version** opens the same dialog with only Note and the PDF file.
  - **Edit** opens it with the details and no file, and sends `PATCH`.
  - **Import old registry** first calls `GET /api/proofs/import`. The dialog shows the path. If `found` is false it
    says "The registry workbook was not found at this path. Check the Z: drive, or set `[proofs] registry` in
    config.ini." and the Import button is disabled. Otherwise: "This reads the workbook and adds any proofs Job
    Manager doesn't have yet. It never changes the workbook or the PDFs." After Import, the same dialog shows
    "Added N proofs and M older versions. Skipped K already here." and lists up to 20 problems, with "and N more"
    after that.
  - Any actor-less call first asks for a name with `askName`, as other actions do.
  - While the pane is open and the stamp changes, reload the pane unless a dialog is open.

- [ ] **Step 1: Write the browser check first**, as
  `/tmp/claude-0/s/006779586390/scratchpad/proofs_check.js` (Playwright, against the sandbox on port 5051, started
  with `--reset`). It asserts, printing PASS or FAIL per line:
  1. Import old registry: the dialog shows a path and, with no workbook there, the "not found" text and a disabled
     Import button.
  2. Add proof with a PDF: the pane opens, the iframe's `src` ends `/pdf`, the pill reads "Awaiting approval", the
     sidebar count is 1.
  3. Mark approved with an empty Reference shows "Enter a reference" in the dialog; with all three it closes, the
     pill reads "Approved", the count is hidden, and the versions list shows "Approved … by …".
  4. Add version: the pill reads "Approved, v2 awaiting approval" and the versions list has two lines.
  5. Mark approved on v2, then Undo approval: v1 is "Approved" again.
  6. Edit: change Inlay, and the list row shows it.
  7. Add proof with the same customer and item shows the 409 message in the dialog.
  8. Delete the PDF file on disk, reopen the pane: "This PDF can't be read right now." and the path show.
  9. Esc closes the pane and focus is back on the row. No console errors at 1455 and 390 wide, light and dark.
- [ ] **Step 2: Run it.** `node /tmp/claude-0/s/006779586390/scratchpad/proofs_check.js` → Expected: FAIL from
  line 1 (the buttons are stubs).
- [ ] **Step 3: Implement** the pane and dialogs.
- [ ] **Step 4: Run it.** Same command → Expected: 9 PASS, 0 FAIL.
- [ ] **Step 5: Screenshots for the user.** At 1455 wide, `deviceScaleFactor: 2`: the pane open on an approved
  proof with a second version waiting, and the Add proof dialog. Save them under
  `/tmp/claude-0/s/006779586390/scratchpad/shots/` and send both.
- [ ] **Step 6: Commit.** `git commit -m "Proofs: proof pane, approval and upload dialogs"`

---

### Task 8: Demo proofs, changelog, full check

**Files:**
- Modify: `mock_demo/run_mock.py`: add `[proofs]\nregistry = <SITE>/proofs/_Proof_Registry/Proof_Registry.xlsx`
  to the generated `config.ini`.
- Modify: `mock_demo/seed_demo.py`: seed proofs.
- Modify: `CHANGELOG.md`

**Interfaces:**
- Consumes: the routes from Task 5 through the seed's test client `c`.

- [ ] **Step 1: Seed demo proofs.** In `seed_demo.py`, add `tiny_pdf(lines: list[str]) -> bytes`, a hand-written
  one-page PDF (5.75 x 5.5 in, Helvetica) that shows those lines, so previews aren't blank. Then:
  1. Write 12 such PDFs under `<site>/proofs/<Customer>/` and a registry workbook at the configured path with one
     row each, using the demo customers and UPCs from `JOBS` plus two Non-UPC items ("Stock 3x1", "Tray tag") and
     one revisions row. `POST /api/proofs/import`.
  2. Upload two more with `POST /api/proofs` (they stay Awaiting approval).
  3. Add a second version to one imported proof (Approved with v2 awaiting).
  4. Approve one of the uploads with a date, a name and a reference.
- [ ] **Step 2: Run the sandbox.** `python3 mock_demo/run_mock.py --reset`, then
  `curl -s "http://127.0.0.1:5051/api/proofs?per=100"` → Expected: `total` 14, `open` 2, and proofs in each of the
  three live states.
- [ ] **Step 3: Changelog.** Under `## [Unreleased]` → `### Added`:
  `- Proofs: a new Proofs screen under Jobs. Search every proof by customer, UPC, item or proof number, preview and print its PDF, add a proof or a new version from a PDF, and mark a version approved with the date, who approved it and a reference. Older versions stay viewable and every change is logged. Import old registry brings in the Excel proof registry once, and Export writes it back out as a workbook.`
- [ ] **Step 4: Full check.** `python3 -m pytest -q` → Expected: all passed (590 before this plan, plus 29 here and
  1 node wrapper). `for f in tests/*_test.js; do node --test "$f" || echo FAIL $f; done` → Expected: no FAIL line.
  Then rerun `proofs_check.js` against the reseeded sandbox → Expected: 9 PASS.
- [ ] **Step 5: Screenshot for the user.** The Proofs list with the seeded demo proofs, 1455 wide,
  `deviceScaleFactor: 2`, light and dark. Send both.
- [ ] **Step 6: Commit.** `git commit -m "Proofs: demo proofs and changelog"`
