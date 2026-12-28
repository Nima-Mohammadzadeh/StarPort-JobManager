"""Help: how-tos and fixes, served from help/."""
import re


def _help(jm):
    r = jm.app.app.test_client().get("/api/help")
    assert r.status_code == 200
    return r.get_json()


def _pages(d):
    return {p["id"]: p for a in d["areas"] for p in a["pages"]}


def test_job_manager_pages_come_first(jm):
    d = _help(jm)
    assert [a["id"] for a in d["areas"]] == ["guide", "jm", "news"]


def test_links_between_pages_point_at_pages(jm):
    pages = _pages(_help(jm))
    for p in pages.values():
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


def test_help_files_are_not_served_from_outside(jm):
    cl = jm.app.app.test_client()
    for bad in ("..%2Fapp.py", "../app.py", "app.py", "%2E%2E%2Fconfig.ini", "x.png"):
        assert cl.get(f"/help/img/{bad}").status_code == 404
    assert cl.get("/help/work-instructions.pdf").status_code == 404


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
    assert m.status_code == 200 and b"help-md:start" in m.data and b"{%" not in m.data


def test_every_screen_has_a_help_button(jm):
    html = jm.app.app.test_client().get("/").get_data(as_text=True)
    screens = re.findall(r'<section class="view[^"]*" id="v-([a-z]+)">', html)
    menu = set(re.findall(r'data-view="([a-z]+)"', html)) | {"proofbuilder"}
    assert menu <= set(screens)
    for name in menu - {"help"}:
        start = html.index(f'id="v-{name}"')
        end = html.find('<section class="view', start)
        assert 'class="help-q"' in html[start:end if end > 0 else None], f"the {name} screen has no Help button"


def test_no_two_help_pages_share_an_address(jm):
    ids = [p["id"] for a in _help(jm)["areas"] for p in a["pages"]]
    assert sorted(ids) == sorted(set(ids))


def test_help_says_what_every_ready_check_and_setting_is(jm):
    """A new check or Settings section needs a line in Help."""
    from jobmanager import ready
    pages = _pages(_help(jm))
    for _, title, *_ in ready.LINES:
        assert f"| {title} |" in pages["guide/ready"]["md"]
    html = jm.app.app.test_client().get("/").get_data(as_text=True)
    sections = re.findall(r'<button data-sec="[a-z]+"[^>]*>([^<]+)</button>', html)
    assert len(sections) >= 9
    for name in sections:
        assert f"| {name} |" in pages["guide/settings"]["md"], f"Help doesn't mention Settings > {name}"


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
              page_id="guide/rolls", name="Lan").get_json()
    tid = r["id"]
    tips = _help(jm)["tips"]
    assert [(t["id"], t["page_id"], t["created_by"]) for t in tips] == [(tid, "guide/rolls", "Lan")]

    assert _post(c, f"/api/help/tips/{tid}", title="Station 106-507", body="Re-calibrate after a ribbon change.",
                 page_id="guide/rolls", name="Cash").status_code == 200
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
    _post(c, "/api/help/feedback", page_id="guide/jobs", helpful=True)
    _post(c, "/api/help/feedback", page_id="jm/server", helpful=False, note="Didn't say which PC", name="Sowmya")
    _post(c, "/api/help/feedback", page_id="jm/server", helpful=False)
    pages = c.get("/api/help/feedback").get_json()["pages"]
    assert [(p["page_id"], p["yes"], p["no"]) for p in pages] == [("jm/server", 0, 2), ("guide/jobs", 1, 0)]
    assert pages[0]["notes"][0]["note"] == "Didn't say which PC"
    assert _post(c, "/api/help/feedback/done", page_id="jm/server", name="").status_code == 400
    assert _post(c, "/api/help/feedback/done", page_id="jm/server", name="Nima").status_code == 200
    assert [p["page_id"] for p in c.get("/api/help/feedback").get_json()["pages"]] == ["guide/jobs"]


def test_a_page_name_can_not_carry_script(jm):
    """Page feedback once put the sent page name inside a button's script, so a made-up one could run on the Lead's PC."""
    c = jm.app.app.test_client()
    for bad in ("');alert(1);//", "<img src=x>", 'a" onclick="x', "guide/jobs\n", "../x y"):
        assert _post(c, "/api/help/feedback", page_id=bad, helpful=False).status_code == (200 if bad.strip() == "guide/jobs" else 400)
        r = _post(c, "/api/help/tips", title="t", body="b", page_id=bad, name="Lan")
        assert r.status_code == (200 if bad.strip() == "guide/jobs" else 400)
    assert [p["page_id"] for p in c.get("/api/help/feedback").get_json()["pages"]] == ["guide/jobs"]
    assert _post(c, "/api/help/feedback", page_id="news/3.10.0", helpful=True).status_code == 200
    html = c.get("/").get_data(as_text=True)
    assert "helpFeedbackDone('${" not in html          # an answer saved before this check is still safe to show
