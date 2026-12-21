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
    assert [(a["id"], a["kind"]) for a in d["areas"][:3]] == [("guide", "app"), ("jm", "app"), ("news", "app")]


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
    used -= {"team/removed", "team/overview"}  # team tips are made in the page from the database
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


# ── Handhelds, What's new, team tips, photos and feedback ──────────────────────
PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 64


def test_handheld_and_rewind_pages_link_to_their_help(jm):
    c = jm.app.app.test_client()
    pages = _pages(_help(jm))
    for url in ("/floor", "/rewind"):
        html = c.get(url).get_data(as_text=True)
        ids = re.findall(r'href="/help/m\?p=([^"]+)"', html)
        assert ids, f"{url} has no Help button"
        assert all(i in pages for i in ids)
    m = c.get("/help/m")
    assert m.status_code == 200 and b"/static/js/help_md.js" in m.data and b"{%" not in m.data
    js = c.get("/static/js/help_md.js")
    assert js.status_code == 200 and b"help-md:start" in js.data


def test_every_screen_has_a_help_button(jm):
    c = jm.app.app.test_client()
    html, js = c.get("/").get_data(as_text=True), c.get("/static/js/app.js").get_data(as_text=True)
    assert 'id="hdr-help"' in html and "'#help/guide/' + v" in js      # one "?" in the top bar follows the screen
    pages = _pages(_help(jm))
    for view in set(re.findall(r'data-view="(\w+)"', html)) - {"help"}:
        assert f"guide/{view}" in pages, f"no help page for the {view} screen"
    for page in re.findall(r'class="help-q"[^>]*href="#help/([^"]+)"', html):
        assert page in pages


def test_whats_new_comes_from_the_changelog(jm):
    news = next(a for a in _help(jm)["areas"] if a["id"] == "news")
    assert news["pages"], "no versions read from CHANGELOG.md"
    assert all(p["id"].startswith("news/") for p in news["pages"])
    assert any(re.match(r"news/\d+\.\d+\.\d+$", p["id"]) for p in news["pages"])


def _post(c, url, **body):
    return c.post(url, json=body)


def test_team_tips_keep_every_version_and_can_be_put_back(jm):
    c = jm.app.app.test_client()
    assert _post(c, "/api/help/tips", title="x", body="y").status_code == 400  # name is required
    assert _post(c, "/api/help/tips", title="", body="y", name="Lan").status_code == 400
    r = _post(c, "/api/help/tips", title="Station 106-507", body="Feeds two labels after a ribbon change.",
              page_id="5.3", name="Lan").get_json()
    tid = r["id"]
    tips = _help(jm)["tips"]
    assert [(t["id"], t["page_id"], t["created_by"]) for t in tips] == [(tid, "5.3", "Lan")]

    assert _post(c, f"/api/help/tips/{tid}", title="Station 106-507", body="Re-calibrate after a ribbon change.",
                 page_id="5.3", name="Cash").status_code == 200
    hist = c.get(f"/api/help/tips/{tid}/history").get_json()["versions"]
    assert [h["body"] for h in hist] == ["Feeds two labels after a ribbon change."]

    assert _post(c, f"/api/help/tips/{tid}/restore", history_id=hist[0]["id"], name="Lan").status_code == 200
    assert _help(jm)["tips"][0]["body"] == "Feeds two labels after a ribbon change."
    assert len(c.get(f"/api/help/tips/{tid}/history").get_json()["versions"]) == 2  # nothing lost

    assert _post(c, f"/api/help/tips/{tid}/remove", name="Lan").status_code == 200
    assert _help(jm)["tips"] == []
    assert [t["id"] for t in c.get("/api/help/tips/removed").get_json()["tips"]] == [tid]
    assert _post(c, f"/api/help/tips/{tid}", title="a", body="b", name="Lan").status_code == 400  # removed: no edits
    assert _post(c, f"/api/help/tips/{tid}/put-back", name="Ram").status_code == 200
    assert [t["id"] for t in _help(jm)["tips"]] == [tid]


def test_photos_are_checked_and_served(jm):
    c = jm.app.app.test_client()
    def up(data, name="Lan", fn="a.png"):
        import io
        return c.post("/api/help/photos", data={"file": (io.BytesIO(data), fn), "name": name},
                      content_type="multipart/form-data")
    assert up(b"<svg onload=alert(1)>", fn="a.svg").status_code == 400  # only real pictures
    assert up(PNG, name="").status_code == 400
    assert up(b"\x89PNG\r\n\x1a\n" + b"0" * (5 * 1024 * 1024)).status_code == 400  # over 5 MB
    r = up(PNG)
    assert r.status_code == 200
    img = c.get(f"/help/upload/{r.get_json()['id']}")
    assert img.status_code == 200 and img.data == PNG and img.mimetype == "image/png"
    assert img.headers["X-Content-Type-Options"] == "nosniff"
    assert c.get("/help/upload/999").status_code == 404


def test_page_feedback_lists_worst_pages_first_until_read(jm):
    c = jm.app.app.test_client()
    assert _post(c, "/api/help/feedback", page_id="", helpful=True).status_code == 400
    _post(c, "/api/help/feedback", page_id="9.2", helpful=True)
    _post(c, "/api/help/feedback", page_id="jm/server", helpful=False, note="Didn't say which PC", name="Sowmya")
    _post(c, "/api/help/feedback", page_id="jm/server", helpful=False)
    pages = c.get("/api/help/feedback").get_json()["pages"]
    assert [(p["page_id"], p["yes"], p["no"]) for p in pages] == [("jm/server", 0, 2), ("9.2", 1, 0)]
    assert pages[0]["notes"][0]["note"] == "Didn't say which PC"
    assert _post(c, "/api/help/feedback/done", page_id="jm/server", name="").status_code == 400
    assert _post(c, "/api/help/feedback/done", page_id="jm/server", name="Nima").status_code == 200
    assert [p["page_id"] for p in c.get("/api/help/feedback").get_json()["pages"]] == ["9.2"]
