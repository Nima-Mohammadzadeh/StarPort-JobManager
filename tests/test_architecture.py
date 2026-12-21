"""The module layout (docs/architecture.md) and the fixes made while splitting app.py."""
import ast
import os
import threading

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _imports(path):
    tree = ast.parse(open(path, encoding="utf-8").read())
    out = set()
    for n in ast.walk(tree):
        if isinstance(n, ast.ImportFrom) and n.module:
            out.add(n.module)
        elif isinstance(n, ast.Import):
            out.update(a.name for a in n.names)
    return out


def _modules(pkg):
    d = os.path.join(ROOT, pkg)
    return [os.path.join(d, f) for f in sorted(os.listdir(d)) if f.endswith(".py")]


def test_services_never_import_routes_or_app():
    for p in _modules("services"):
        bad = {m for m in _imports(p) if m == "app" or m.split(".")[0] == "routes"}
        assert not bad, f"{os.path.basename(p)} imports {bad}: services/ must not depend on routes/ or app.py"


def test_routes_never_import_each_other_or_app():
    for p in _modules("routes"):
        if p.endswith("__init__.py"):
            continue
        bad = {m for m in _imports(p) if m == "app" or (m.startswith("routes.") and m != "routes.common")}
        assert not bad, f"{os.path.basename(p)} imports {bad}: shared code belongs in services/ or routes/common.py"


def test_app_py_has_no_routes_of_its_own():
    src = open(os.path.join(ROOT, "app.py"), encoding="utf-8").read()
    assert "@app.route" not in src, "add new routes to a blueprint in routes/, not app.py"


@pytest.mark.parametrize("page", ["rewind", "floor"])
def test_handheld_pages_links_and_signs_still_answer(jm, page):
    c = jm.app.app.test_client()
    assert c.get(f"/{page}").status_code == 200
    link = c.get(f"/api/{page}/link").get_json()
    assert link["url"].endswith(f"/{page}")
    sign = c.get(f"/{page}/qr").get_data(as_text=True)
    assert page.upper() in sign
    assert c.get(f"/{page}/qr.svg").status_code in (200, 501)      # 501 only when segno isn't installed


@pytest.mark.parametrize("key,bad", [("backup_interval_hours", "abc"), ("backup_interval_hours", "2.5"),
                                      ("backup_keep", "lots"), ("auto_archive_hours", "")])
def test_a_bad_number_in_settings_never_breaks_the_app(jm, key, bad):
    c = jm.app.app.test_client()
    with jm.db.connect() as conn:                        # as an older version could have stored it
        conn.execute("INSERT OR REPLACE INTO app_settings (key, value) VALUES (?, ?)", (key, bad))
        conn.commit()
    assert c.get("/api/meta").status_code == 200
    assert c.get("/api/stamp").status_code == 200
    r = c.post("/api/settings", json={key: bad})
    assert r.status_code == 200
    assert isinstance(r.get_json()["settings"][key], int)


def test_settings_numbers_are_kept_in_range(jm):
    c = jm.app.app.test_client()
    s = c.post("/api/settings", json={"backup_interval_hours": "3", "backup_keep": 0,
                                      "auto_archive_hours": 99999}).get_json()["settings"]
    assert (s["backup_interval_hours"], s["backup_keep"], s["auto_archive_hours"]) == (3, 1, 8760)


def test_settings_must_be_an_object(jm):
    assert jm.app.app.test_client().post("/api/settings", json=["x"]).status_code == 400


def test_template_syncs_never_run_at_the_same_time(jm, monkeypatch):
    lib = __import__("services.template_library", fromlist=["x"])
    inside, most, guard = [0], [0], threading.Lock()
    real = lib._sync_templates

    def slow():
        with guard:
            inside[0] += 1; most[0] = max(most[0], inside[0])
        try:
            import time; time.sleep(0.05)
            return real()
        finally:
            with guard:
                inside[0] -= 1
    monkeypatch.setattr(lib, "_sync_templates", slow)
    ts = [threading.Thread(target=lib.sync_templates) for _ in range(4)]
    [t.start() for t in ts]; [t.join() for t in ts]
    assert most[0] == 1


def test_job_search_matches_every_word(jm):
    jm.job(1); jm.job(2, ticket="ZZ-77")
    c = jm.app.app.test_client()
    assert [j["job_ticket"] for j in c.get("/api/jobs?q=ZZ 77").get_json()["jobs"]] == ["ZZ-77"]
    assert len(c.get("/api/jobs?q=Acme").get_json()["jobs"]) == 2
