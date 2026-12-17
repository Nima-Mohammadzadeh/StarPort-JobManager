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
