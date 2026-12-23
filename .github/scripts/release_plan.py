"""
release_plan.py: does main hold a version that hasn't been tagged yet?
Run by .github/workflows/release.yml. Writes needed, tag and commit to $GITHUB_OUTPUT, and the notes to release-notes.md.
"""
import os
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, ROOT)
import update  # noqa: E402  (the updater's own reading of versions and changelogs)


def plan(root):
    def git(*args):
        return subprocess.run(["git", "-C", root, *args], check=True, capture_output=True, text=True).stdout.strip()

    with open(os.path.join(root, "VERSION"), encoding="utf-8") as fh:
        version = fh.read().strip()
    if not update.parse_version(version):
        raise SystemExit(f"VERSION is not X.Y.Z: {version!r}")
    released = [t for t in git("tag", "-l").split() if update.parse_version(t)]
    if update.parse_version(version) in map(update.parse_version, released):
        return {"needed": False, "tag": f"v{version}", "commit": "", "notes": ""}
    newest = max(released, key=update.parse_version, default="0.0.0")
    if update.parse_version(version) < update.parse_version(newest):
        raise SystemExit(f"VERSION {version} is older than the newest tag {newest}. Nothing was tagged.")
    commit = git("log", "-1", "--first-parent", "--format=%H", "--", "VERSION")
    with open(os.path.join(root, "CHANGELOG.md"), encoding="utf-8") as fh:
        notes = update.changes_between(fh.read(), newest.lstrip("v"), version)
    return {"needed": True, "tag": f"v{version}", "commit": commit, "notes": notes}


if __name__ == "__main__":
    result = plan(ROOT)
    with open("release-notes.md", "w", encoding="utf-8") as fh:
        fh.write(result["notes"] + "\n")
    lines = f"needed={str(result['needed']).lower()}\ntag={result['tag']}\ncommit={result['commit']}\n"
    print(lines)
    if os.environ.get("GITHUB_OUTPUT"):
        with open(os.environ["GITHUB_OUTPUT"], "a", encoding="utf-8") as fh:
            fh.write(lines)
