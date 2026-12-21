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
