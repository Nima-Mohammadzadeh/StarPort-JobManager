"""Each person's own theme, filters and list layout, kept on the host so they follow the name to any PC."""
import pytest

URL = "/api/person-settings"


@pytest.fixture
def api(jm):
    return jm.app.app.test_client()


def save(api, name, **changes):
    return api.post(URL, json={"name": name, "changes": changes})


def read(api, name):
    return api.get(URL, query_string={"name": name}).get_json()["settings"]


def test_settings_follow_the_name_to_another_pc(api):
    assert read(api, "Priya") is None                               # someone new
    assert save(api, "Priya", **{"jm-theme": "dark", "jm_group": "due"}).status_code == 200
    assert read(api, " PRIYA ") == {"jm-theme": "dark", "jm_group": "due"}
    assert read(api, "Sam") is None


def test_only_the_changes_are_taken_in(api):
    save(api, "Sam", jm_group="due", jm_density="roomy")            # one PC
    save(api, "Sam", jm_group="status")                             # another
    save(api, "Sam", jm_density=None)                               # back to usual
    assert read(api, "Sam") == {"jm_group": "status"}


@pytest.mark.parametrize("name", ["", "   ", None, 5, "x" * 41])
def test_a_name_is_needed(api, name):
    assert api.post(URL, json={"name": name, "changes": {}}).status_code == 400


@pytest.mark.parametrize("changes", [None, [], "x", {"jm_group": 5}, {"other": "x"}, {"jm_group": "x" * 20_001},
                                     {f"jm_{chr(97 + i // 26)}{chr(97 + i % 26)}": "x" for i in range(61)}])
def test_only_settings_are_kept(api, changes):
    assert api.post(URL, json={"name": "Sam", "changes": changes}).status_code == 400
    assert read(api, "Sam") is None


def test_it_does_not_look_like_a_change_to_the_jobs(api):
    before = api.get("/api/stamp").get_json()["stamp"]
    save(api, "Sam", jm_group="due")
    assert api.get("/api/stamp").get_json()["stamp"] == before
