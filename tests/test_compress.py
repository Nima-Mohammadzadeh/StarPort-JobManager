"""Pages and lists go out gzip-compressed to a browser that takes it; files and small answers are left alone."""
import gzip
import json

GZIP = {"Accept-Encoding": "gzip, deflate"}


def test_the_jobs_page_and_the_job_list_are_compressed(jm):
    for n in range(1, 9):
        jm.job(n)
    c = jm.app.app.test_client()
    for url in ("/", "/floor", "/rewind", "/api/jobs", "/api/meta"):
        plain, packed = c.get(url), c.get(url, headers=GZIP)
        assert plain.status_code == packed.status_code == 200, url
        assert "Content-Encoding" not in plain.headers and packed.headers["Content-Encoding"] == "gzip", url
        assert "Accept-Encoding" in plain.headers["Vary"] and "Accept-Encoding" in packed.headers["Vary"], url
        assert int(packed.headers["Content-Length"]) == len(packed.data) < len(plain.data) / 2, url
        if url.startswith("/api/"):
            assert json.loads(gzip.decompress(packed.data)) == plain.get_json(), url
        else:
            assert gzip.decompress(packed.data) == plain.data, url


def test_small_answers_errors_and_files_are_left_as_they_are(jm):
    jm.job(1)
    c = jm.app.app.test_client()
    for url in ("/api/stamp",                                  # too small to gain anything
                "/api/jobs/999",                               # an error
                "/static/proofs/qr.js",                        # a file: the browser keeps its copy and asks "changed?"
                "/api/archive/export.csv"):                    # a download
        r = c.get(url, headers=GZIP)
        if url == "/api/stamp":
            assert len(r.data) < 1024
        assert "Content-Encoding" not in r.headers, url
    assert c.get("/static/proofs/qr.js", headers=GZIP).data == c.get("/static/proofs/qr.js").data


def test_a_browser_that_refuses_gzip_gets_plain_text(jm):
    c = jm.app.app.test_client()
    r = c.get("/", headers={"Accept-Encoding": "gzip;q=0, identity"})
    assert "Content-Encoding" not in r.headers and r.data.startswith(b"<!DOCTYPE html>")


def test_a_saved_change_still_answers_in_full(jm):
    jid = jm.job(1)["job"]["id"]
    c = jm.app.app.test_client()
    r = c.patch(f"/api/jobs/{jid}", json={"notes": "x" * 3000}, headers=GZIP)
    assert r.status_code == 200 and r.headers["Content-Encoding"] == "gzip"
    assert json.loads(gzip.decompress(r.data))["job"]["notes"] == "x" * 3000
