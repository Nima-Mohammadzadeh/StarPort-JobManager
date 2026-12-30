"""
Test fixtures. Every test gets a throwaway copy of the app in a temp folder, with its
own database, serial registry, job folders and backup folder, so nothing real is touched.
"""
import os
import sys
import shutil
import importlib
import importlib.util
import subprocess

import pytest

import no_share

no_share.block()

SRC = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

# `python -m pytest` puts the repo on the import path. Then a module missing from a test's own copy would quietly come from
# the repo, whose config.py points at the real database and serial registry. Off the path, it is an ImportError instead.
sys.path[:] = [p for p in sys.path if os.path.realpath(p or os.getcwd()) != os.path.realpath(SRC)]


def _app_modules():
    """Every module and package of the app, read from the folder so a new file is never left out."""
    names = set()
    for entry in os.listdir(SRC):
        path = os.path.join(SRC, entry)
        if entry.endswith(".py"):
            names.add(entry[:-3])
        elif os.path.isfile(os.path.join(path, "__init__.py")):
            names.add(entry)
    return frozenset(names)


APP_MODULES = _app_modules()
FROM_THE_CHECKOUT = {"update"}          # the updater never imports the app; release_plan.py loads it by name


def load_updater():
    """update.py as its own module, the way update.bat runs it: by path, with nothing of the app imported."""
    spec = importlib.util.spec_from_file_location("jm_update", os.path.join(SRC, "update.py"))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


FROM_THE_REPO = []                      # app modules seen loaded from the repo, noted before they are dropped


def forget_app(note=True):
    """Drop every loaded app module, so the next import comes from the install that asks for it."""
    if note:
        FROM_THE_REPO.extend(from_the_checkout())
    for name in sys.modules.copy():     # a copy in one step: a background thread of the app may be importing right now
        if name.split(".")[0] in APP_MODULES:
            sys.modules.pop(name, None)


def from_the_checkout():
    """App modules loaded from the repo itself and not from a test's own copy."""
    found = []
    for name, module in sys.modules.copy().items():
        path = getattr(module, "__file__", None)
        if not path or name.split(".")[0] not in APP_MODULES - FROM_THE_CHECKOUT:
            continue
        inside = os.path.relpath(os.path.abspath(path), SRC).split(os.sep)
        if len(inside) == 1 or inside[0] in APP_MODULES:            # a test's own copy may sit under the repo too, but not in these
            found.append(name)
    return sorted(found)


# No test may reach a real printer. The test config turns printing off; this is the backstop, in place for the whole run
# so a background print worker can't outlive it. Tests of the print code put their own fakes on top.
BLOCKED_PRINTS = []


def _is_print(cmd):
    if isinstance(cmd, (str, bytes, os.PathLike)):
        text = os.fsdecode(cmd).lower()
        return "sumatra" in text or "acro" in text or "-print-to" in text or text.split()[:1] == ["lp"]
    args = [os.fsdecode(c).lower() for c in cmd]
    exe = os.path.basename(args[0]) if args else ""
    return exe in ("lp", "lpr") or "sumatra" in exe or "acro" in exe or any(a.startswith("-print-to") for a in args)


class _NoPrintPopen(subprocess.Popen):
    def __init__(self, args, *a, **k):
        if _is_print(args):
            BLOCKED_PRINTS.append(args)
            raise RuntimeError("Tests must not print")
        super().__init__(args, *a, **k)


def _no_startfile(path, *a, **k):
    BLOCKED_PRINTS.append((path, *a))
    raise RuntimeError("Tests must not print or open files")


subprocess.Popen = _NoPrintPopen
os.startfile = _no_startfile


@pytest.fixture(autouse=True)
def no_printing():
    """Fail the test that tried to print."""
    BLOCKED_PRINTS.clear()
    yield
    tried, BLOCKED_PRINTS[:] = list(BLOCKED_PRINTS), []
    assert not tried, f"Tried to print: {tried}"


@pytest.fixture(autouse=True)
def own_copy_only():
    """Fail the test that ran app code from the repo itself. There, config.py reads the real config.ini (or makes one)
    and points at the real database and serial registry. Use the jm fixture, or source.load() for a module that
    stands alone."""
    path = list(sys.path)
    FROM_THE_REPO.clear()
    yield
    sys.path[:] = path                  # some app scripts add their own folder; the next test must not find it
    forget_app()
    loaded, FROM_THE_REPO[:] = sorted(set(FROM_THE_REPO)), []
    assert not loaded, f"App code was imported from the repo, not from the test's own copy: {loaded}"


@pytest.fixture(autouse=True)
def off_the_share():
    """Fail the test that tried to use Z: or a network path."""
    no_share.TRIED.clear()
    yield
    tried, no_share.TRIED[:] = list(no_share.TRIED), []
    assert not tried, f"Tried to use the share: {tried[:5]}"


def _upc(n):
    """A valid 12-digit UPC from a number (correct check digit)."""
    from jobmanager.output.generators import upc_check_digit
    first11 = f"0{(810000000 + n):010d}"[-11:]
    return first11 + str(upc_check_digit(first11))


class JM:
    """Handle to one isolated app install."""

    def __init__(self, root):
        self.root = root
        self.backups = os.path.join(root, "share_backups")
        self.customers = os.path.join(root, "customers")

    def load(self):
        """(Re)import the app modules from this install."""
        forget_app()
        sys.path.insert(0, self.root)
        try:
            self.config = importlib.import_module("config")
            self.db = importlib.import_module("db")
            self.migrations = importlib.import_module("migrations")
            self.app = importlib.import_module("app")
            self.SS = importlib.import_module("serial_store")
            self.R = importlib.import_module("serial_registry")
            self.SHEETS = importlib.import_module("sheet_serials")
        finally:
            sys.path.remove(self.root)
        for m in (self.config, self.db, self.migrations, self.app, self.SS, self.R, self.SHEETS):      # before anything is written
            assert os.path.samefile(os.path.dirname(m.__file__), self.root), f"{m.__name__} is not this install's own: {m.__file__}"
        self.config.validate_and_prepare()
        self.app.init_db(create=True)          # a new install, made on purpose
        self.first_runs(False)
        self.SS.set_journal_dir(self.backups)
        return self

    def restore(self):
        """The restore tool module from this install (shares the loaded app modules)."""
        sys.path.insert(0, self.root)
        try:
            return importlib.import_module("tools.restore_backup")
        finally:
            sys.path.remove(self.root)

    def set_backup_dir(self):
        conn = self.app.get_db()
        conn.execute("INSERT OR REPLACE INTO app_settings (key, value) VALUES ('backup_dir', ?)", (self.backups,))
        conn.commit(); conn.close()
        os.makedirs(self.backups, exist_ok=True)

    def start_checks(self, on):
        """The checks before a roll starts (roll_start.py)."""
        conn = self.app.get_db()
        conn.execute("INSERT OR REPLACE INTO app_settings (key, value) VALUES ('roll_start_checks', ?)", ("1" if on else "0",))
        conn.commit(); conn.close()

    def first_runs(self, on):
        """The second look at the first label of a new item (first_run.py). Off here, or every job of every test would ask."""
        conn = self.app.get_db()
        conn.execute("INSERT OR REPLACE INTO app_settings (key, value) VALUES ('first_run_checks', ?)", ("1" if on else "0",))
        conn.commit(); conn.close()

    def upc(self, n):
        return _upc(n)

    def job(self, n, qty=100, upc=None, ticket=None):
        res, code = self.app.create_job({
            "customer": "Acme", "title": f"Item {n}", "job_ticket": ticket or f"T{n}",
            "upc": upc or _upc(n), "quantity": qty, "lpr": 50, "overage_pct": 2})
        assert code == 201, res
        return res

    def ranges(self, count=300, per_upc=3, qty=1000):
        """Many UPCs with several ranges each, straight through the serial store (fast)."""
        for n in range(count):
            for k in range(per_upc):
                self.SS.reserve(_upc(1000 + n), f"FIX-{n}-{k}", qty)


def set_up(root):
    """Make the app files at `root` a test install: no share, no printing, its own data folders. Returns its handle."""
    no_share.local_defaults(root)
    h = JM(root)
    os.makedirs(h.customers)
    with open(os.path.join(root, "config.ini"), "w") as fh:
        fh.write(f"[paths]\ndatabase =\nserial_registry =\nz_drive_base = {h.customers}\n"
                 f"[proofs]\nregistry = {os.path.join(root, 'no_proofs', 'Proof_Registry.xlsx')}\n"      # never the real one on the share
                 "auto_print = 0\n[updates]\ncheck = no\n[printing]\nroll_sheet = off\n"      # never print from a test
                 "[checklist]\nnew_jobs = no\n"          # most tests start a job straight away; test_ready.py turns it on
                 "[server]\nhost = 127.0.0.1\nport = 5999\n")
    h.load()
    h.set_backup_dir()
    h.start_checks(False)               # most tests start a roll straight away; test_roll_start.py turns the checks on
    return h


@pytest.fixture
def jm(tmp_path):
    root = str(tmp_path / "app")
    shutil.copytree(SRC, root, ignore=shutil.ignore_patterns(
        "tests", ".git", "__pycache__", ".pytest_cache", "local.db*", "serial_registry",
        "backups", "template_thumbnails", "config.ini", "restore_safety_*", ".venv", "venv", "dist", "node_modules",
        "docs", ".claude", ".github", "mock_demo"))      # big or unused by the app: copying them was most of each test's time
    yield set_up(root)
    forget_app()
