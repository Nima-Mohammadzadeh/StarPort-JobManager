"""The hidden break-room game: present on the main page, behind a blank button in Settings."""
import re


def test_hidden_game_is_on_the_page_behind_a_blank_settings_button(jm):
    html = jm.app.app.test_client().get("/").get_data(as_text=True)
    nav = html[html.index('id="set-nav"'):html.index("</nav>", html.index('id="set-nav"'))]
    btn = re.search(r'<button class="egg-btn"[^>]*>(.*?)</button>', nav, re.S)
    assert btn, "the hidden button lives in the Settings section list"
    assert btn.group(1).strip() == "", "the button has no text"
    assert 'onclick="arcadeKnock()"' in btn.group(0)
    assert 'id="ov-arcade"' in html and 'id="arcade-cv"' in html
    # blends into every theme: transparent, no border, no hover look
    css = html[html.index("#set-nav .egg-btn"):]
    css = css[:css.index("}")]
    for rule in ("background:transparent", "color:transparent", "border:0", "box-shadow:none"):
        assert rule in css
    # works offline: no outside scripts, fonts or images
    block = html[html.index("Break-room easter egg") if "Break-room easter egg" in html else html.index('id="ov-arcade"'):]
    assert "http://" not in block and "https://" not in block


def test_leaderboard_keeps_the_shared_top_five(jm):
    cl = jm.app.app.test_client()
    assert cl.get("/api/arcade/scores").get_json()["scores"] == []
    for name, sc in [("Brett", 12), ("Nima", 30), ("Lan", 5), ("Cash", 18), ("Ram", 9)]:
        r = cl.post("/api/arcade/scores", json={"name": name, "score": sc})
        assert r.status_code == 200, r.get_json()
    # board full: a score that doesn't beat 5th place is refused
    r = cl.post("/api/arcade/scores", json={"name": "Sowmya", "score": 5})
    assert r.status_code == 409
    r = cl.post("/api/arcade/scores", json={"name": "  Sowmya   K  ", "score": 21})
    d = r.get_json()
    assert d["success"] and d["rank"] == 2
    board = cl.get("/api/arcade/scores").get_json()["scores"]
    assert [(x["name"], x["score"]) for x in board] == [
        ("Nima", 30), ("Sowmya K", 21), ("Cash", 18), ("Brett", 12), ("Ram", 9)]


def test_leaderboard_refuses_bad_entries(jm):
    cl = jm.app.app.test_client()
    assert cl.post("/api/arcade/scores", json={"name": "", "score": 4}).status_code == 400
    assert cl.post("/api/arcade/scores", json={"name": "A", "score": 0}).status_code == 400
    assert cl.post("/api/arcade/scores", json={"name": "A", "score": 9999}).status_code == 400
    assert cl.post("/api/arcade/scores", json={"name": "A", "score": "x"}).status_code == 400
    r = cl.post("/api/arcade/scores", json={"name": "N" * 40, "score": 3}).get_json()
    assert r["scores"][0]["name"] == "N" * 16
