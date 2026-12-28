"""Activity says which entries this browser tab made, so the screen only announces other people's changes."""


def test_activity_marks_the_entries_this_tab_made(jm):
    jm.job(1)
    c = jm.app.app.test_client()
    job = c.get("/api/jobs").get_json()["jobs"][0]["id"]
    c.post("/api/priority", json={"action": "add", "job_id": job}, headers={"X-Client": "tab-a"})
    c.post("/api/priority", json={"action": "remove", "job_id": job})

    def mine(client):
        headers = {"X-Client": client} if client else {}
        return [i["mine"] for i in c.get("/api/activity?limit=2", headers=headers).get_json()["items"]]

    assert mine("tab-a") == [False, True]
    assert mine("tab-b") == [False, False]
    assert mine(None) == [False, False]      # nothing is "mine" for a caller that sends no id
