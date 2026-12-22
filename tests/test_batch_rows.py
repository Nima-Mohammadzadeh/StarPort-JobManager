"""Batch add makes a job the way New job does: the default overage, and the customer's own data sheet."""
import pytest


@pytest.fixture
def batch(jm):
    c = jm.app.app.test_client()

    def go(**row):
        r = c.post("/api/jobs/batch", json={"jobs": [{"title": "Tag", "job_ticket": "B1", "quantity": "100", "lpr": "50", "overage_pct": "", **row}]})
        res = r.get_json()["results"][0]
        with jm.db.connect() as conn:
            j = conn.execute("SELECT * FROM jobs ORDER BY id DESC LIMIT 1").fetchone()
        return res, dict(j) if j else None
    go.settings = lambda **s: c.post("/api/settings", json=s)
    return go


def test_a_blank_overage_takes_the_default_from_settings(jm, batch):
    batch.settings(default_overage_pct=5)
    res, j = batch(customer="Acme", upc=jm.upc(1))
    assert res["ok"] and j["overage_pct"] == 5


def test_a_typed_zero_overage_stays_zero(jm, batch):
    batch.settings(default_overage_pct=5)
    assert batch(customer="Acme", upc=jm.upc(1), overage_pct="0")[1]["overage_pct"] == 0


def test_no_default_means_no_overage(jm, batch):
    assert batch(customer="Acme", upc=jm.upc(1))[1]["overage_pct"] == 0


@pytest.mark.parametrize("typed,customer,sheet", [("go2", "GO2", "go2_rand"), ("CDO", "CDO", "cdo_seq")])
def test_a_customer_with_a_data_sheet_gets_it(jm, batch, typed, customer, sheet):
    res, j = batch(customer=typed, job_type="special")
    assert res["ok"], res
    assert (j["customer"], j["data_sheet"]) == (customer, sheet)


def test_cdo_rows_never_share_a_number(jm, batch):
    a = batch(customer="CDO")[1]
    b = batch(customer="CDO", job_ticket="B2")[1]
    assert b["start_serial"] >= a["start_serial"] + 100


def test_a_data_sheet_row_without_a_quantity_is_refused_and_makes_nothing(jm, batch):
    res, j = batch(customer="GO2", quantity="")
    assert not res["ok"] and "Quantity" in res["error"] and j is None


def test_rows_with_a_upc_or_another_customer_get_no_data_sheet(jm, batch):
    assert batch(customer="GO2", upc=jm.upc(1))[1]["data_sheet"] is None
    assert batch(customer="Acme", job_ticket="B2")[1]["data_sheet"] is None
