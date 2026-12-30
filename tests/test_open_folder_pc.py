"""The host remembers which PCs have the Open folder setup, so another browser or window on the same PC isn't asked again."""


def _get(client, ip):
    return client.get("/api/helper/this-pc", environ_overrides={"REMOTE_ADDR": ip}).get_json()["on"]


def _set(client, ip, on):
    return client.post("/api/helper/this-pc", json={"on": on}, environ_overrides={"REMOTE_ADDR": ip})


def test_each_pc_is_remembered_on_its_own(jm):
    c = jm.app.app.test_client()
    assert _get(c, "10.0.0.5") is None                  # never answered
    assert _set(c, "10.0.0.5", True).status_code == 200
    assert _get(c, "10.0.0.5") is True
    assert _get(c, "10.0.0.6") is None


def test_turned_off_is_remembered_too(jm):
    c = jm.app.app.test_client()
    _set(c, "10.0.0.5", True)
    _set(c, "10.0.0.5", False)
    assert _get(c, "10.0.0.5") is False                 # not None: an old browser must not switch it back on


def test_only_true_or_false_is_saved(jm):
    c = jm.app.app.test_client()
    assert _set(c, "10.0.0.5", "yes").status_code == 400
    assert _get(c, "10.0.0.5") is None
