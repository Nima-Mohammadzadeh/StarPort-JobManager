"""PreToolUse hook: stops Claude touching the live Job Manager install (see CLAUDE.md, "Never touch production data").

Exit 0 lets the call through. Exit 2 blocks it, and Claude reads the reason from stderr.
It reads the command text, so it catches mistakes, not a script that hides what it opens.
"""
import json
import re
import sys

PATH_TOOLS = {"Read", "Edit", "Write", "NotebookEdit", "Glob", "Grep"}
SHELL_TOOLS = {"Bash", "PowerShell", "Monitor"}

LIVE_SCRIPTS = {"app.py", "run.bat", "run.sh", "update.py", "update.bat", "revert.bat", "new_install.bat",
                "seed_serials.py", "seed_serials.bat", "import_old.py", "import_old.bat",
                "restore_backup.py", "restore_backup.bat"}
LIVE_MODULES = {"app", "seed_serials", "import_old", "restore_backup"}
LIVE_FOLDERS = {"serial_registry", "backups"}

SHARE = re.compile(r"(?<![a-z0-9])z:[\\/]|^z:$|^/(?:mnt/|cygdrive/)?z(?:/|$)|10\.44\.4\.15", re.I)
CODE_DATA = re.compile(r"\blocal\.db|['\"/\\](?:serial_registry|backups)['\"/\\]|(?<![\w/\\])config\.ini(?!\.example)", re.I)
SAFE_PLACE = re.compile(r"mock_demo/site(?:/|$)|^/tmp/|/appdata/local/temp/|/pytest-of-", re.I)
KILL = re.compile(r"\b(?:taskkill|kill|pkill|killall|fuser|stop-process|spps|kill-port)\b", re.I)

INTERPRETERS = {"python", "python3", "py", "pythonw", "bash", "sh", "zsh", "pwsh", "powershell", "cmd", "node", "sqlite3"}
SHELLS = {"bash", "sh", "zsh", "pwsh", "powershell", "cmd"}
PREFIXES = {"sudo", "env", "nohup", "time", "timeout", "exec", "start", "call", "start-process", "saps", "xargs",
            "then", "do", "else", "if", "while", "!", "{", ".", "source", "uv", "run"}
TEXT_ONLY = {"git", "gh", "echo", "printf", "write-output", "write-host"}      # their words are messages, not files
SEARCH = {"grep", "egrep", "rg", "findstr", "select-string", "sls", "sed", "awk"}      # first word is a pattern
CD = {"cd", "chdir", "pushd", "set-location", "sl"}


def name_of(word):
    base = re.split(r"[\\/]", word)[-1].lower()
    return base[:-4] if base.endswith(".exe") else base


def safe(path):
    path = path.replace("\\", "/")
    return ".." not in path.split("/") and bool(SAFE_PLACE.search(path))


def path_problem(path):
    """Why this path is off limits, or None."""
    if SHARE.search(path):
        return f"{path} is on the live share"
    if safe(path):
        return None
    parts = [p.lower() for p in re.split(r"[\\/=]", path) if p]
    if any(p in LIVE_FOLDERS for p in parts) or (parts and re.match(r"local\.db|config\.ini$", parts[-1])):
        return f"{path} is live data or live settings"
    return None


def take_heredocs(text):
    """Cut heredoc bodies out of a command. Returns the command and [(line that opened it, body)]."""
    out, bodies, lines = [], [], text.split("\n")
    i = 0
    while i < len(lines):
        out.append(lines[i])
        opened = lines[i]
        for tag in re.findall(r"(?<!<)<<-?\s*['\"]?([A-Za-z_]\w*)['\"]?", opened):
            body = []
            i += 1
            while i < len(lines) and lines[i].strip() != tag:
                body.append(lines[i])
                i += 1
            bodies.append((opened, "\n".join(body)))
        i += 1
    return "\n".join(out), bodies


def split_commands(text):
    """Split a command line into simple commands, each a list of words with the quotes removed."""
    commands, words, word, quote, started = [], [], "", None, False
    for i, ch in enumerate(text + "\n"):
        if quote:
            if ch == quote:
                quote = None
            else:
                word += ch
        elif ch in "'\"":
            quote, started = ch, True
        elif ch in " \t\r\n;|&()<>`":
            if word or started:
                words.append(word)
            word, started = "", False
            if ch in "\n;|&()`" and words:
                commands.append(words)
                words = []
            if ch in "<>":      # a redirect opens the file named next, whatever the command is
                commands.append(words or ["cat"])
                words = ["cat"]
        else:
            word += ch
    if quote and (words or word):       # an unclosed quote: still check what is there
        commands.append(words + [word])
    return commands


def code_problem(code):
    if SHARE.search(code) or CODE_DATA.search(code):
        return "this code opens live data or the live share"
    for found in re.finditer(r"\b(?:import|from)\s+(\w+)|run_path\(\s*['\"]([^'\"]+)", code):
        if found.group(1) in LIVE_MODULES or name_of(found.group(2) or "") in LIVE_SCRIPTS:
            return "this code starts a script that works on the real install"
    return None


def command_problem(text, cwd="", depth=0):
    if depth > 4:
        return None
    if KILL.search(text) and re.search(r"\b5050\b", text):
        return "port 5050 is the real app"
    text, bodies = take_heredocs(text)
    for opened, body in bodies:
        for words in split_commands(opened):
            program = name_of(words[0])
            if program in INTERPRETERS:
                problem = command_problem(body, cwd, depth + 1) if program in SHELLS else code_problem(body)
                if problem:
                    return problem
    for inner in re.findall(r"\$\(([^()]*)\)", text):
        problem = command_problem(inner, cwd, depth + 1)
        if problem:
            return problem
    in_sandbox = safe(cwd)
    for words in split_commands(text):
        while words and (name_of(words[0]) in PREFIXES or re.match(r"\w+=", words[0]) or words[0] in ("", "$")
                         or re.match(r"-|\d+[smh]?$", words[0])):
            if "=" in words[0] and path_problem(words[0].split("=", 1)[1]):
                return path_problem(words[0].split("=", 1)[1])
            words = words[1:]
        if not words:
            continue
        program, args = name_of(words[0]), words[1:]

        if program in CD:
            target = " ".join(args)
            if path_problem(target):
                return path_problem(target)
            in_sandbox = safe(target)
            continue
        if KILL.search(program) and any(re.match(r"python|pythonw|waitress", name_of(a)) for a in args):
            return "that stops every Python program on this PC, including the real app"

        script = next((a for a in args if not a.startswith("-")), "") if program in INTERPRETERS else ""
        inline = next((args[i + 1] for i, a in enumerate(args[:-1])
                       if re.match(r"(?:-\w*c|-e|-command|//?c|//?k)$", a, re.I)), None) if program in INTERPRETERS else None
        module = args[args.index("-m") + 1].split(".")[0] if program.startswith("py") and "-m" in args[:-1] else None

        if inline is not None:
            rest = " ".join(args[args.index(inline):]) if program in SHELLS else inline
            problem = command_problem(rest, cwd, depth + 1) if program in SHELLS else code_problem(inline)
            if problem:
                return problem
        elif not in_sandbox:
            if program == "flask" and not any(safe(a) for a in args):
                return "flask would start the real app"
            if module in LIVE_MODULES:
                return f"{module} works on the real install"
            ran = script if script and not module else words[0]
            if name_of(ran) in LIVE_SCRIPTS and not safe(ran):
                return f"{name_of(ran)} works on the real install"

        if program in TEXT_ONLY or program == "pytest" or module == "pytest" or (inline is not None):
            continue        # tests are kept off the share by tests/no_share.py
        if program in SEARCH:
            skip = next((i for i, a in enumerate(args) if not a.startswith("-")), len(args))
            args = args[:skip] + args[skip + 1:]
        for word in [words[0]] + args:
            if in_sandbox and not SHARE.search(word):
                continue
            problem = path_problem(word) or (code_problem(word) if program == "sqlite3" else None)
            if problem:
                return problem
    return None


def problem_with(call):
    tool, given = call.get("tool_name"), call.get("tool_input") or {}
    if tool in PATH_TOOLS:
        return path_problem(str(given.get("file_path") or given.get("notebook_path") or given.get("path") or ""))
    if tool in SHELL_TOOLS:
        return command_problem(str(given.get("command") or ""), str(call.get("cwd") or ""))
    return None


def main():
    try:
        problem = problem_with(json.loads(sys.stdin.buffer.read().decode("utf-8")))
    except Exception as err:        # never let a call through because the guard broke
        problem = f"the guard could not read this call ({err!r})"
    if problem:
        sys.stderr.write(f"Blocked by .claude/hooks/guard_live_data.py: {problem}. Use the sandbox "
                         "(python mock_demo/run_mock.py). Don't work around this; tell the person what you needed.\n")
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
