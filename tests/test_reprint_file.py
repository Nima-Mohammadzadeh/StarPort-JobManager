"""reprint_file.py: a new data file holding only the marked labels' rows."""
import csv
import hashlib
import os
import re
import zipfile

import pytest
from openpyxl import Workbook, load_workbook

import reprint_file as RF

HEADER = ["Serial #", "UPC", "EPC"]
UPC = "012345678905"


def epc(n):
    return f"3034ABCDEF0123456789{n:04X}"


def row(n):
    return [n, UPC, epc(n)]


def rows(a, b):
    return [row(n) for n in range(a, b + 1)]


@pytest.fixture
def job(tmp_path):
    (tmp_path / "Data").mkdir()
    return tmp_path


def xlsx(job, name, data, header=HEADER, title="DB1"):
    wb = Workbook()
    ws = wb.active
    ws.title = title
    ws.append(header)
    for r in data:
        ws.append(r)
    wb.save(job / "Data" / name)


def text(job, name, data, header=HEADER, delimiter=",", encoding="utf-8"):
    with open(job / "Data" / name, "w", newline="", encoding=encoding) as fh:
        w = csv.writer(fh, delimiter=delimiter)
        w.writerow(header)
        w.writerows(data)


def read_xlsx(path):
    wb = load_workbook(path)
    try:
        return [list(r) for r in wb.worksheets[0].iter_rows(values_only=True)]
    finally:
        wb.close()


def read_text(path, delimiter=","):
    with open(path, newline="", encoding="utf-8-sig") as fh:
        return list(csv.reader(fh, delimiter=delimiter))


def build(job, numbers, rolls=(1,), seq=1):
    return RF.build(str(job), seq, [epc(n) for n in numbers], list(rolls))


def names(paths):
    return [os.path.basename(p) for p in paths]


def reprints(job):
    d = job / "Reprints"
    return sorted(os.listdir(d)) if d.exists() else []


def test_exact_rows_xlsx(job):
    xlsx(job, "a.xlsx", rows(1, 50))
    out = build(job, [5, 6, 40], rolls=[7, 3, 7], seq=4)
    assert out == [os.path.join(str(job), "Reprints", "Reprint 4 - rolls 3, 7.xlsx")]
    got = read_xlsx(out[0])
    assert got == [HEADER, row(5), row(6), row(40)]
    assert [type(v) for v in got[1]] == [int, str, str]
    assert load_workbook(out[0]).sheetnames == ["DB1"]
    assert reprints(job) == names(out)


def test_rows_follow_label_order_and_epcs_match_trimmed_any_case(job):
    xlsx(job, "a.xlsx", rows(1, 9))
    out = RF.build(str(job), 1, [f"  {epc(8).lower()} ", epc(2), epc(8)], [1])
    assert read_xlsx(out[0]) == [HEADER, row(8), row(2)]


def test_exact_rows_csv(job):
    header = HEADER + ["Description"]
    data = [r + [f'Shirt, "large" {r[0]}'] for r in rows(1, 9)]
    text(job, "a.csv", data, header=header, delimiter=";")
    out = build(job, [3, 4])
    assert names(out) == ["Reprint 1 - rolls 1.csv"]
    assert read_text(out[0], ";") == [header] + [[str(v) for v in r] for r in data[2:4]]
    assert not open(out[0], "rb").read().startswith(b"\xef\xbb\xbf")


def test_csv_keeps_byte_order_mark_and_txt_keeps_tabs(job):
    text(job, "a.txt", rows(1, 3), delimiter="\t", encoding="utf-8-sig")
    out = build(job, [2])
    assert names(out) == ["Reprint 1 - rolls 1.txt"]
    assert open(out[0], "rb").read().startswith(b"\xef\xbb\xbfSerial #\tUPC\tEPC")
    assert read_text(out[0], "\t")[1] == [str(v) for v in row(2)]


def test_blank_lines_before_the_header(job):
    text(job, "a.txt", [], header=[])
    with open(job / "Data" / "a.txt", "a", newline="") as fh:
        csv.writer(fh, delimiter="\t").writerows([HEADER, row(1)])
    assert read_text(build(job, [1])[0], "\t") == [HEADER, [str(v) for v in row(1)]]


def test_formula_like_text_stays_text_and_xlsm_becomes_xlsx(job):
    header = HEADER + ["Note"]
    xlsx(job, "c.xlsm", [row(2) + ["x"]], header=header)
    text(job, "d.csv", [row(1) + ["=1+1"]], header=header)
    out = build(job, [2, 1])
    assert names(out) == ["Reprint 1 - rolls 1.xlsx"]
    cell = load_workbook(out[0]).worksheets[0]["D3"]
    assert (cell.value, cell.data_type) == ("=1+1", "s")


def test_wrong_sheet_size_in_the_file_does_not_cut_columns(job):
    xlsx(job, "a.xlsx", [row(n)[::-1] for n in range(1, 4)], header=HEADER[::-1])
    path = job / "Data" / "a.xlsx"
    with zipfile.ZipFile(path) as z:
        parts = {n: z.read(n) for n in z.namelist()}
    sheet = "xl/worksheets/sheet1.xml"
    parts[sheet], n = re.subn(rb'<dimension ref="[^"]*"', b'<dimension ref="A1"', parts[sheet])
    assert n == 1
    with zipfile.ZipFile(path, "w") as z:
        for name, blob in parts.items():
            z.writestr(name, blob)
    assert read_xlsx(build(job, [2])[0]) == [HEADER[::-1], row(2)[::-1]]


def test_split_and_added_files(job):
    xlsx(job, f"{UPC}_DB1.xlsx", rows(1, 10))
    xlsx(job, f"{UPC}_DB2.xlsx", rows(11, 20))
    xlsx(job, f"{UPC}_ADD1.xlsx", rows(21, 30))
    out = build(job, [2, 15, 28])
    assert len(out) == 1
    assert read_xlsx(out[0]) == [HEADER, row(2), row(15), row(28)]


def test_different_columns(job):
    other = ["EPC", "Item"]
    xlsx(job, "a.xlsx", rows(1, 5))
    text(job, "b.csv", [[epc(n), "hat"] for n in range(6, 9)], header=other)
    out = build(job, [7, 2, 8], rolls=[1, 2])
    assert names(out) == ["Reprint 1 - rolls 1, 2.csv", "Reprint 1 - rolls 1, 2 (2).xlsx"]
    assert read_text(out[0]) == [other, [epc(7), "hat"], [epc(8), "hat"]]
    assert read_xlsx(out[1]) == [HEADER, row(2)]


def test_file_type_of_the_first_label_wins(job):
    text(job, "a.csv", rows(1, 3))
    xlsx(job, "b.xlsx", rows(4, 6))
    out = build(job, [5, 1])
    assert names(out) == ["Reprint 1 - rolls 1.xlsx"]
    assert [r[2] for r in read_xlsx(out[0])[1:]] == [epc(5), epc(1)]
    out = build(job, [1, 5], seq=2)
    assert names(out) == ["Reprint 2 - rolls 1.csv"]
    assert [r[2] for r in read_text(out[0])[1:]] == [epc(1), epc(5)]


@pytest.mark.parametrize("rolls, label", [
    ([8, 1, 2, 3, 4, 5, 6, 7], "rolls 1, 2, 3, 4, 5, 6, 7, 8"),
    ([1, 2, 3, 4, 5, 6, 7, 8, 12], "rolls 1 to 12"),
])
def test_file_name_lists_up_to_eight_rolls(job, rolls, label):
    text(job, "a.csv", rows(1, 2))
    assert names(build(job, [1], rolls=rolls)) == [f"Reprint 1 - {label}.csv"]


def test_copy_in_folder(job):
    xlsx(job, "a.xlsx", rows(1, 9))
    xlsx(job, "a - Copy.xlsx", rows(1, 9))
    text(job, "a.csv", rows(1, 9))                      # 5 and "5" are the same value
    text(job, "padded.csv", [[f" {v} " for v in row(4)] + [""]], header=HEADER + [""])
    out = build(job, [4, 5])
    assert names(out) == ["Reprint 1 - rolls 1.xlsx"]
    assert read_xlsx(out[0]) == [HEADER, row(4), row(5)]


@pytest.mark.parametrize("header, changed", [
    (HEADER, [4, "999999999993", epc(4)]),              # a different value
    (HEADER + ["Size"], row(4) + [""]),                 # different columns
])
def test_copies_that_differ(job, header, changed):
    xlsx(job, "a.xlsx", rows(1, 9))
    text(job, "old.csv", [changed], header=header)
    with pytest.raises(RF.ReprintFileError) as e:
        build(job, [4])
    assert "a.xlsx" in str(e.value) and "old.csv" in str(e.value)
    assert reprints(job) == []


def test_same_label_twice_in_one_file(job):
    text(job, "a.csv", [row(1), row(1)])
    assert read_text(build(job, [1])[0]) == [HEADER, [str(v) for v in row(1)]]
    text(job, "a.csv", [row(1), [2, UPC, epc(1)]])
    with pytest.raises(RF.ReprintFileError, match="a.csv"):
        build(job, [1], seq=2)


def test_failures(job, tmp_path):
    with pytest.raises(RF.ReprintFileError, match="Data folder"):
        RF.build(str(tmp_path / "gone"), 1, [epc(1)], [1])
    xlsx(job, "a.xlsx", rows(1, 5))
    with pytest.raises(RF.ReprintFileError) as e:
        build(job, [1, 0x999])
    assert epc(0x999)[-5:] in str(e.value)
    for epcs in ([], [epc(1), " "]):
        with pytest.raises(RF.ReprintFileError):
            RF.build(str(job), 1, epcs, [1])
    assert reprints(job) == []
    assert not (tmp_path / "gone").exists()


def test_unrelated_file_ignored(job):
    xlsx(job, "a.xlsx", rows(1, 5))
    text(job, "notes.csv", [["call Dana", "tomorrow"]], header=["Note", "When"])
    text(job, "empty.csv", [], header=[])
    (job / "Data" / "broken.xlsx").write_bytes(b"not a workbook")
    assert read_xlsx(build(job, [2])[0]) == [HEADER, row(2)]
    with pytest.raises(RF.ReprintFileError) as e:
        build(job, [2, 77], seq=2)
    assert "broken.xlsx" in str(e.value) and "notes.csv" not in str(e.value)


def test_sources_untouched(job):
    xlsx(job, "a.xlsx", rows(1, 5))
    text(job, "b.csv", rows(6, 9))

    def digests():
        return {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in (job / "Data").iterdir()}

    before = digests()
    build(job, [1, 7])
    assert digests() == before


def test_existing_file_is_replaced(job):
    text(job, "a.csv", rows(1, 5))
    build(job, [1])
    out = build(job, [2])
    assert read_text(out[0])[1:] == [[str(v) for v in row(2)]]
    assert reprints(job) == names(out)


def two_outputs(job):
    xlsx(job, "a.xlsx", rows(1, 5))
    text(job, "b.csv", [[epc(9)]], header=["EPC"])


def test_locked_target(job, monkeypatch):
    two_outputs(job)
    real = os.replace

    def replace(src, dst):
        if str(dst).endswith("(2).csv"):
            raise PermissionError(13, "in use")
        real(src, dst)

    monkeypatch.setattr(RF.os, "replace", replace)
    with pytest.raises(RF.ReprintFileError) as e:
        build(job, [1, 9])
    assert str(e.value) == "Close Reprint 1 - rolls 1 (2).csv, then Retry."
    assert reprints(job) == []                           # the first output is taken back, no temporary file stays


@pytest.mark.parametrize("fails", ["write", "verify"])
def test_second_output_fails(job, monkeypatch, fails):
    two_outputs(job)
    if fails == "write":
        def bad(path, *a):
            open(path, "w").close()
            raise OSError(28, "No space left on device")
        monkeypatch.setattr(RF, "_write_text", bad)
    else:
        monkeypatch.setattr(RF, "_write_text", lambda path, header, data, *a: open(path, "w").write("EPC\nwrong\n"))
    with pytest.raises(RF.ReprintFileError, match=r"\(2\)\.csv"):
        build(job, [1, 9])
    assert reprints(job) == []
