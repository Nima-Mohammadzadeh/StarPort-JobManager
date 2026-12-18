"""The version label, VERSION file, README title and CHANGELOG must agree."""
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def app_version():
    m = re.search(r'^APP_VERSION = "([^"]+)"', (ROOT / "app.py").read_text(encoding="utf-8"), re.M)
    assert m, "APP_VERSION not found in app.py"
    return m.group(1)


def test_version_is_semver():
    assert re.fullmatch(r"\d+\.\d+\.\d+", app_version())


def test_version_file_matches():
    assert (ROOT / "VERSION").read_text(encoding="utf-8").strip() == app_version()


def test_readme_title_matches():
    first = (ROOT / "README.md").read_text(encoding="utf-8").splitlines()[0]
    assert f"Job Manager {app_version()} " in first


def test_changelog_has_entry():
    text = (ROOT / "CHANGELOG.md").read_text(encoding="utf-8")
    assert f"## [{app_version()}]" in text
    assert "## [Unreleased]" in text
