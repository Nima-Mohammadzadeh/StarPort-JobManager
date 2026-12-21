"""Help: the Master Work Instructions and Job Manager fixes, served from help/."""
import re


def _help(jm):
    r = jm.app.app.test_client().get("/api/help")
    assert r.status_code == 200
    return r.get_json()


def _pages(d):
    return {p["id"]: p for a in d["areas"] for p in a["pages"]}


def test_every_section_of_the_work_instructions_is_an_area(jm):
    d = _help(jm)
    wi = [a for a in d["areas"] if a["kind"] == "wi"]
    assert [a["num"] for a in wi] == [str(n) for n in range(1, 12)]
    assert d["source"]["revision"] and d["source"]["pdf"]
    # the Job Manager guide and fixes come first, so they're easy to find
    assert [(a["id"], a["kind"]) for a in d["areas"][:2]] == [("guide", "app"), ("jm", "app")]


def test_every_work_instruction_in_the_index_has_its_own_page_and_who(jm):
    d = _help(jm)
    pages = _pages(d)
    index = pages["1"]["md"]
    listed = re.findall(r"^\| WI-ENC-(\d{3}) \|", index, re.M)
    assert len(listed) >= 30
    for n in listed:
        hits = [p for p in pages.values() if p["wi"] == n]
        assert len(hits) == 1, f"WI-ENC-{n} should be exactly one page"
        assert hits[0]["who"], f"WI-ENC-{n} has no Who"
        assert hits[0]["id"] == f"{n[0]}.{int(n[1:])}", "WI-ENC-503 is section 5.3"


def test_every_cross_reference_points_at_a_page(jm):
    pages = _pages(_help(jm))
    wis = {p["wi"] for p in pages.values() if p["wi"]}
    for p in pages.values():
        for n in re.findall(r"WI-ENC-(\d{3})", p["md"]):
            assert n in wis, f"{p['id']} mentions WI-ENC-{n}, which has no page"
        for target in re.findall(r"\(#help/([^)]+)\)", p["md"]):
            assert target in pages, f"{p['id']} links to missing page {target}"


def test_app_links_to_help_pages_that_exist(jm):
    pages = _pages(_help(jm))
    html = jm.app.app.test_client().get("/").get_data(as_text=True)
    used = set(re.findall(r"helpLink\('([^']+)'", html)) | set(re.findall(r'href="#help/([^"$]+)"', html))
    for ids in re.findall(r"helpLinkList\(\[([^\]]+)\]\)", html):
        used.update(re.findall(r"'([^']+)'", ids))
    assert used, "the app should link to some Help pages"
    for pid in used:
        assert pid in pages, f"the app links to missing Help page {pid}"


def test_help_is_in_the_menu_and_works_offline(jm):
    html = jm.app.app.test_client().get("/").get_data(as_text=True)
    assert 'data-view="help"' in html and 'id="v-help"' in html and 'id="q-help"' in html


def test_pictures_and_pdf_are_served_and_nothing_else(jm):
    cl = jm.app.app.test_client()
    md = "\n".join(p["md"] for p in _pages(_help(jm)).values())
    for name in re.findall(r"!\[[^\]]*\]\(img/([\w.-]+)\)", md):
        r = cl.get(f"/help/img/{name}")
        assert r.status_code == 200 and r.mimetype.startswith("image/")
    r = cl.get("/help/work-instructions.pdf")
    assert r.status_code == 200 and r.data[:5] == b"%PDF-"
    for bad in ("..%2Fapp.py", "../app.py", "app.py", "%2E%2E%2Fconfig.ini", "x.png"):
        assert cl.get(f"/help/img/{bad}").status_code == 404


def test_pages_are_reread_when_a_file_changes(jm):
    import os, time
    d1 = _help(jm)
    path = os.path.join(jm.root, "help", "app", "jm.md")
    with open(path, "a", encoding="utf-8") as fh:
        fh.write("\n### New problem {#new-one}\n\nDo this.\n")
    st = os.stat(path)
    os.utime(path, (st.st_atime, st.st_mtime + 5))
    pages = _pages(_help(jm))
    assert pages["jm/new-one"]["title"] == "New problem"
    assert len(pages) == len(_pages(d1)) + 1
