"""The release workflow tags a new VERSION once, on the commit that brought it to main. Temporary git repos only."""
import importlib.util
import os
import subprocess

import pytest

SRC = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


@pytest.fixture
def R():
    spec = importlib.util.spec_from_file_location("release_plan", os.path.join(SRC, ".github", "scripts", "release_plan.py"))
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


class Repo:
    def __init__(self, path):
        self.path = str(path)
        self.git("init", "-q", "-b", "main")
        self.commit("1.0.0")

    def git(self, *args):
        cmd = ["git", "-C", self.path, "-c", "user.name=t", "-c", "user.email=t@t", "-c", "commit.gpgsign=false",
               "-c", "tag.gpgsign=false", *args]
        return subprocess.run(cmd, check=True, capture_output=True, text=True).stdout.strip()

    def commit(self, version=None, name="note.txt"):
        if version:
            self.write("VERSION", version + "\n")
            self.write("CHANGELOG.md", f"## [Unreleased]\n\n## [{version}] - x\n- news {version}\n\n## [1.0.0] - x\n- first\n")
        self.write(name, str(version) + name)
        self.git("add", "-A")
        self.git("commit", "-qm", f"{version} {name}")
        return self.git("rev-parse", "HEAD")

    def write(self, name, text):
        with open(os.path.join(self.path, name), "w", encoding="utf-8") as fh:
            fh.write(text)


@pytest.fixture
def repo(tmp_path):
    r = Repo(tmp_path)
    r.git("tag", "v1.0.0")
    return r


def test_nothing_to_do_when_the_version_is_tagged(R, repo):
    repo.commit(name="later.txt")
    assert R.plan(repo.path)["needed"] is False


def test_tags_the_merge_that_brought_the_version_not_a_later_commit(R, repo):
    repo.git("checkout", "-qb", "release/1.1.0")
    repo.commit("1.1.0")
    repo.git("checkout", "-q", "main")
    repo.git("merge", "-q", "--no-ff", "release/1.1.0", "-m", "Release 1.1.0")
    merge = repo.git("rev-parse", "HEAD")
    repo.commit(name="later.txt")
    p = R.plan(repo.path)
    assert (p["needed"], p["tag"], p["commit"]) == (True, "v1.1.0", merge)
    assert "news 1.1.0" in p["notes"] and "first" not in p["notes"]


@pytest.mark.parametrize("bad", ["0.9.0", "1.1", "next"])
def test_refuses_an_older_or_unreadable_version(R, repo, bad):
    repo.commit(bad)
    with pytest.raises(SystemExit):
        R.plan(repo.path)
