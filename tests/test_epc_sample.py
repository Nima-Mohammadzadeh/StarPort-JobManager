"""Checking the last 5 of a printed sample's EPC against a job (epc_sample.py)."""
import pytest

UPC, START = "719195001340", 26000000001


@pytest.fixture
def S(jm):
    from jobmanager import epc_sample
    return epc_sample


def job(**k):
    return {"upc": UPC, "start_serial": START, "data_sheet": None, **k}


def test_a_standard_job_finds_the_serial(S):
    from jobmanager.output.generators import generate_epc
    ranges = [{"start": START, "end": START + 4999}, {"start": START + 90000, "end": START + 90009}]
    for serial in (START, START + 4999, START + 90005):
        epc = generate_epc(UPC, serial)
        assert S.find(job(), ranges, epc[-5:]) == serial and S.find(job(), ranges, epc) == serial
    for serial in (START - 1, START + 5000, START + 90010):
        assert S.find(job(), ranges, generate_epc(UPC, serial)[-5:]) is None
    assert S.find(job(), ranges, generate_epc("036000291452", START)) is None         # right serial, wrong UPC


def test_a_long_job_is_quick_and_exact(S):
    from jobmanager.output.generators import generate_epc
    r = [{"start": 1, "end": 3_000_000}]
    s = S.find(job(start_serial=1), r, generate_epc(UPC, 2_500_000))
    assert s == 2_500_000 and S.find(job(start_serial=1), r, generate_epc(UPC, 3_000_001)) is None


@pytest.mark.parametrize("sheet", ["cdo_seq", "venture_seq", "excelta_seq"])
def test_customer_sheets_that_count_up(S, sheet):
    from jobmanager.output.generators import SEQ_FORMATS
    assert sheet in SEQ_FORMATS
    epc, r = SEQ_FORMATS[sheet]["epc"], [{"start": 123450, "end": 123999}]
    j = job(upc=None, data_sheet=sheet, start_serial=123450)       # these customers' jobs have no UPC
    assert S.find(j, r, epc(123777)[-5:]) == 123777 and S.find(j, r, epc(123777)) == 123777 and S.find(j, r, epc(124000)[-5:]) is None


def test_which_jobs_have_epcs(S):
    assert S.has_epcs(job()) and S.has_epcs(job(upc=None, start_serial=None, data_sheet="go2_rand"))
    assert not S.has_epcs(job(upc=None)) and not S.has_epcs(job(start_serial=None))


def test_random_epcs_come_from_the_data_file(S):
    epcs = {"E2004" + "0" * 14 + "ABCDE"}
    assert S.in_file(epcs, "abcde") == "E2004" + "0" * 14 + "ABCDE" and S.in_file(epcs, "ABCDF") is None
