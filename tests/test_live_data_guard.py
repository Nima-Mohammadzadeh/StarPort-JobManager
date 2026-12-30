"""The Claude Code hook that keeps Claude off the live install (.claude/hooks/guard_live_data.py)."""
import json
import os
import subprocess
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
GUARD = os.path.join(ROOT, ".claude", "hooks", "guard_live_data.py")
sys.path.insert(0, os.path.dirname(GUARD))
import guard_live_data as guard     # noqa: E402

BLOCKED = [
    "python app.py", "python3 ./app.py", "py -3 app.py", "python -u app.py", "cd /c/JobManager && python app.py",
    "FOO=1 nohup python app.py &", "timeout 5 python app.py", "python -m app", "flask --app app run",
    'python -c "import app"', "python - <<'EOF'\nimport app\nEOF", 'echo "$(python app.py)"',
    "python launcher.py", "./run.sh", "bash run.sh", "run.bat", r".\run.bat", r"& .\update.bat", "cmd /c update.bat", "cmd //c revert.bat",
    'powershell -Command ".\\run.bat"', "bash -c 'python app.py'", "Start-Process run.bat",
    "bash <<EOF\n./run.sh\nEOF",
    "python seed_serials.py", "python import_old.py", "python restore_backup.py --latest", "new_install.bat",
    "cat local.db", "sqlite3 local.db 'select 1'", "cp local.db-wal /tmp/x", "rm -rf serial_registry",
    "ls backups/", "cat config.ini", "echo x > config.ini", "grep port config.ini", "type C:\\JobManager\\config.ini",
    "python -c \"open('local.db')\"", "python tools.py --db=local.db",
    "rm mock_demo/site/../../local.db",
    r'dir "Z:\3 Encoding and Printing Files"', "ls /z/Proofs", "cd Z:", "Z:", "ls Z:/", r"copy a.txt \\10.44.4.15\share",
    r"cd mock_demo/site && copy demo.db Z:\x", "grep -rn foo Z:/Proofs",
    "kill $(lsof -ti:5050)", "lsof -ti:5050 | xargs kill -9", "npx kill-port 5050", "taskkill /F /IM python.exe",
    "Stop-Process -Name python", "pkill python",
    "python -m tools.restore_backup", "python -m tools.seed_serials", "python -m tools.import_old", "python -m update",
    "python -mtools.restore_backup", "python3.11 app.py", "python3.13 -m tools.restore_backup", "python3.11.exe app.py",
    "python app.py -m x", "python3.12 - <<'EOF'\nimport app\nEOF",
    "git clean -fdx", "git clean -fdX", "git clean -X -f", "git clean -d --force -x", "git -C . clean -fdX",
    "cd mock_demo/site && git clean -fdX ../..",
]

ALLOWED = [
    "python mock_demo/run_mock.py", "python mock_demo/run_mock.py --reset", "python mock_demo/site/app.py",
    "cd mock_demo/site && python app.py", "sqlite3 mock_demo/site/demo.db 'select 1'", "cat mock_demo/site/config.ini",
    "ls mock_demo/site/backups",
    "python -m pytest -q -n auto -o tmp_path_retention_policy=none --basetemp=/tmp/jm", "python -m pytest -k backups",
    "python -m pytest tests/test_restore.py tests/test_update.py", "node --test tests/backups_test.js",
    "python -m py_compile app.py", "cat app.py | head -5", "grep -n APP_VERSION app.py", "sed -n 1,20p update.py",
    "wc -l app.py run.bat", "grep -rn 'local.db' README.md", "rg serial_registry tests", "cat config.ini.example",
    "cat serial_registry.py", "git diff app.py", "git log -- run.bat", "git checkout -b fix/backups",
    'git commit -m "Stop reading local.db from Z:\\ and run.bat"',
    "git commit -m \"$(cat <<'EOF'\nUpdates: run.bat waits\n\n- local.db is left alone; python app.py is not run\nEOF\n)\"",
    "cat > notes.md <<'EOF'\nrun.bat\npython app.py uses local.db\nEOF",
    "python -m http.server", "python3.11 -m pytest -q", "python -m tools.other",
    "git clean -fd", "git clean -ndX", "git clean -fdx --dry-run", "git clean -fd -- -x", "cd mock_demo/site && git clean -fdx",
    "curl http://127.0.0.1:5051/", "kill $(lsof -ti:5051)", "echo done", "", "pip install -r requirements.txt pytest",
]


@pytest.mark.parametrize("command", BLOCKED)
def test_blocks(command):
    assert guard.command_problem(command)


@pytest.mark.parametrize("command", ALLOWED)
def test_allows(command):
    assert guard.command_problem(command) is None


@pytest.mark.parametrize("path, blocked", [
    (r"Z:\Proofs\a.pdf", True), (r"\\10.44.4.15\x\a.txt", True), (r"C:\JobManager\local.db", True),
    (r"C:\JobManager\serial_registry\0123.txt", True), ("/repo/config.ini", True), ("/repo/backups/a.zip", True),
    (r"C:\repo\mock_demo\site\config.ini", False), ("/repo/config.ini.example", False),
    ("/repo/serial_registry.py", False), ("/repo/tests/backups_test.js", False), ("/repo/app.py", False), ("", False),
])
def test_file_paths(path, blocked):
    assert bool(guard.path_problem(path)) is blocked


@pytest.mark.parametrize("folder", ["/tmp/repo", r"C:\Users\a\AppData\Local\Temp\repo"])
def test_a_temp_folder_is_not_the_sandbox(folder):
    for command in ("python app.py", "cat local.db", f"cat {folder}/config.ini"):
        assert guard.command_problem(command, folder)
    assert guard.command_problem("python app.py", folder + "/mock_demo/site") is None


def test_pytest_temp_folders_are_still_open():
    assert guard.command_problem("cat local.db", "/tmp/pytest-of-me/pytest-0/test_x0") is None


def run_hook(text):
    return subprocess.run([sys.executable, GUARD], input=text.encode(), capture_output=True)


def test_exit_codes():
    def call(command):
        return run_hook(json.dumps({"tool_name": "Bash", "tool_input": {"command": command}, "cwd": ROOT}))
    assert call("git status").returncode == 0
    stopped = call("python app.py")
    assert stopped.returncode == 2 and b"real install" in stopped.stderr


def test_blocks_when_it_cannot_read_the_call():
    assert run_hook("not json").returncode == 2


def test_settings_run_the_hook_and_fail_closed():
    with open(os.path.join(ROOT, ".claude", "settings.json"), encoding="utf-8") as fh:
        settings = json.load(fh)
    entry = settings["hooks"]["PreToolUse"][0]
    assert {"Bash", "PowerShell", "Read", "Edit", "Write"} <= set(entry["matcher"].split("|"))
    assert entry["hooks"][0]["args"][0].endswith("guard_live_data.py")
    assert entry["hooks"][0]["onFailure"] == "block"
