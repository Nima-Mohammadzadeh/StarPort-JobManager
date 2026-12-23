"""The names offered for "Your name"."""


def test_name_list_leaves_out_the_app_itself(jm):
    """Names offered for "Your name" are people: the app's own "System" and "Import" entries are not."""
    with jm.app.DB.connect() as conn:
        for who in ("Priya", "System", "Import", "Sam"):
            jm.app.log_activity(conn, "note", None, "x", who)
        conn.commit()
    names = jm.app.app.test_client().get("/api/meta").get_json()["names"]
    assert set(names) == {"Priya", "Sam"}
