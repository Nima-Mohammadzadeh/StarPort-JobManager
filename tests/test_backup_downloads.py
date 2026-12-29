"""Backup zips hold the whole database, so no file route serves them and they can't be put inside the job folders."""
import os
import sqlite3


def sql(jm, text, *args):
    c = sqlite3.connect(jm.config.DB_PATH)
    try:
        out = c.execute(text, args).fetchall()
        c.commit()
        return out
    finally:
        c.close()


def browser(jm):
    return jm.app.app.test_client()


# ── backup files are never served (they hold the database) ──────────────────
def backup_folder(jm, path):
    sql(jm, "INSERT OR REPLACE INTO app_settings (key, value) VALUES ('backup_dir', ?)", str(path))


def test_backups_put_in_a_job_folder_cannot_be_downloaded(jm, tmp_path):
    c, job = browser(jm), jm.job(1)["job"]["id"]
    folder = tmp_path / "older job root" / "T1"            # a job folder outside today's job folders
    folder.mkdir(parents=True)
    sql(jm, "UPDATE jobs SET folder_path=? WHERE id=?", str(folder), job)
    assert c.post("/api/settings", json={"backup_dir": str(folder)}).status_code == 200
    r = c.post("/api/backups")
    assert r.status_code == 200, r.get_json()
    name = r.get_json()["file"]
    assert (folder / name).is_file()
    assert c.get(f"/api/jobs/{job}/file/{name}").status_code == 404
    for other in ("BACKUP_x.ZIP", "Failed_Backup_x.Zip", "failed_backup_x.zip", ".backup_x.zip.part"):
        (folder / other).write_bytes(b"PK")
        assert c.get(f"/api/jobs/{job}/file/{other}").status_code == 404, other
    (folder / "art.zip").write_bytes(b"PK")
    with c.get(f"/api/jobs/{job}/file/art.zip") as r:      # any other zip still downloads
        assert r.status_code == 200


def test_backup_folder_cannot_be_inside_the_job_folders(jm):
    c, job = browser(jm), jm.job(1)["job"]["id"]
    folder = sql(jm, "SELECT folder_path FROM jobs WHERE id=?", job)[0][0]
    for inside in (jm.customers, folder, os.path.join(folder, "new", "..", "Proof")):
        r = c.post("/api/settings", json={"backup_dir": str(inside)})
        assert r.status_code == 400 and "job folders" in r.get_json()["error"], inside
    stored = sql(jm, "SELECT value FROM app_settings WHERE key='backup_dir'")
    assert stored and "customers" not in os.path.relpath(stored[0][0], jm.root)       # nothing was saved
    assert c.post("/api/settings", json={"backup_dir": str(jm.customers) + " backups"}).status_code == 200   # beside it is fine
    backup_folder(jm, folder)                              # set before this was refused: other settings still save
    assert c.post("/api/settings", json={"backup_dir": folder, "default_overage_pct": 3}).status_code == 200


def test_backups_put_in_static_cannot_be_downloaded(jm):
    c = browser(jm)
    static = jm.app.app.static_folder
    assert os.path.realpath(static).startswith(os.path.realpath(jm.root))
    assert c.post("/api/settings", json={"backup_dir": static}).status_code == 200
    name = c.post("/api/backups").get_json()["file"]
    assert os.path.isfile(os.path.join(static, name))
    assert c.get(f"/static/{name}").status_code == 404
