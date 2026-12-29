"""Customer page: one customer's jobs, proofs, templates and data sheets, and nobody else's."""


def sql(jm, query, args=()):
    conn = jm.app.get_db()
    try:
        cur = conn.execute(query, args)
        conn.commit()
        return cur.lastrowid
    finally:
        conn.close()


def page(jm, name, **more):
    r = jm.app.app.test_client().get("/api/customer", query_string={"name": name, **more})
    assert r.status_code == 200, r.get_json()
    return r.get_json()


def job(jm, n, customer, status="Pending", **cols):
    jid = jm.job(n)["job"]["id"]
    cols = {"customer": customer, "status": status, **cols}
    sql(jm, f"UPDATE jobs SET {', '.join(k + '=?' for k in cols)} WHERE id=?", (*cols.values(), jid))
    return jid


def proof(jm, n, customer, item):
    pid = sql(jm, "INSERT INTO proofs (customer, kind, item, created_at, updated_at) VALUES (?, 'upc', ?, ?, ?)",
              (customer, item, f"2026-11-{n:02d} 10:00:00", f"2026-11-{n:02d} 10:00:00"))
    sql(jm, "INSERT INTO proof_versions (proof_id, n, pf_number, state, source, created_at) VALUES (?, 1, ?, 'awaiting', 'upload', '2026-11-01 10:00:00')",
        (pid, f"PF-{pid}"))
    return pid


def template(jm, name, folder=""):
    return sql(jm, "INSERT INTO btw_templates (name, file_path, active, file_mtime, created_at, updated_at) VALUES (?, ?, 1, '2026-10-01 09:00', '', '')",
               (name, "/".join(x for x in (jm.app._tpl_root(), folder, name + ".btw") if x)))


def test_open_and_past_jobs_are_theirs_only(jm):
    a, b = job(jm, 1, "Acme Apparel"), job(jm, 2, "Acme Apparel", "On Hold")
    done = job(jm, 3, "Acme Apparel", "Complete", completed_at="2026-10-02 10:00:00")
    gone = job(jm, 4, "Acme Apparel", "In Progress", archived_at="2026-11-02 10:00:00")
    job(jm, 5, "Acme Outdoor")
    d = page(jm, "Acme Apparel")
    assert {j["id"] for j in d["open"]} == {a, b}
    assert [j["id"] for j in d["past"]] == [gone, done] and d["past_total"] == 2 and d["last"].startswith("2026-11-02")
    assert d["open"][0]["roll_total"] == 3 and "hold" in d["open"][0]


def test_spellings_of_one_name_are_one_customer(jm):
    for n, who in enumerate(["Acme Apparel", "Acme Apparel", "ACME apparel, Inc."], 1):
        job(jm, n, who)
    d = page(jm, "acme  apparel")
    assert d["name"] == "Acme Apparel" and d["also"] == ["ACME apparel, Inc."] and len(d["open"]) == 3


def test_names_of_only_signs_are_not_mixed_up(jm):
    job(jm, 1, "???"); job(jm, 2, "Acme")
    assert len(page(jm, "???")["open"]) == 1 and len(page(jm, "Acme")["open"]) == 1
    assert page(jm, "!!!")["open"] == []


def test_past_jobs_come_a_few_at_a_time(jm):
    for n in range(12):
        job(jm, n, "Acme", "Complete", completed_at=f"2026-10-{n + 1:02d} 10:00:00")
    d = page(jm, "Acme")
    assert len(d["past"]) == 10 and d["past_total"] == 12 and d["past"][0]["completed_at"].startswith("2026-10-12")
    assert len(page(jm, "Acme", past=60)["past"]) == 12


def test_proofs_include_the_ones_their_jobs_use(jm):
    job(jm, 1, "Acme"); job(jm, 2, "Acme"); chosen = proof(jm, 1, "Brand House", "Tag 7")
    job(jm, 3, "Acme", proof_id=chosen)
    own = proof(jm, 2, "ACME", jm.upc(1))
    proof(jm, 3, "Brand House", jm.upc(1))              # they have their own for this UPC
    other = proof(jm, 4, "Brand House", jm.upc(2))      # they have none for this one, so this is what the job uses
    proof(jm, 5, "Brand House", jm.upc(9))
    d = page(jm, "Acme")
    assert {p["id"]: p["filed_under"] for p in d["proofs"]} == {own: None, chosen: "Brand House", other: "Brand House"}
    assert d["proofs"][0]["id"] == other                # last changed first
    assert {p["id"] for p in page(jm, "Brand House")["proofs"]} >= {chosen, other} and page(jm, "Brand House")["open"] == []


def test_templates_by_name_folder_and_use(jm):
    mine = {template(jm, "Bayer - 012345678905"), template(jm, "Bayer_NoUPC_1.764x0.719"), template(jm, "JOB-0104 - Bayer - tag"),
            template(jm, "care label", folder="Bayer"), template(jm, "Generic 2x1")}
    template(jm, "Bayer Monsanto_NoUPC_2x1"); template(jm, "Bayerische_NoUPC_2x1"); template(jm, "Tag for Bayer")
    job(jm, 1, "Bayer", template_path="Z:\\x\\Print\\JOB-0001 - Generic 2x1.btw"); job(jm, 2, "Bayer Monsanto")
    d = page(jm, "Bayer")
    assert {t["id"] for t in d["templates"]} == mine
    assert {t["name"]: t["their_jobs"] for t in d["templates"]}["Generic 2x1"] == 1
    assert [t["name"] for t in page(jm, "Bayer Monsanto")["templates"]] == ["Bayer Monsanto_NoUPC_2x1"]


def test_data_sheet_shows_the_next_label_and_takes_no_number(jm):
    before = jm.SHEETS.next_start("cdo_seq")
    d = page(jm, "cdo")
    assert [s["key"] for s in d["sheets"]] == ["cdo_seq"] and d["sheets"][0]["next_serial"] == before and d["sheets"][0]["columns"]
    assert jm.SHEETS.next_start("cdo_seq") == before
    assert page(jm, "GO2")["sheets"][0]["columns"] == [] and page(jm, "Acme")["sheets"] == []


def test_a_customer_with_nothing_and_no_name(jm):
    d = page(jm, "Nobody")
    assert d["name"] == "Nobody" and not (d["open"] or d["past"] or d["proofs"] or d["templates"] or d["sheets"])
    assert jm.app.app.test_client().get("/api/customer").status_code == 400


def test_customer_names_compare_without_company_endings(jm):
    lib = jm.app.PLIB
    assert lib.customer_key("Acme, Inc.") == lib.customer_key("ACME") == "acme" and lib.customer_key("Co") == "co"
